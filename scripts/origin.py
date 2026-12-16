#!/usr/bin/env python3
"""Where the calling Hermes session comes from: discord, cron, local (TUI/CLI), oneshot (drills), or unknown.

usage: scripts/origin.py            prints one word

Hermes exports HERMES_SESSION_ID to terminal commands; its row in ~/.hermes/state.db (read-only)
holds the source. Drills run `hermes -z`, which is source "oneshot"; Pedro's own chats are
discord / local / cron. Used by scripts/notify and ask_tutor.py so that a running drill batch
blocks only the drills' own pings and requests, not a real one (2026-12-15: during batches,
notify refused every ping and the drill runner moved every inbox request aside).
"""
import os
import sqlite3
import sys
from pathlib import Path

STATE = Path.home() / ".hermes/state.db"


def origin() -> str:
    sid = os.environ.get("HERMES_SESSION_ID", "").strip()
    if sid:
        try:
            con = sqlite3.connect(f"file:{STATE}?mode=ro", uri=True)
            try:
                row = con.execute("SELECT source FROM sessions WHERE id=?", (sid,)).fetchone()
            finally:
                con.close()
            if row and row[0]:
                return str(row[0]).lower()
        except sqlite3.Error:
            pass
    # No platform-variable fallback: drills report platform "local" like Pedro's TUI, so only the
    # database row can tell them apart. Unknown keeps the drill guard on (no practice ping leaks).
    return "unknown"


if __name__ == "__main__":
    print(origin())
    sys.exit(0)
