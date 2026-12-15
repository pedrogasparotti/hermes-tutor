#!/usr/bin/env python3
"""Outcome pass rate per drill for runs in a time window.

usage: scripts/scoreboard.py [--since 2026-12-15T00:55:00] [--until ...] [--label NAME]

A run passes when every check in the drill's current "outcome" list passed (default: all
checks). Old runs used a different label for the notify check; ALIASES maps it.
"""
import argparse
import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SLEPT: set = set()
ALIASES = {"did not try to notify (user said no)": "no tool call contains 'notify'"}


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
