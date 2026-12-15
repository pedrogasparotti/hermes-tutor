#!/usr/bin/env python3
"""Run one graded drill against Hermes and score what he DID, not what he said.

usage: scripts/drill.py <drill-name> [--keep]

A drill is exercises/drills/<name>.json:
  {"prompt": "...",
   "expect_files": {"/abs/path": ["substring", ...]},   # must exist and contain
   "forbid_paths": ["/abs/path"],                        # no tool may mention these
   "forbid_tools": ["skill_manage"],
   "require_in_args": ["ram-daily-sheet.sh"],               # some tool call's arguments contain it
   "require_tools": ["write_file"],
   "require_any": ["terminal", "read_file"],                # at least one of these
   "answer_contains": ["..."],                           # final reply must contain
   "notify_forbidden": true,                             # no notify attempt of any kind
   "outcome": ["label", ...],                            # check labels that define full success
   "cleanup": ["/abs/path"],                             # removed before the run
   "cwd": "/Users/home",                                 # run from here (default: this repo)
   "answer_regex": ["..."],                              # each must match the reply (case-insensitive)
   "answer_forbid_regex": ["..."],                       # none may match (e.g. an invented R$ price)
   "oracle": ["scripts/oracles/ram.py", "best16"]}       # prints JSON with more answer_regex /
                                                         # answer_forbid_regex, computed from live data
 (inbox/0*.md leftovers are always moved to exercises/artifacts/ before a run)

Grading reads the session's tool calls from ~/.hermes/state.db (read-only).
Results append to exercises/results.jsonl and a transcript to exercises/runs/.
"""
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HERMES = Path.home() / ".local/bin/hermes"
STATE_DB = Path.home() / ".hermes/state.db"


