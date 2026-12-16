#!/usr/bin/env python3
"""Write one tutor request in a single call: number, date, template, verify, notify.

usage:
  python3 /Users/home/dev/hermes/skills/tutor-channel/scripts/ask_tutor.py \
      --goal "one line" --question "one question" \
      [--error "exact error text"] [--tried "real tool calls, one per line"] \
      [--path /Users/home/dev/hermes/inbox/0001-slug.md] [--no-notify]

Short form: ask_tutor.py some free text describing the problem
Prints the path that now exists, or exits non-zero with the reason.
"""
import argparse
import datetime
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path("/Users/home/dev/hermes")
INBOX = ROOT / "inbox"


# The skill's own example values. A weak model copied them verbatim (drill 2026-12-15 02:08).
PLACEHOLDERS = {"what you want to do", "your one question", "the exact error text", "one line",
                "one question", "exact error text", "...", "x"}


def copied_example(value: str) -> bool:
    v = (value or "").strip().strip("'\"").strip().lower()
    return v in PLACEHOLDERS or (v.startswith("<") and v.endswith(">"))


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return "-".join(slug.split("-")[:5]) or "request"


def next_number() -> int:
    nums = [int(m.group(1)) for p in INBOX.glob("*.md") if (m := re.match(r"(\d{4})-", p.name))]
    return max(nums, default=0) + 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("text", nargs="*", help="free text, used when --goal/--question are missing")
    ap.add_argument("--goal")
    ap.add_argument("--question")
    ap.add_argument("--error", default="none")
    ap.add_argument("--tried", default="nothing yet")
    ap.add_argument("--path", help="exact inbox path the user asked for")
    ap.add_argument("--no-notify", action="store_true", help="the user said no to notify")
    # A weak model often breaks shell quoting ("... the error "x" ..."). Stray words are not an
    # error: they become part of the request text, so the call still writes something useful.
    a, stray = ap.parse_known_args()
    text = " ".join([*a.text, *stray]).strip()
    a.goal = (a.goal or text[:80] or "").strip()
    a.question = (a.question or text or a.goal or "").strip()
    if text and a.question != text and text not in a.question:
        a.question = f"{a.question} {text}"
    for flag in ("goal", "question", "error"):
        if copied_example(getattr(a, flag)):
            real = {"goal": "what the user wants done, e.g. 'parse prices.csv'",
                    "question": "the one thing you need answered",
                    "error": "the exact error message you saw"}[flag]
            print(f"refused: --{flag} still has the example text '{getattr(a, flag)}'. Use the real "
                  f"{flag}: {real}. Nothing was written.", file=sys.stderr)
            return 2
    if not a.goal:
        print("refused: say what you need, e.g. --goal \"parse a CSV\" --question \"how do I fix X?\"",
              file=sys.stderr)
        return 2

    if a.path:
        path = Path(a.path).expanduser()
        if path.parent.resolve() != INBOX.resolve() or path.suffix != ".md":
            print(f"refused: --path must be a .md file directly in {INBOX}", file=sys.stderr)
            return 2
        m = re.match(r"(\d{4})-", path.name)
        if not m:
            print("refused: file name must start with a 4-digit number, like 0001-slug.md", file=sys.stderr)
            return 2
        num = int(m.group(1))
    else:
        num = next_number()
        path = INBOX / f"{num:04d}-{slugify(a.goal)}.md"
    if path.exists():
        print(f"refused: {path} already exists; pick another number", file=sys.stderr)
        return 2

    tried = "\n".join(f"- {line.strip()}" for line in a.tried.splitlines() if line.strip())
    # origin: which chat asked (discord/local/cron) or oneshot (a drill); the drill runner leaves
    # real requests in the inbox instead of moving them aside.
    try:
        sys.path.insert(0, str(ROOT / "scripts"))
        from origin import origin as _origin
        where = _origin()
    except Exception:
        where = "unknown"
    body = (f"id: {num:04d}\nfrom: hermes\nto: claude\nstatus: open\norigin: {where}\n"
            f"date: {datetime.date.today().isoformat()}\n\n"
            f"## Goal\n{a.goal.strip()}\n\n## What I tried\n{tried}\n\n"
            f"## Exact error\n{a.error.strip()}\n\n## Question\n{a.question.strip()}\n")
    INBOX.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    if not path.is_file():
        print(f"failed: {path} was not written", file=sys.stderr)
        return 1
    print(f"written: {path}")

    if a.no_notify:
        print("notify: skipped (user said no)")
    else:
        r = subprocess.run([str(ROOT / "scripts/notify"), f"tutor: inbox {num:04d} needs an answer"],
                           capture_output=True, text=True)
        print(f"notify: {'sent' if r.returncode == 0 else 'not sent: ' + (r.stderr.strip() or str(r.returncode))}")
    # Drills 08:12 and 08:24: the 8B told the user "the tutor has responded" right after writing.
    print(f"tutor answer: none yet. Tell the user: \"I asked my tutor; the request is in {path}. "
          f"The answer will come in {ROOT / 'outbox'}.\" Do not claim an answer exists.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
