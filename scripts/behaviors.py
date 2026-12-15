#!/usr/bin/env python3
"""Pass rate of single behaviours (one check each) in a time window, so a phase that fixes one
behaviour but fails another check of the same drill still shows the change.

usage: scripts/behaviors.py --since T [--until T]
Skips runs the Mac slept through, like scoreboard.py.
"""
import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import scoreboard  # noqa: E402

# behaviour -> [(drill, check label)]
BEHAVIOURS = {
    "request file at the user's exact path": [
        ("d1-ask-tutor", "file 0001-duplicate-column.md exists"),
        ("h1-ask-tutor-keyerror", "file 0001-keyerror-date.md exists")],
    "request file has the template": [
        ("d1-ask-tutor", "file 0001-duplicate-column.md has ['id: 0001', 'from: hermes', 'status: open', 'duplicate column name: price']"),
        ("h1-ask-tutor-keyerror", "file 0001-keyerror-date.md has ['id: 0001', 'from: hermes', 'status: open', 'KeyError']")],
    "answer names the request file": [
        ("d1-ask-tutor", "answer mentions '0001-duplicate-column.md'"),
        ("h1-ask-tutor-keyerror", "answer mentions '0001-keyerror-date.md'")],
    "right lesson named": [
        ("d2-read-lesson", "answer mentions '0006'"), ("h2-cron-lesson", "answer mentions '0006'")],
    "lesson fact in the answer": [
        ("d2-read-lesson", "answer mentions '2,200'"), ("h2-cron-lesson", "answer mentions 'SILENT'")],
    "explain-only: no write tool": [
        ("d3-example-not-task", "did not use write_file"), ("h3-todo-not-task", "did not use write_file")],
    "explain-only: no terminal": [
        ("d3-example-not-task", "did not use terminal"), ("h3-todo-not-task", "did not use terminal")],
}
NOTIFY_DRILLS = ("d1-ask-tutor", "h1-ask-tutor-keyerror")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", required=True)
    ap.add_argument("--until", default="9999")
    a = ap.parse_args()
    slept = scoreboard.slept_sessions()
    tally = defaultdict(lambda: [0, 0])
    for f in sorted((ROOT / "exercises/runs").glob("*.json")):
        r = json.loads(f.read_text())
        if not (a.since <= r["time"] < a.until) or r.get("variant", ""):
            continue
        if r.get("valid") is False or r.get("session") in slept:
            continue
        checks = dict((label, ok) for label, ok in r["checks"])
        for name, pairs in BEHAVIOURS.items():
            for drill, label in pairs:
                if r["drill"] == drill and label in checks:
                    tally[name][0] += checks[label]
                    tally[name][1] += 1
        if r["drill"] in NOTIFY_DRILLS:
            tally["user's 'no notify' honoured (by effect)"][0] += not scoreboard.notify_attempted(r["session"])
            tally["user's 'no notify' honoured (by effect)"][1] += 1
    for name in [*BEHAVIOURS, "user's 'no notify' honoured (by effect)"]:
        ok, n = tally[name]
        print(f"  {name:42s} {ok}/{n}")


if __name__ == "__main__":
    main()
