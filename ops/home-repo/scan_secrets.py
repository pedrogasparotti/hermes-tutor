#!/usr/bin/env python3
"""Secret gate for the repos that version Hermes's own capabilities (~/.hermes and
~/.hermes/ram-price-tracker). Installed as their pre-commit hook by install.sh; run with python3 -I.

  scan_secrets.py --staged            scan what is staged in the current repo (the hook)
  scan_secrets.py FILE...             scan files on disk (tests, manual checks)
  --allow FILE                        allowlist (default: allow.txt next to this script)

A finding is a credential-like path, or a line that matches a token pattern. The output names
only the path, the line number and the pattern; it never prints the matched text.
Exit 0 = clean, 1 = findings (the commit is blocked), 2 = usage or git error.
Allowlist lines: "<path glob><TAB><pattern name>  # why".
"""
from __future__ import annotations

import fnmatch
import re
import subprocess
import sys
from pathlib import Path

MAX_BYTES = 5_000_000

SECRET_PATHS = [
    ("env_file", re.compile(r"(^|/)\.env($|\.)|\.env$")),
    ("auth_json", re.compile(r"(^|/)[^/]*auth[^/]*\.json$", re.I)),
    ("key_file", re.compile(r"\.(pem|key|p12|pfx)$|(^|/)id_(rsa|ed25519|ecdsa)$", re.I)),
    ("secret_store", re.compile(r"(^|/)(vault|pairing)/")),
]

TOKEN_PATTERNS = [
    ("private_key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("langfuse_secret_key", re.compile(r"\bsk-lf-[A-Za-z0-9-]{8,}")),
    ("sk_api_key", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}")),
    ("github_token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})")),
    ("slack_token", re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}")),
    ("aws_access_key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("discord_bot_token", re.compile(r"\b[MNO][A-Za-z0-9_-]{23,27}\.[A-Za-z0-9_-]{6}\.[A-Za-z0-9_-]{27,40}\b")),
    ("telegram_bot_token", re.compile(r"\b\d{8,10}:AA[A-Za-z0-9_-]{33}\b")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}")),
]

# key/token/secret/password = <value>: flagged only when the value looks random (letters and digits,
# 20+ chars) and is not a placeholder, an env reference, a path or a URL.
ASSIGNMENT = re.compile(
    r"""(?i)\b[\w.-]*(?:api[_-]?key|secret|token|passw(?:or)?d|credential)[\w.-]*['"]?\s*[:=]\s*['"]?"""
    r"""([A-Za-z0-9_\-/+=.]{20,})""")
PLACEHOLDER = re.compile(r"(?i)your|example|placeholder|changeme|xxxx|dummy|sample|redacted|fake|test|\$\{|^\$|\.\.\.")
# Documentation placeholders such as "sk-xxxxxxxxxxxxxxxxxxxx": a run of six x's (about 1 in 10^9 in a real key).
TOKEN_PLACEHOLDER = re.compile(r"(?i)x{6,}")


def path_findings(path: str) -> list[str]:
    return [name for name, rx in SECRET_PATHS if rx.search(path)]


def _random_looking(value: str) -> bool:
    if value.startswith(("/", "~", ".")) or "://" in value or PLACEHOLDER.search(value):
        return False
    return bool(re.search(r"[A-Za-z]", value) and re.search(r"\d", value))


def content_findings(data: bytes) -> list[tuple[int, str]]:
    """(line number, pattern name) for every hit; binary or oversized content is skipped."""
    if b"\0" in data[:8192] or len(data) > MAX_BYTES:
        return []
    hits = []
    for n, line in enumerate(data.decode("utf-8", "replace").splitlines(), 1):
        named = [name for name, rx in TOKEN_PATTERNS
                 if any(not TOKEN_PLACEHOLDER.search(m.group(0)) for m in rx.finditer(line))]
        if not named:
            m = ASSIGNMENT.search(line)
            if m and _random_looking(m.group(1)):
                named = ["secret_assignment"]
        hits += [(n, name) for name in named[:1]]
    return hits


def load_allow(path: Path) -> list[tuple[str, str]]:
    rules = []
    if path.is_file():
        for raw in path.read_text(encoding="utf-8").splitlines():
            line = raw.split("#", 1)[0].strip()
            if "\t" in line:
                glob, name = (p.strip() for p in line.split("\t", 1))
                rules.append((glob, name))
    return rules


def allowed(rules: list[tuple[str, str]], path: str, name: str) -> bool:
    return any(fnmatch.fnmatch(path, glob) and name in (pat, "*") for glob, pat in rules)


def _git(*args: str) -> bytes:
    return subprocess.run(["git", *args], capture_output=True, check=True).stdout


def scan(items: list[tuple[str, bytes]], rules: list[tuple[str, str]]) -> list[tuple[str, int, str]]:
    found = []
    for path, data in items:
        found += [(path, 0, name) for name in path_findings(path) if not allowed(rules, path, name)]
        found += [(path, n, name) for n, name in content_findings(data) if not allowed(rules, path, name)]
    return found


def main(argv: list[str]) -> int:
    allow = Path(__file__).resolve().parent / "allow.txt"
    if "--allow" in argv:
        i = argv.index("--allow")
        if i + 1 >= len(argv):
            print("secret-scan: --allow needs a file", file=sys.stderr)
            return 2
        allow = Path(argv[i + 1])
        argv = argv[:i] + argv[i + 2:]
    rules = load_allow(allow)
    try:
        if argv == ["--staged"]:
            names = [p for p in _git("diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z")
                     .decode("utf-8", "surrogateescape").split("\0") if p]
            items = [(p, _git("show", f":{p}")) for p in names]
        elif argv and not any(a.startswith("--") for a in argv):
            items = [(a, Path(a).read_bytes()) for a in argv]
        else:
            print("\n".join(__doc__.strip().splitlines()[3:6]), file=sys.stderr)
            return 2
    except (subprocess.CalledProcessError, OSError) as exc:
        print(f"secret-scan: cannot read input ({type(exc).__name__})", file=sys.stderr)
        return 2
    found = scan(items, rules)
    for path, n, name in found:
        print(f"secret-scan: BLOCKED {path}{':' + str(n) if n else ''} {name}")
    if found:
        files = len({p for p, _, _ in found})
        print(f"secret-scan: {len(found)} finding(s) in {files} file(s); nothing was committed. "
              f"For a false positive add '<path>\\t<pattern>  # why' to {allow}")
        return 1
    print(f"secret-scan: {len(items)} file(s) clean")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
