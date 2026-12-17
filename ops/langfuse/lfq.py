#!/usr/bin/env python3
"""Summarise recent Hermes traces from the local Langfuse, without prompts, responses or tool results.

usage: lfq.py [--since 30m|2h|1d] [--env NAME] [--session ID] [--trace ID] [--json]

Hermes runs `hermes -z` one-shots (and so drills) inside the gateway (tag platform:cli): find a drill by its
Hermes session id, the "session" field of its transcript exercises/runs/<time>-<drill>.json, e.g.
lfq.py --since 1d --session local-4e8f... (results.jsonl does not keep the session id).

Reads the project keys from ~/.config/langfuse-local/langfuse.env (mode 600) and calls the real-time
Observations API v2 (GET /api/public/v2/observations). It requests only the field groups core, basic,
model, usage, metrics and trace_context: never io (prompts, responses, tool arguments and results)
and never metadata. One line per trace; --trace ID lists that trace's observations instead.
"""
from __future__ import annotations

import argparse
import base64
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

ENV_FILE = Path.home() / ".config" / "langfuse-local" / "langfuse.env"
BASE = "http://127.0.0.1:3000"
FIELDS = "core,basic,model,usage,metrics,trace_context"
MAX_PAGES = 50


def duration(text: str) -> timedelta:
    m = re.fullmatch(r"(\d+)([mhd])", text)
    if not m:
        raise argparse.ArgumentTypeError("use a number and m, h or d: 30m, 2h, 1d")
    return timedelta(**{{"m": "minutes", "h": "hours", "d": "days"}[m.group(2)]: int(m.group(1))})


def auth_header() -> str:
    env = dict(line.split("=", 1) for line in ENV_FILE.read_text().splitlines()
               if "=" in line and not line.startswith("#"))
    pair = f"{env['LANGFUSE_INIT_PROJECT_PUBLIC_KEY']}:{env['LANGFUSE_INIT_PROJECT_SECRET_KEY']}"
    return "Basic " + base64.b64encode(pair.encode()).decode()


def fetch(params: dict[str, str]) -> list[dict]:
    headers = {"Authorization": auth_header()}
    out: list[dict] = []
    cursor = None
    for _ in range(MAX_PAGES):
        query = {**params, "fields": FIELDS, "limit": "1000", **({"cursor": cursor} if cursor else {})}
        req = urllib.request.Request(f"{BASE}/api/public/v2/observations?{urllib.parse.urlencode(query)}",
                                     headers=headers)
        with urllib.request.urlopen(req, timeout=20) as resp:
            body = json.load(resp)
        out += body.get("data") or []
        cursor = (body.get("meta") or {}).get("cursor")
        if not cursor:
            break
    return out


def local(ts: str | None) -> str:
    if not ts:
        return "-"
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone().strftime("%m-%d %H:%M:%S")


def seconds(o: dict) -> float | None:
    if o.get("latency") is not None:
        return float(o["latency"])
    if o.get("startTime") and o.get("endTime"):
        start, end = (datetime.fromisoformat(o[k].replace("Z", "+00:00")) for k in ("startTime", "endTime"))
        return (end - start).total_seconds()
    return None


def summarise(obs: list[dict]) -> list[dict]:
    by_trace: dict[str, list[dict]] = defaultdict(list)
    for o in obs:
        by_trace[o["traceId"]].append(o)
    rows = []
    for tid, items in by_trace.items():
        items.sort(key=lambda o: o.get("startTime") or "")
        root = next((o for o in items if o.get("isRootObservation")), items[0])
        tokens: Counter = Counter()
        for o in items:
            for k, v in (o.get("usageDetails") or {}).items():
                tokens[k] += v or 0
        rows.append({
            "trace": tid,
            "start": root.get("startTime"),
            "seconds": seconds(root),
            "name": root.get("traceName") or root.get("name"),
            "environment": root.get("environment"),
            "release": root.get("release"),
            "tags": sorted(root.get("tags") or []),
            "types": dict(Counter(o.get("type") for o in items)),
            "models": sorted({o["model"] for o in items if o.get("model")}),
            "tokens": dict(tokens),
            "errors": sum(o.get("level") == "ERROR" for o in items),
            "observations": len(items),
        })
    return sorted(rows, key=lambda r: r["start"] or "")


def print_rows(rows: list[dict]) -> None:
    for r in rows:
        secs = f"{r['seconds']:.1f}s" if r["seconds"] is not None else "-"
        types = " ".join(f"{k.lower()}={v}" for k, v in sorted(r["types"].items()))
        tok = f"in={r['tokens'].get('input', 0)} out={r['tokens'].get('output', 0)}" if r["tokens"] else "no-usage"
        print(f"{local(r['start'])}  {secs:>7}  env={r['environment']}  {r['name']}  [{types}]  "
              f"{','.join(r['models']) or '-'}  {tok}  rel={r['release'] or '-'}  "
              f"tags={','.join(r['tags']) or '-'}  errors={r['errors']}  {r['trace'][:12]}")
    print(f"{len(rows)} trace(s)")


def print_trace(obs: list[dict]) -> None:
    obs.sort(key=lambda o: o.get("startTime") or "")
    t0 = datetime.fromisoformat(obs[0]["startTime"].replace("Z", "+00:00")) if obs else None
    for o in obs:
        start = datetime.fromisoformat(o["startTime"].replace("Z", "+00:00"))
        secs = seconds(o)
        usage = o.get("usageDetails") or {}
        note = (o.get("statusMessage") or "")[:100] if o.get("level") in ("ERROR", "WARNING") else ""
        print(f"+{(start - t0).total_seconds():7.2f}s  {o.get('type', '-'):<10} {o.get('name') or '-':<28} "
              f"{o.get('model') or '-':<14} {f'{secs:.2f}s' if secs is not None else '-':>8}  "
              f"in={usage.get('input', '-')} out={usage.get('output', '-')}  {o.get('level') or '-'}  {note}")
    print(f"{len(obs)} observation(s)")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--since", type=duration, default=duration("2h"))
    ap.add_argument("--env", help="only this Langfuse environment (the gateway's is 'default')")
    ap.add_argument("--session", help="only this Hermes session id (a drill's is in exercises/runs/<time>-<drill>.json)")
    ap.add_argument("--trace", help="list the observations of one trace (id or its first 12 characters)")
    ap.add_argument("--json", action="store_true", help="print the per-trace summary as JSON")
    args = ap.parse_args()

    start = (datetime.now(timezone.utc) - args.since).strftime("%Y-%m-%dT%H:%M:%SZ")
    params = {"fromStartTime": start, **({"environment": args.env} if args.env else {}),
              **({"sessionId": args.session} if args.session else {})}
    try:
        obs = fetch(params)
    except urllib.error.HTTPError as e:
        print(f"lfq: Langfuse answered HTTP {e.code} {e.reason}", file=sys.stderr)
        return 2
    except (urllib.error.URLError, OSError) as e:
        print(f"lfq: Langfuse not reachable at {BASE} ({getattr(e, 'reason', e)}); start it with: lf up",
              file=sys.stderr)
        return 2

    if args.trace:
        print_trace([o for o in obs if o["traceId"].startswith(args.trace)])
    elif args.json:
        print(json.dumps(summarise(obs), indent=1))
    else:
        print_rows(summarise(obs))
    return 0


if __name__ == "__main__":
    sys.exit(main())
