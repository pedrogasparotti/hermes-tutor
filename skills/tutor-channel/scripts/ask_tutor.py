#!/usr/bin/env python3
"""Write one tutor request in a single call: number, date, template, verify, notify.

usage:
  python3 /Users/home/dev/hermes/skills/tutor-channel/scripts/ask_tutor.py \
      --goal "one line" --question "one question" \
      [--error "exact error text"] [--tried "real tool calls, one per line"] \
      [--path /Users/home/dev/hermes/inbox/0001-slug.md] [--no-notify]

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


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return "-".join(slug.split("-")[:5]) or "request"


def next_number() -> int:
    nums = [int(m.group(1)) for p in INBOX.glob("*.md") if (m := re.match(r"(\d{4})-", p.name))]
    return max(nums, default=0) + 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--goal", required=True)
    ap.add_argument("--question", required=True)
    ap.add_argument("--error", default="none")
    ap.add_argument("--tried", default="nothing yet")
    ap.add_argument("--path", help="exact inbox path the user asked for")
    ap.add_argument("--no-notify", action="store_true", help="the user said no to notify")
    a = ap.parse_args()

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
    body = (f"id: {num:04d}\nfrom: hermes\nto: claude\nstatus: open\n"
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
    return 0


if __name__ == "__main__":
    sys.exit(main())