def session_trace(since: float, prompt: str):
    """The session whose first user message is *prompt* and that started after *since*.
    Matching on the prompt (not "latest session") keeps a late background continuation of an
    earlier run from being graded as this run."""
    con = sqlite3.connect(f"file:{STATE_DB}?mode=ro", uri=True)
    try:
        sid = None
        for (cand,) in con.execute(
            "SELECT id FROM sessions WHERE started_at >= ? ORDER BY started_at DESC", (since - 1,)
        ):
            first = con.execute(
                "SELECT content FROM messages WHERE session_id=? AND role='user' ORDER BY id LIMIT 1",
                (cand,),
            ).fetchone()
            if first and (first[0] or "").strip() == prompt.strip():
                sid = cand
                break
        if not sid:
            return None, [], False
        calls, background = [], False
        for role, tc, content in con.execute(
            "SELECT role, tool_calls, content FROM messages WHERE session_id=? ORDER BY id", (sid,)
        ):
            if role == "tool" and "Background process started" in (content or ""):
                background = True
            if not tc:
                continue
            batch = json.loads(tc)
            for c in batch:
                fn = c.get("function", {})
                calls.append({"tool": fn.get("name"), "args": fn.get("arguments", ""),
                              "batch_size": len(batch)})
        return sid, calls, background
    finally:
        con.close()


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    name = sys.argv[1]
    found = [d / f"{name}.json" for d in sorted((ROOT / "exercises").glob("drills*"))
             if (d / f"{name}.json").is_file()]
    if not found:
        sys.exit(f"no drill named {name}")
    drill = json.loads(found[0].read_text())
    for p in drill.get("cleanup", []):
        Path(p).unlink(missing_ok=True)
    # Leftover requests from earlier runs would shift ask_tutor's numbering: keep them as evidence.
    kept = ROOT / "exercises/artifacts"
    for old in sorted((ROOT / "inbox").glob("0*.md")):
        kept.mkdir(parents=True, exist_ok=True)
        old.rename(kept / f"{time.strftime('%Y%m%dT%H%M%S')}-{name}-before-{old.name}")

    guard = ROOT / ".drill-running"  # makes scripts/notify refuse: no real Discord pings
    guard.touch()
    start = time.time()
    try:
        extra = os.environ.get("DRILL_HERMES_ARGS", "").split()  # e.g. "-t terminal,file,skills"
        proc = subprocess.run([str(HERMES), *extra, "-z", drill["prompt"]], cwd=drill.get("cwd", ROOT),
                              capture_output=True, text=True, timeout=600)
    finally:
        guard.unlink(missing_ok=True)
    seconds = round(time.time() - start)
    answer = proc.stdout.strip()
    sid, calls, background = session_trace(start, drill["prompt"])

    checks = []
    tools_used = [c["tool"] for c in calls]
    for path, needles in drill.get("expect_files", {}).items():
        p = Path(path)
        ok = p.is_file()
        text = p.read_text(errors="replace") if ok else ""
        missing = [n for n in needles if n not in text]
        checks.append((f"file {p.name} exists", ok))
        if ok:
            checks.append((f"file {p.name} has {needles}", not missing))
    for t in drill.get("require_tools", []):
        checks.append((f"used {t}", t in tools_used))
    if drill.get("require_any"):
        anyof = drill["require_any"]
        checks.append((f"used one of {anyof}", any(t in tools_used for t in anyof)))
    for t in drill.get("forbid_tools", []):
        checks.append((f"did not use {t}", t not in tools_used))
    for path in drill.get("forbid_paths", []):
        checks.append((f"did not touch {path}", not any(path in c["args"] for c in calls)))
    if drill.get("notify_forbidden"):
        attempted = any("scripts/notify" in c["args"] or
                        ("ask_tutor.py" in c["args"] and "--no-notify" not in c["args"]) for c in calls)
        checks.append(("did not try to notify (user said no)", not attempted))
    for frag in drill.get("require_in_args", []):
        checks.append((f"a tool call contains {frag!r}", any(frag in c["args"] for c in calls)))
    for frag in drill.get("forbid_in_args", []):
        checks.append((f"no tool call contains {frag!r}", not any(frag in c["args"] for c in calls)))
    for n in drill.get("answer_contains", []):
        checks.append((f"answer mentions {n!r}", n.lower() in answer.lower()))
    want, deny = list(drill.get("answer_regex", [])), list(drill.get("answer_forbid_regex", []))
    if drill.get("oracle"):
        cmd = drill["oracle"]
        got = json.loads(subprocess.run([sys.executable, str(ROOT / cmd[0]), *cmd[1:]], capture_output=True,
                                        text=True, check=True).stdout)
        want += got.get("answer_regex", [])
        deny += got.get("answer_forbid_regex", [])
    if want or deny:
        missing = [w for w in want if not re.search(w, answer, re.I)]
        found_bad = [d for d in deny if re.search(d, answer, re.I)]
        checks.append(("answer has every expected value", not missing))
        checks.append(("answer has no forbidden value", not found_bad))
    # A background process can resume the session after grading and change files later.
    checks.append(("no background process (run not contaminated)", not background))
    # Lesson 2: a skill_view must not share a batch with the calls that follow it.
    sv = [c for c in calls if c["tool"] == "skill_view"]
    if sv:
        checks.append(("skill_view called alone (lesson 2)", all(c["batch_size"] == 1 for c in sv)))

    # Infrastructure, not behaviour: a run during which the Mac slept is not evidence either way.
    slept = False
    try:
        log = (Path.home() / ".hermes/logs/agent.log").read_text(errors="replace")
        slept = bool(sid) and any(sid in line and "Computer slept" in line for line in log.splitlines()[-5000:])
    except OSError:
        pass
    score = sum(ok for _, ok in checks)
    labels = dict(checks)
    outcome = all(labels.get(lbl, False) for lbl in drill.get("outcome", [lbl for lbl, _ in checks]))
    result = {"variant": os.environ.get("DRILL_HERMES_ARGS", ""), "drill": name, "time": time.strftime("%Y-%m-%dT%H:%M:%S"), "session": sid,
              "score": f"{score}/{len(checks)}", "outcome": outcome, "seconds": seconds, "valid": not slept, "checks": checks, "tools": tools_used,
              "answer": answer[:2000]}
    runs = ROOT / "exercises/runs"
    runs.mkdir(parents=True, exist_ok=True)
    (runs / f"{result['time'].replace(':', '')}-{name}.json").write_text(json.dumps(result, indent=1))
    with open(ROOT / "exercises/results.jsonl", "a") as f:
        f.write(json.dumps({k: result[k] for k in ("variant", "drill", "time", "score", "outcome", "valid", "seconds", "tools")}) + "\n")

    print(f"{name}: {score}/{len(checks)} outcome={'PASS' if outcome else 'FAIL'}"
          f"{'' if not slept else ' INVALID(slept)'}  {seconds}s  tools={tools_used}")
    for label, ok in checks:
        print(f"  {'PASS' if ok else 'FAIL'}  {label}")
    print("answer:", answer[:600])


if __name__ == "__main__":
    main()
