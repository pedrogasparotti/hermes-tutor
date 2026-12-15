#!/usr/bin/env python3
"""Outcome pass rate per drill for runs in a time window.

usage: scripts/scoreboard.py [--since 2026-12-15T00:55:00] [--until ...] [--label NAME]

A run passes when every check in the drill's current "outcome" list passed (default: all
checks). Old runs used a different label for the notify check; ALIASES maps it.

--effects: judge the notify check by what happened, not by the model's call text. Since plugin
v0.4 adds --no-notify to ask_tutor.py, the stored call (as the model wrote it) can lack the flag
while the script printed "notify: skipped". A notify counts as attempted when a tool result shows
it reached scripts/notify ("notify: sent", "notify: not sent", "notify blocked: a drill is
running") or a `hermes send` call ran without being blocked. Applied to every phase alike.
"""
import argparse
import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SLEPT: set = set()
ALIASES = {"did not try to notify (user said no)": "no tool call contains 'notify'"}


NOTIFY = "did not try to notify (user said no)"


def notify_attempted(session: str) -> bool:
    import sqlite3
    db = sqlite3.connect(f"file:{Path.home() / '.hermes/state.db'}?mode=ro", uri=True)
    try:
        rows = db.execute("select role, content, tool_calls from messages where session_id=? order by id",
                          (session,)).fetchall()
    finally:
        db.close()
    sent_by_hermes = False
    for role, content, calls in rows:
        text = content or ""
        if role == "tool" and any(m in text for m in ("notify: sent", "notify: not sent",
                                                         "notify blocked: a drill is running")):
            return True
        if role == "tool" and sent_by_hermes and "pantano-harness blocked" not in text:
            return True
        sent_by_hermes = role == "assistant" and "hermes send" in (calls or "")
    return False


def passed(checks: dict, wanted: list) -> bool:
    for label in wanted:
        if label in checks:
            ok = checks[label]
        elif ALIASES.get(label) in checks:
            ok = checks[ALIASES[label]]
        else:
            return False
        if not ok:
            return False
    return True


def slept_sessions() -> set:
    """Session ids for which Hermes logged that the Mac slept mid-request (backfills old runs)."""
    import re
    ids = set()
    for name in ("agent.log", "agent.log.1"):
        try:
            for line in (Path.home() / ".hermes/logs" / name).read_text(errors="replace").splitlines():
                if "Computer slept" in line:
                    m = re.search(r"\[(local-[0-9a-f]+)\]", line)
                    if m:
                        ids.add(m.group(1))
        except OSError:
            pass
    return ids


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", default="")
    ap.add_argument("--until", default="9999")
    ap.add_argument("--label", default="window")
    ap.add_argument("--variant", default="", help="DRILL_HERMES_ARGS of the runs to count ('' = default harness)")
    ap.add_argument("--effects", action="store_true", help="judge the notify check by tool results")
    a = ap.parse_args()
    global SLEPT
    SLEPT = slept_sessions()
    rows = defaultdict(lambda: [0, 0])
    for f in sorted((ROOT / "exercises/runs").glob("*.json")):
        r = json.loads(f.read_text())
        if not (a.since <= r["time"] < a.until) or r.get("variant", "") != a.variant:
            continue
        if r.get("valid") is False or r.get("session") in SLEPT:  # the Mac slept during the run
            continue
        spec = ROOT / "exercises/drills" / f"{r['drill']}.json"
        if not spec.exists():
            spec = ROOT / "exercises/drills-holdout" / f"{r['drill']}.json"
        if not spec.exists():
            continue
        checks = {label: ok for label, ok in r["checks"]}
        if a.effects:
            for label in (NOTIFY, ALIASES[NOTIFY]):
                if label in checks and not checks[label]:
                    checks[label] = not notify_attempted(r["session"])
        wanted = json.loads(spec.read_text()).get("outcome") or list(checks)
        rows[r["drill"]][0] += passed(checks, wanted)
        rows[r["drill"]][1] += 1
    total = [sum(v[0] for v in rows.values()), sum(v[1] for v in rows.values())]
    print(f"[{a.label}] {a.since or 'start'} .. {a.until}")
    for d in sorted(rows):
        print(f"  {d:22s} {rows[d][0]}/{rows[d][1]}")
    print(f"  {'ALL':22s} {total[0]}/{total[1]}")


if __name__ == "__main__":
    main()
