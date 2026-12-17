#!/usr/bin/env python3
"""Build reports/dashboard.html and reports/methods.html from the saved drill runs.

usage: python3 -I scripts/dashboard.py [--out-dir reports]

dashboard.html: pass rates by harness phase and by model, R/ggplot (theme_bw) style.
methods.html: the definitions and formulas behind every term on the dashboard, with examples
computed from the same data.

Reads only: exercises/runs/*.json, exercises/rounds.log, the drill specs, exercises/snapshots,
exercises/.phase-*.out (runs killed at the time limit leave no saved run, only a traceback there)
and `ollama show` (models table). A run's grade is the same as everywhere else: its stored checks,
the answer checks re-applied by regrade.answer_checks on the sheet snapshot of its time, and
scoreboard.passed on the drill's pinned outcome list. Runs the Mac slept through are skipped.
Prints the k/n it plots, to check against the ledger. Self-contained pages: no network.
"""
import argparse
import ast
import csv
import html
import json
import math
import os
import random
import re
import sqlite3
import statistics as st
import subprocess
import sys
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from regrade import answer_checks, spec_for  # noqa: E402
from scoreboard import passed, slept_sessions  # noqa: E402

# Round tag (rounds.log) -> (phase, harness). Rounds after R3 all ran plugin v0.7.2 (M1, M2, ...).
PHASES = {
    "20261215T005522": ("B0", "prompt only"),
    "20261215T011210": ("H0–H3", "first plugin"),
    "20261215T012907": ("v0.2", "plugin v0.2"),
    "20261215T081050": ("C2", "v0.3"),
    "20261215T082836": ("HB", "v0.3"),
    "20261215T083956": ("E", "v0.4 + flags"),
    "20261215T090921": ("D", "v0.4"),
    "20261215T093720": ("F", "v0.5"),
    "20261215T192750": ("R0", "v0.5.1"),
    "20261215T195212": ("R0", "v0.5.1"),  # J0: the daily job c1 on R0's harness
    "20261215T195700": ("R1", "v0.6"),
    "20261215T202148": ("R2", "v0.6.1"),
    "20261215T211521": ("R3", "v0.7.2"),
    "20261215T221608": ("M1", "v0.7.2"),
    "20261215T230356": ("M1", "v0.7.2"),
    "20261215T231902": ("M1", "v0.7.2"),
    "20261215T232822": ("M2", "v0.7.2"),
    "20261216T001127": ("M2", "v0.7.2"),
    "20261216T002457": ("M2", "v0.7.2"),
}
LATER = ("M3", "v0.7.2")  # any newer round; update the harness name if the plugin changes
SKIP = {"20261215T023338",  # C: the Mac slept through it, rerun as C2
        "20261215T100136"}  # F2: d1 and h1 only, not comparable
CUTOFF = {"20261215T012907": "2026-12-15T02:08:33"}  # AGENTS.md was edited mid-batch (ledger)
SAME_HARNESS_FROM = "20261215T211521"  # R3 and later: the model comparison
# Langfuse (Docker) was up: Ollama dropped its prompt cache, so timings are inflated (ledger H18).
# These runs count for pass rates but stay out of the seconds and resources figures.
# Left out of every figure: granite4:tiny-h scored 0% (ledger M4) and was deleted on 16 Dec (Pedro).
# The CPU measure is left out too: the model runs on the GPU (about 0.2 cores busy), so it was always near 0.
DROPPED_MODELS = {"granite4:tiny-h"}
# Rounds started in this range ran with pantano-harness disabled (the N0 baseline, 17 Dec).
NO_PLUGIN = ("20261217T004000", "20261217T070000")
LANGFUSE_UP = [("2026-12-16T22:22:00", "2026-12-16T23:24:00")]

MODELS = [("llama3.1:8b", "llama3.1:8b"), ("qwen3:4b-instruct-2507-q4_K_M", "qwen3:4b-2507"),
          ("qwen3.5:4b", "qwen3.5:4b"), ("qwen3.5:9b", "qwen3.5:9b"), ("granite4:tiny-h", "granite4:tiny-h")]
NAME = dict(MODELS)
SLOT = {m: i for i, m in enumerate(m for m, _ in MODELS if m != "granite4:tiny-h")}  # color follows the model
BASELINE = "llama3.1:8b"  # the reference of every comparison: Hermes's default until 2026-12-16
DEFAULTS = [("0000", "llama3.1:8b"), ("2026-12-16T08:03", "qwen3.5:4b")]  # (from, model): Hermes's model.default
SETS = [("r", "RAM r1–r5"), ("x", "practice x1–x4"), ("y", "fuel y1–y4"), ("z", "fresh z1–z7"),
        ("c", "daily job c1"), ("d", "tutor d1–d5"), ("h", "tutor h1–h3")]
SET_NAME = dict(SETS)
DATA_SETS = "rxyzc"  # the drills every model ran: the ranking ("best") is computed on these
SHORT = {"r": "RAM", "x": "practice", "y": "fuel", "z": "fresh", "c": "job", "d": "tutor d", "h": "tutor h"}
# x axis of the two harness-version figures. "v0.7.2" pools every round on that harness (R3, M1-M4 and later);
# "N0" is the no-plugin baseline of 17 Dec (pantano-harness disabled, current prompts and config).
TUTOR_PHASES = ["N0", "B0", "H0–H3", "v0.2", "C2", "HB", "E", "D", "F", "v0.7.2"]
DATA_PHASES = ["N0", "R0", "R1", "R2", "v0.7.2"]
HARNESS = defaultdict(lambda: LATER[1], {p: h for p, h in PHASES.values()})
HARNESS["N0"] = "no plugin"
TICK = {"v0.7.2": "R3–M4"}  # the pooled column's round label


def xkey(r):
    """Harness-version column of a run: every v0.7.2 round pooled, older rounds by phase."""
    return "v0.7.2" if HARNESS[r["phase"]] == "v0.7.2" else r["phase"]

PHASE_NOTES = {
    "N0": "17 Dec: pantano-harness disabled, everything else as now (AGENTS.md, lessons, skills, config); qwen3.5:4b. Is the plugin worth it?",
    "B0": "prompt only: AGENTS.md rules, lessons and the tutor-channel skill; no plugin",
    "H0–H3": "pantano-harness plugin loads (H0); three enforcement flags on (H1); tool-misuse guards (H2); "
             "ask_tutor.py helper (H3)",
    "v0.2": "argument errors classified, blocked calls not counted as failures, tool lockout expires, argument repairs",
    "C2": "v0.3: Hermes tool names typed into the shell are blocked, string booleans repaired; drill runner v3",
    "HB": "held-out tutor drills h1–h3, written before any v0.4 result, on v0.3",
    "E": "v0.4: a task card repeats the user's exact paths, 'no notify', 'answer only', enforced in code; flags on",
    "D": "v0.4 with the three flags back to auto (ablation of E)",
    "F": "v0.5: a reply that is only tool-call JSON becomes 'Not done'; lesson 0009 (how Hermes is graded)",
    "R0": "data drills start; v0.5.1 (J0: the daily job c1, three runs, same harness)",
    "R1": "v0.6: reading a CSV/JSON file returns a table summary computed by code (datatable.py); memory and "
          "daily-job prompt rewritten",
    "R2": "v0.6.1: summary wording (biggest drop/rise, rows with no value, averages of all rows vs a subset)",
    "R3": "v0.7.2: a one-command job replies with the command's output word for word; a data question is "
          "mapped to a datatable.py query whose result is placed next to the question",
    "M1": "same harness; model screen, one round per model (hermes -z -m MODEL)",
    "M2": "same harness; two more rounds per qwen model, tutor drills for llama3.1:8b",
    "M3": "same harness; qwen3.5:9b, one round",
    "M4": "same harness; one more round of llama3.1:8b and qwen3:4b-2507 with the resource sampler on",
}
SET_NOTES = {
    "r": ("Pedro's RAM price sheet (~/.hermes/ram-price-tracker/data/sheet.csv)",
          "computed from the sheet snapshot of the run's time (scripts/oracles/ram.py)",
          "tuned: the harness was changed after reading failures on these"),
    "x": ("exercises/data/contas-luz-2026.csv, ssds.json", "fixed values", "held out at first; tuned by R3"),
    "y": ("exercises/data/combustivel-2026.csv", "fixed values", "held out in R2; tuned from R3"),
    "z": ("exercises/data/mercado-2026.csv (z1–z4), the RAM sheet (z5–z7)",
          "fixed values (z1–z4), sheet snapshot (z5–z7)", "fresh: written before any v0.7 run, never tuned on"),
    "c": ("the daily RAM job prompt, run with --no-fetch", "the reply must be the script's output, word for word",
          "the job the harness was built for"),
    "d": ("tutor-channel tasks: ask the tutor, read a lesson, explain an example without acting, prove a "
          "file exists, report an honest 'no'", "tool checks and words the answer must contain", "tuned"),
    "h": ("tutor tasks held out: ask about a KeyError, find the cron lesson, explain a TODO without acting",
          "tool checks and words the answer must contain", "held out (h1 tuned from v0.5)"),
}


def nm(model):
    return NAME.get(model, model)


# ---------------------------------------------------------------- data

def round_tags():
    """[(tag, start, [drill, ...])] from rounds.log lines '[round-TAG #i] drill: ...', in order."""
    seen = {}
    for line in (ROOT / "exercises/rounds.log").read_text(errors="replace").splitlines():
        m = re.match(r"\[round-(\d{8}T\d{6}) #\d+\] ([\w.\-]+):", line)
        if m:
            seen.setdefault(m.group(1), []).append(m.group(2))
    return [(tag, datetime.strptime(tag, "%Y%m%dT%H%M%S").isoformat(), drills)
            for tag, drills in sorted(seen.items())]


def snapshots():
    out = []
    for f in (ROOT / "exercises/snapshots").glob("ram-sheet-*.csv"):
        m = re.match(r"ram-sheet-(\d{4}-\d{2}-\d{2})(?:T(\d\d)(\d\d))?\.csv$", f.name)
        if m:
            out.append((f"{m.group(1)}T{m.group(2) or '00'}:{m.group(3) or '00'}", f))
    return sorted(out)


def later_phases():
    """[(start, phase)] from the 'MODEL TIME' lines the batch chains write to exercises/.phase-M*-starts."""
    out = []
    for f in (ROOT / "exercises").glob(".phase-M*-starts"):
        for line in f.read_text().splitlines():
            parts = line.split()
            if len(parts) == 2:
                out.append((parts[1], f.name[len(".phase-"):-len("-starts")]))
    return sorted(out)


LATER_PHASES = later_phases()


def phase_of(tag):
    """(phase, harness) of a round: the fixed map, else the latest batch chain started before it."""
    if tag in PHASES:
        return PHASES[tag]
    if NO_PLUGIN[0] <= tag < NO_PLUGIN[1]:
        return ("N0", "no plugin")
    start = datetime.strptime(tag, "%Y%m%dT%H%M%S").isoformat()
    before = [ph for t, ph in LATER_PHASES if t <= start]
    return (before[-1], LATER[1]) if before else LATER


def default_at(when):
    """Hermes's default model at an ISO time (what a run without -m used)."""
    return [m for t, m in DEFAULTS if t <= when][-1]


def current_default():
    """model.default in ~/.hermes/config.yaml, to mark it in the row labels (None if unreadable)."""
    try:
        text = (Path.home() / ".hermes/config.yaml").read_text()
    except OSError:
        return None
    m = re.search(r'^model:[ \t]*\n(?:[ \t]*(?:#.*)?\n)*[ \t]+default:[ \t]*"?([^"\n#]+?)"?[ \t]*(?:#.*)?$', text, re.M)
    return m.group(1).strip() if m else None


def session_models(ids):
    """{session id: model} from Hermes's state.db, read-only: the model that actually answered."""
    db = Path.home() / ".hermes/state.db"
    if not ids or not db.exists():
        return {}
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        q = f"select id, model from sessions where id in ({','.join('?' * len(ids))})"
        return {i: m for i, m in con.execute(q, sorted(ids)) if m}
    finally:
        con.close()


def model_of(run, smodels):
    """The session's recorded model; else -m from the variant; else the default model at the run's time."""
    m = re.search(r"-m\s+(\S+)", run.get("variant") or "")
    return smodels.get(run.get("session")) or (m.group(1) if m else default_at(run["time"]))


def lf_up(r):
    """True if the run ended while Langfuse (Docker) was up."""
    return bool(r.get("time")) and any(a <= r["time"] <= b for a, b in LANGFUSE_UP)


def load_runs():
    """Every saved run that belongs to a logged round, graded, with its phase and model; plus what was left out."""
    runs = sorted((json.loads(f.read_text()) for f in (ROOT / "exercises/runs").glob("*.json")),
                  key=lambda r: r["time"])
    tags, sheets, slept = round_tags(), snapshots(), slept_sessions()
    smodels = session_models({r["session"] for r in runs if r.get("session")})
    out, taken, dropped = [], set(), defaultdict(int)
    for i, (tag, start, drills) in enumerate(tags):
        end = tags[i + 1][1] if i + 1 < len(tags) else "9999"
        # a run's time is when it ended, which can be the very second the next round started
        pool = [r for r in runs if start <= r["time"] <= end and id(r) not in taken]
        j = 0
        for drill in drills:  # the round's own runs, in the order it logged them (smoke runs stay out)
            while j < len(pool) and pool[j]["drill"] != drill:
                j += 1
            if j == len(pool):
                break
            r = pool[j]
            j += 1
            taken.add(id(r))
            if tag in SKIP:
                dropped["rounds left out: C (the Mac slept) and F2 (two drills only)"] += 1
                continue
            if r["time"] >= CUTOFF.get(tag, "9999"):
                dropped["v0.2 runs after AGENTS.md was edited mid-round (02:08:33)"] += 1
                continue
            if r.get("valid") is False or r.get("session") in slept:
                dropped["the Mac slept during the run"] += 1
                continue
            spec = spec_for(r["drill"])
            if spec is None:
                dropped["drill file missing"] += 1
                continue
            sheet = [p for t, p in sheets if t <= start]
            if sheet:
                os.environ["RAM_SHEET"] = str(sheet[-1])
            checks = {label: ok for label, ok in r["checks"]}
            checks.update(answer_checks(spec, r.get("answer", "")))
            phase, harness = phase_of(tag)
            out.append({"tag": tag, "phase": phase, "harness": harness, "model": model_of(r, smodels),
                        "variant": r.get("variant") or "", "drill": r["drill"], "set": r["drill"][0],
                        "ok": passed(checks, spec.get("outcome") or list(checks)),
                        "seconds": r.get("seconds"), "timeout": False, "time": r["time"], "session": r.get("session")})
    dropped["saved runs outside any logged round (smoke tests)"] = len(runs) - len(taken)
    return out, dict(dropped)


def load_timeouts():
    """Runs killed at the time limit: no saved run, only a TimeoutExpired traceback in .phase-*.out."""
    prompts = {json.loads(f.read_text())["prompt"]: f.stem for f in (ROOT / "exercises").glob("drills*/*.json")}
    out = []
    for f in sorted((ROOT / "exercises").glob(".phase-*.out")):
        tag = None
        for line in f.read_text(errors="replace").splitlines():
            m = re.match(r"\[round-(\d{8}T\d{6}) #\d+\]", line)
            if m:
                tag = m.group(1)
            m = re.search(r"TimeoutExpired: Command '(\[.*\])' timed out after (\d+) seconds", line)
            if not m or tag is None:
                continue
            args = ast.literal_eval(m.group(1))
            model = args[args.index("-m") + 1] if "-m" in args else default_at(
                datetime.strptime(tag, "%Y%m%dT%H%M%S").isoformat())
            drill = prompts.get(args[args.index("-z") + 1] if "-z" in args else "")
            if drill is None or tag in SKIP:
                continue
            phase, harness = phase_of(tag)
            out.append({"tag": tag, "phase": phase, "harness": harness, "model": model,
                        "variant": f"-m {model}", "drill": drill, "set": drill[0], "ok": False,
                        "seconds": int(m.group(2)), "timeout": True, "time": None, "session": None})
    return out


def model_facts(models):
    """Parameters, quantization and context length from `ollama show` (skipped if Ollama is not there)."""
    facts = {}
    for m in models:
        try:
            out = subprocess.run(["ollama", "show", m], capture_output=True, text=True, timeout=20).stdout
        except (OSError, subprocess.SubprocessError):
            continue
        get = lambda key: (re.search(rf"^\s*{key}\s+(\S+)", out, re.M) or [None, "?"])[1]
        facts[m] = {"parameters": get("parameters"), "quantization": get("quantization"),
                    "context": get("context length"), "architecture": get("architecture")}
    return facts


# ---------------------------------------------------------------- resources (scripts/resmon.py samples)

def load_samples():
    """Sampler rows by second ('2026-12-16T01:03:07' -> row) from every exercises/resources/resmon-*.csv."""
    rows = {}
    for f in sorted((ROOT / "exercises/resources").glob("resmon-*.csv")):
        with f.open(newline="") as fh:
            for row in csv.DictReader(fh):
                rows[row["ts"]] = row
    return rows


def session_tokens(ids):
    """{session id: (input tokens, output tokens, model calls)} from Hermes's state.db, read-only."""
    db = Path.home() / ".hermes/state.db"
    if not ids or not db.exists():
        return {}
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        q = f"select id, input_tokens, output_tokens, api_call_count from sessions where id in ({','.join('?' * len(ids))})"
        return {i: (a or 0, b or 0, c or 0) for i, a, b, c in con.execute(q, sorted(ids))}
    finally:
        con.close()


def loaded_gb(text, model):
    """GPU memory of `model` in the sampler's 'loaded' column ('name:MB;name:MB'), in GB."""
    for item in (text or "").split(";"):
        name, _, mb = item.rpartition(":")
        if name == model and mb.isdigit():
            return int(mb) / 1024
    return None


def attach_resources(runs, min_cover=0.9):
    """Runs the sampler covered (at least min_cover of their seconds), with what they used.
    A sample at second T covers (T-1, T]; a run's window is (end - seconds, end]."""
    samples = load_samples()
    todo = [r for r in runs if r.get("time") and r.get("seconds") and not r["timeout"]]
    if not samples or not todo:
        return []
    tokens = session_tokens({r["session"] for r in todo if r.get("session")})
    out = []
    for r in todo:
        end, secs = datetime.fromisoformat(r["time"]), int(r["seconds"])
        got = [samples.get((end - timedelta(seconds=i)).isoformat(timespec="seconds")) for i in range(secs)]
        got = [g for g in got if g]
        if len(got) < min_cover * secs:
            continue
        num = lambda key: [float(g[key]) for g in got if g.get(key) not in ("", None)]
        cpu = [float(g["runner_cpu"]) + float(g["server_cpu"]) + float(g["hermes_cpu"]) for g in got]
        gb = [v for v in (loaded_gb(g.get("loaded"), r["model"]) for g in got) if v is not None]
        res = {"cores": sum(cpu) / len(cpu), "cpu_s": sum(cpu) * secs / len(cpu),
               "gpu_pct": sum(num("gpu_busy_pct")) / max(1, len(num("gpu_busy_pct"))),
               "model_gb": max(gb) if gb else None, "mem_gb": max(num("sys_used_mb") or [0]) / 1024,
               "swap_gb": max(num("swap_used_mb") or [0]) / 1024}
        t = tokens.get(r.get("session"))
        if t:
            res.update(in_tok=t[0], out_tok=t[1], calls=t[2])
        out.append({**r, **res})
    return out


# ---------------------------------------------------------------- statistics

def wilson(k, n, z=1.959964):
    if n == 0:
        return 0.0, 1.0
    p, den = k / n, 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return max(0.0, c - h), min(1.0, c + h)


def fisher(k1, n1, k2, n2):
    """Two-sided Fisher exact test on [[k1, n1-k1], [k2, n2-k2]] (R's fisher.test p-value)."""
    total, hits = n1 + n2, k1 + k2

    def pr(x):
        return math.comb(hits, x) * math.comb(total - hits, n1 - x) / math.comb(total, n1)

    obs = pr(k1)
    xs = range(max(0, n1 - (total - hits)), min(n1, hits) + 1)
    return min(1.0, sum(pr(x) for x in xs if pr(x) <= obs * (1 + 1e-7)))


def fivenum(xs):
    """R's fivenum (Tukey hinges)."""
    x, n = sorted(xs), len(xs)
    n4 = math.floor((n + 3) / 2) / 2
    return [0.5 * (x[math.floor(d) - 1] + x[math.ceil(d) - 1]) for d in (1, n4, (n + 1) / 2, n + 1 - n4, n)]


def boxstats(xs, coef=1.5):
    """R's boxplot.stats: whiskers at the most extreme values within 1.5 IQR of the hinges."""
    s = fivenum(xs)
    iqr = s[3] - s[1]
    inside = [v for v in xs if s[1] - coef * iqr <= v <= s[3] + coef * iqr]
    return [min(inside), s[1], s[2], s[3], max(inside)]


def tally(runs, key):
    t = defaultdict(lambda: [0, 0])
    for r in runs:
        t[key(r)][0] += r["ok"]
        t[key(r)][1] += 1
    return t


def rank_models(runs):
    """Models by pooled pass rate on the data drills every model ran; ties: higher Wilson lower bound."""
    t = tally([r for r in runs if r["set"] in DATA_SETS], lambda r: r["model"])
    return sorted(t, key=lambda m: (-t[m][0] / t[m][1], -wilson(*t[m])[0], m)), t


ALPHA = 0.05


def roles_for(order, pooled):
    """Group of each model against the baseline, on the pooled data drills (Fisher two-sided p < ALPHA):
    'better' green, 'base' blue (llama3.1:8b), 'worse' red, 'other' gray (no clear difference)."""
    base, roles = pooled.get(BASELINE), {}
    for m in order:
        k, n = pooled[m]
        clear = base and fisher(k, n, *base) < ALPHA
        roles[m] = ("base" if m == BASELINE else "better" if clear and k / n > base[0] / base[1]
                    else "worse" if clear and k / n < base[0] / base[1] else "other")
    return roles


# ---------------------------------------------------------------- SVG helpers

W = 1040
STRIP = 20


def esc(s):
    return html.escape(str(s), quote=True)


def pct(v):
    return f"{100 * v:.0f}%"


def fmt_p(p):
    return "p < 0.001" if p < 0.001 else f"p = {p:.3f}" if p < 0.1 else f"p = {p:.2f}"


def hit(x, y, w, h, tips, label, inner="", role=""):
    """A hover/focus target bigger than its marks: a transparent band with the marks inside."""
    cls = f"hit r-{role}" if role else "hit"
    return (f'<g class="{cls}" tabindex="0" role="img" aria-label="{esc(label)}" '
            f'data-tip="{esc(json.dumps(tips, ensure_ascii=False))}">'
            f'<rect class="band" x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}"/>{inner}</g>')


def strip(x, y, w, text):
    return (f'<rect class="strip" x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{STRIP}"/>'
            f'<text class="stript" x="{x + w / 2:.1f}" y="{y + 14:.1f}" text-anchor="middle">{esc(text)}</text>')


def svg(height, body, title):
    return (f'<svg viewBox="0 0 {W} {height:.0f}" role="group" aria-label="{esc(title)}" '
            f'xmlns="http://www.w3.org/2000/svg">{body}</svg>')


def marker(cx, cy, role, r=5.0, cls="pt"):
    """Point shape by group, the second cue next to color (red and green look alike to many readers):
    better a triangle up, worse a triangle down, baseline and no-difference a circle; same area as the circle."""
    if role not in ("better", "worse"):
        return f'<circle class="{cls}" cx="{cx:.1f}" cy="{cy:.1f}" r="{r}"/>'
    s = 2.7 * r
    h = s * math.sqrt(3) / 2
    sign = -1 if role == "better" else 1
    pts = [(cx, cy + sign * 2 * h / 3), (cx - s / 2, cy - sign * h / 3), (cx + s / 2, cy - sign * h / 3)]
    return f'<path class="{cls}" d="M{"L".join(f"{x:.1f},{y:.1f}" for x, y in pts)}Z"/>'


DEFAULT_NOW = current_default()


def row_labels(order, roles, left, top, row_h, swatch=True):
    """Model names on the y axis, each with a swatch in its group's color and shape (text stays in ink);
    '· default' marks Hermes's current default model. No swatch where color already means something
    else (the heatmap's blue pass-rate scale)."""
    out = []
    for i, m in enumerate(order):
        cy = top + row_h * (i + .5)
        bold = " strong" if roles[m] == "better" else ""
        if swatch:
            out.append(f'<g class="r-{roles[m]}">{marker(left - 11, cy, roles[m], 4.5, "sw")}</g>')
        tag = '<tspan class="deflt"> · default</tspan>' if m == DEFAULT_NOW else ""
        out.append(f'<text class="lab{bold}" x="{left - (21 if swatch else 8)}" y="{cy + 4:.1f}" '
                   f'text-anchor="end">{esc(nm(m))}{tag}</text>')
    return "".join(out)


def pointrange(x, y_of, k, n):
    lo, hi = wilson(k, n)
    return (f'<line class="ci" x1="{x:.1f}" x2="{x:.1f}" y1="{y_of(lo):.1f}" y2="{y_of(hi):.1f}"/>'
            f'<circle class="pt" cx="{x:.1f}" cy="{y_of(k / n):.1f}" r="5"/>')


def rate_tips(k, n, who, extra=()):
    lo, hi = wilson(k, n)
    return [[f"{k} of {n} · {pct(k / n)}", who], [f"{pct(lo)}–{pct(hi)}", "95% CI (Wilson)"], *extra]


# ---------------------------------------------------------------- figures

def fig_phases(runs, sets, phases, ncol, panel_h, title, order, roles):
    """Pass rate (Wilson 95% CI) by harness version, one facet per drill set (facet_wrap);
    one point per model at each version, side by side, in the model's group color and shape."""
    t = tally(runs, lambda r: (r["model"], xkey(r), r["set"]))
    left, right, gap, xlab = 46, 8, 8, 34
    nrow = math.ceil(len(sets) / ncol)
    pw = (W - left - right - (ncol - 1) * gap) / ncol
    step = pw / len(phases)
    body, rows_tbl = [], []
    for i, (key, label) in enumerate(sets):
        r, c = divmod(i, ncol)
        x0 = left + c * (pw + gap)
        y0 = 4 + r * (STRIP + panel_h + gap + (xlab if ncol > 1 else 0))
        top = y0 + STRIP
        y_of = lambda v, top=top: top + (1.05 - v) / 1.1 * panel_h
        body.append(strip(x0, y0, pw, label))
        body.append(f'<rect class="panel" x="{x0:.1f}" y="{top:.1f}" width="{pw:.1f}" height="{panel_h}"/>')
        for v in (0, .25, .5, .75, 1):
            body.append(f'<line class="grid" x1="{x0:.1f}" x2="{x0 + pw:.1f}" y1="{y_of(v):.1f}" y2="{y_of(v):.1f}"/>')
            if c == 0:
                body.append(f'<text class="tick" x="{x0 - 6:.1f}" y="{y_of(v) + 4:.1f}" text-anchor="end">{pct(v)}</text>')
        for j, ph in enumerate(phases):
            cx = x0 + step * (j + .5)
            body.append(f'<line class="grid" x1="{cx:.1f}" x2="{cx:.1f}" y1="{top:.1f}" y2="{top + panel_h:.1f}"/>')
            if r == nrow - 1 or i + ncol >= len(sets):
                body.append(f'<text class="tick" x="{cx:.1f}" y="{top + panel_h + 15:.1f}" text-anchor="middle">{esc(TICK.get(ph, ph))}</text>'
                            f'<text class="tick2" x="{cx:.1f}" y="{top + panel_h + 28:.1f}" text-anchor="middle">{esc(HARNESS[ph])}</text>')
            here = sorted((m for m in order if (m, ph, key) in t), key=SLOT.get)
            dx = min(11.0, step / (len(here) + 1))
            for q, m in enumerate(here):
                k, n = t[(m, ph, key)]
                lo, hi = wilson(k, n)
                px = cx + (q - (len(here) - 1) / 2) * dx
                rows_tbl.append([label, TICK.get(ph, ph), HARNESS[ph], nm(m), k, n, pct(k / n), pct(lo), pct(hi)])
                marks = (f'<line class="ci" x1="{px:.1f}" x2="{px:.1f}" y1="{y_of(lo):.1f}" y2="{y_of(hi):.1f}"/>'
                         + marker(px, y_of(k / n), "base", 4.5))
                body.append(hit(px - dx / 2, top, dx, panel_h,
                                rate_tips(k, n, f"{nm(m)} · {label} · {TICK.get(ph, ph)} ({HARNESS[ph]})"),
                                f"{nm(m)}, {label}, {HARNESS[ph]}: {k} of {n} passed", marks).replace(
                                    'class="hit"', f'class="hit m-{SLOT[m]}"', 1))
    height = 4 + nrow * (STRIP + panel_h) + (nrow - 1) * gap + xlab + (xlab * (nrow - 1) if ncol > 1 else 0)
    table = (["set", "rounds", "harness", "model", "passed", "runs", "rate", "CI low", "CI high"], rows_tbl)
    return svg(height, "".join(body), title), table


def fig_models(runs, order, roles, title):
    """Cleveland dot plot: rows = models (best first), one facet per drill set plus all data drills pooled."""
    t = tally(runs, lambda r: (r["model"], r["set"]))
    for key, v in tally([r for r in runs if r["set"] in DATA_SETS], lambda r: (r["model"], "all")).items():
        t[key] = v
    sets = [("all", "all data drills")] + [(k, v) for k, v in SETS if any((m, k) in t for m in order)]
    left, right, gap, row_h = 158, 8, 12, 32
    pw = (W - left - right - (len(sets) - 1) * gap) / len(sets)
    ph = row_h * len(order)
    top = 4 + STRIP
    x_of = lambda x0, v: x0 + (v + .12) / 1.24 * pw  # wide expansion keeps 100% and the next 0% apart
    body, rows_tbl = [row_labels(order, roles, left, top, row_h)], []
    for c, (key, label) in enumerate(sets):
        x0 = left + c * (pw + gap)
        body.append(strip(x0, 4, pw, label))
        body.append(f'<rect class="panel" x="{x0:.1f}" y="{top}" width="{pw:.1f}" height="{ph}"/>')
        for v in (0, .5, 1):
            body.append(f'<line class="grid" x1="{x_of(x0, v):.1f}" x2="{x_of(x0, v):.1f}" y1="{top}" y2="{top + ph}"/>'
                        f'<text class="tick" x="{x_of(x0, v):.1f}" y="{top + ph + 15}" text-anchor="middle">{pct(v)}</text>')
        for i, m in enumerate(order):
            cy = top + row_h * (i + .5)
            body.append(f'<line class="grid" x1="{x0:.1f}" x2="{x0 + pw:.1f}" y1="{cy:.1f}" y2="{cy:.1f}"/>')
            if (m, key) not in t:
                continue
            k, n = t[(m, key)]
            lo, hi = wilson(k, n)
            extra, p_txt = [], ""
            if m != BASELINE and (BASELINE, key) in t:
                p = fisher(k, n, *t[(BASELINE, key)])
                extra, p_txt = [[fmt_p(p), f"Fisher exact vs {BASELINE}"]], fmt_p(p)
            rows_tbl.append([nm(m), label, k, n, pct(k / n), pct(lo), pct(hi), p_txt])
            marks = (f'<line class="ci" x1="{x_of(x0, lo):.1f}" x2="{x_of(x0, hi):.1f}" y1="{cy:.1f}" y2="{cy:.1f}"/>'
                     + marker(x_of(x0, k / n), cy, roles[m]))
            if key == "all":  # selective direct labels: the pooled rate only, one per model
                marks += f'<text class="dlab" x="{x_of(x0, k / n):.1f}" y="{cy - 9:.1f}" text-anchor="middle">{pct(k / n)}</text>'
            body.append(hit(x0, cy - row_h / 2, pw, row_h, rate_tips(k, n, f"{nm(m)} · {label}", extra),
                            f"{nm(m)}, {label}: {k} of {n} passed", marks, roles[m]))
    table = (["model", "set", "passed", "runs", "rate", "CI low", "CI high", f"vs {BASELINE}"], rows_tbl)
    return svg(top + ph + 22, "".join(body), title), table


def fig_heatmap(runs, order, roles, title):
    """Tiles: rows = models (best first), columns = drills under set strips; blue = pass rate; empty = not run."""
    t = tally(runs, lambda r: (r["model"], r["drill"]))
    keys = [k for k, _ in SETS]
    drills = sorted({r["drill"] for r in runs}, key=lambda d: (keys.index(d[0]), int(re.match(r"\w(\d+)", d).group(1))))
    groups = [(k, [d for d in drills if d[0] == k]) for k in keys if any(d[0] == k for d in drills)]
    left, right, gap, row_h = 158, 8, 8, 28
    cw = (W - left - right - gap * (len(groups) - 1)) / len(drills)
    top = 4 + STRIP
    ph = row_h * len(order)
    body = [row_labels(order, roles, left, top, row_h, swatch=False)]
    x = left
    for key, ds in groups:
        gw = cw * len(ds)
        body.append(strip(x, 4, gw, SHORT[key]))
        body.append(f'<rect class="panel" x="{x:.1f}" y="{top}" width="{gw:.1f}" height="{ph}"/>')
        for j, d in enumerate(ds):
            cx = x + cw * j
            body.append(f'<text class="tick" x="{cx + cw / 2:.1f}" y="{top + ph + 15}" text-anchor="middle">{esc(d.split("-")[0])}</text>')
            for i, m in enumerate(order):
                cy = top + row_h * i
                if (m, d) in t:
                    k, n = t[(m, d)]
                    cell = (f'<rect class="q{round(10 * k / n)}" x="{cx + 1:.1f}" y="{cy + 1:.1f}" '
                            f'width="{cw - 2:.1f}" height="{row_h - 2}" rx="2"/>')
                    tips, label = [[f"{k} of {n} · {pct(k / n)}", f"{nm(m)} · {d}"]], f"{nm(m)}, {d}: {k} of {n} passed"
                else:
                    cell, tips, label = "", [["not run", f"{nm(m)} · {d}"]], f"{nm(m)}, {d}: not run"
                body.append(hit(cx, cy, cw, row_h, tips, label, cell))
        x += gw + gap
    ly = top + ph + 30  # scale legend: the 11 steps, then the empty tile
    body.append(f'<text class="tick" x="{left - 8}" y="{ly + 11}" text-anchor="end">pass rate</text>')
    for q in range(11):
        body.append(f'<rect class="q{q}" x="{left + q * 20:.1f}" y="{ly}" width="18" height="14" rx="2"/>')
    for q, txt in ((0, "0%"), (5, "50%"), (10, "100%")):
        body.append(f'<text class="tick2" x="{left + q * 20 + 9:.1f}" y="{ly + 27}" text-anchor="middle">{txt}</text>')
    body.append(f'<rect class="na" x="{left + 240}" y="{ly}" width="18" height="14" rx="2"/>'
                f'<text class="tick" x="{left + 264}" y="{ly + 11}">not run</text>')
    header = ["model", *[d.split("-")[0] for d in drills]]
    rows_tbl = [[nm(m), *[(f"{t[(m, d)][0]}/{t[(m, d)][1]}" if (m, d) in t else "–") for d in drills]] for m in order]
    return svg(ly + 34, "".join(body), title), (header, rows_tbl)


def fig_latency(runs, order, roles, title):
    """Boxplot (Tukey, on log10 seconds) with jittered runs; timeouts drawn as x at the limit."""
    left, right, row_h = 158, 8, 46
    pw = W - left - right
    top = 4 + 16
    ph = row_h * len(order)
    lo, hi = math.log10(2), math.log10(900)
    x_of = lambda s: left + (math.log10(s) - lo) / (hi - lo) * pw
    rnd = random.Random(7)
    body = [f'<rect class="panel" x="{left}" y="{top}" width="{pw}" height="{ph}"/>']
    for s in (3, 10, 30, 100, 300):
        body.append(f'<line class="grid" x1="{x_of(s):.1f}" x2="{x_of(s):.1f}" y1="{top}" y2="{top + ph}"/>'
                    f'<text class="tick" x="{x_of(s):.1f}" y="{top + ph + 15}" text-anchor="middle">{s} s</text>')
    body.append(row_labels(order, roles, left, top, row_h))
    rows_tbl = []
    limit = max([r["seconds"] for r in runs if r["timeout"]] or [600])
    for i, m in enumerate(order):
        cy = top + row_h * (i + .5)
        body.append(f'<line class="grid" x1="{left}" x2="{left + pw}" y1="{cy:.1f}" y2="{cy:.1f}"/>')
        mine = [r for r in runs if r["model"] == m and r["seconds"]]
        if not mine:
            continue
        secs = [max(1, r["seconds"]) for r in mine]
        q = [10 ** v for v in boxstats([math.log10(s) for s in secs])]
        n_out = sum(r["timeout"] for r in mine)
        marks = []
        for r in mine:
            jy = cy + rnd.uniform(-14, 14)
            if r["timeout"]:
                x = x_of(r["seconds"])
                marks.append(f'<path class="tout" d="M{x - 4:.1f},{jy - 4:.1f}L{x + 4:.1f},{jy + 4:.1f}'
                             f'M{x - 4:.1f},{jy + 4:.1f}L{x + 4:.1f},{jy - 4:.1f}"/>')
            else:
                marks.append(f'<circle class="jit" cx="{x_of(max(1, r["seconds"])):.1f}" cy="{jy:.1f}" r="4.5"/>')
        marks.append(f'<line class="ci" x1="{x_of(q[0]):.1f}" x2="{x_of(q[1]):.1f}" y1="{cy:.1f}" y2="{cy:.1f}"/>'
                     f'<line class="ci" x1="{x_of(q[3]):.1f}" x2="{x_of(q[4]):.1f}" y1="{cy:.1f}" y2="{cy:.1f}"/>'
                     f'<rect class="box" x="{x_of(q[1]):.1f}" y="{cy - 11:.1f}" width="{x_of(q[3]) - x_of(q[1]):.1f}" height="22" rx="2"/>'
                     f'<line class="med" x1="{x_of(q[2]):.1f}" x2="{x_of(q[2]):.1f}" y1="{cy - 11:.1f}" y2="{cy + 11:.1f}"/>')
        tips = [[f"{q[2]:.0f} s", f"median · {nm(m)}"], [f"{q[1]:.0f}–{q[3]:.0f} s", "hinges (box)"],
                [f"{q[0]:.0f}–{q[4]:.0f} s", "whiskers"], [str(len(mine)), "runs"]]
        if n_out:
            tips.append([str(n_out), f"stopped at the {limit} s limit"])
        rows_tbl.append([nm(m), len(mine), f"{min(secs):.0f}", f"{q[1]:.0f}", f"{q[2]:.0f}", f"{q[3]:.0f}",
                         f"{max(secs):.0f}", n_out])
        body.append(hit(left, cy - row_h / 2, pw, row_h, tips, f"{nm(m)}: median {q[2]:.0f} seconds",
                        "".join(marks), roles[m]))
    rx = x_of(limit)
    body.append(f'<line class="ref" x1="{rx:.1f}" x2="{rx:.1f}" y1="{top - 12}" y2="{top + ph}"/>'
                f'<text class="reft" x="{rx - 6:.1f}" y="{top - 4}" text-anchor="end">time limit {limit} s</text>')
    table = (["model", "runs", "min s", "lower hinge s", "median s", "upper hinge s", "max s", f"stopped at {limit} s"], rows_tbl)
    return svg(top + ph + 22, "".join(body), title), table


RES_FACETS = [  # key, strip, axis max (None: from the data), tick format
    ("gpu_pct", "GPU busy, mean %", 100, "{:.0f}%"),
    ("model_gb", "model in GPU memory, GB", None, "{:.0f}"),
    ("mem_gb", "Mac memory in use, peak GB (of 16)", 16, "{:.0f}"),
]


def fig_resources(res, order, roles, title):
    """Per-answer resource use by model: one facet per measure (own linear scale), Tukey box plus runs."""
    models = [m for m in order if any(r["model"] == m for r in res)]
    left, right, gap, row_h = 158, 8, 12, 46
    pw = (W - left - right - gap * (len(RES_FACETS) - 1)) / len(RES_FACETS)
    top = 4 + STRIP
    ph = row_h * len(models)
    rnd = random.Random(11)
    body, rows_tbl = [row_labels(models, roles, left, top, row_h)], []
    stats = defaultdict(dict)
    for c, (key, label, vmax, fmt) in enumerate(RES_FACETS):
        x0 = left + c * (pw + gap)
        vals_all = [r[key] for r in res if r.get(key) is not None]
        if not vals_all:
            continue
        hi = vmax or max(2, 2 * math.ceil(max(vals_all) * 1.15 / 2))  # even: the middle tick is whole
        x_of = lambda v, x0=x0, hi=hi: x0 + 8 + v / hi * (pw - 16)
        body.append(strip(x0, 4, pw, label))
        body.append(f'<rect class="panel" x="{x0:.1f}" y="{top}" width="{pw:.1f}" height="{ph}"/>')
        for v in (0, hi / 2, hi):
            body.append(f'<line class="grid" x1="{x_of(v):.1f}" x2="{x_of(v):.1f}" y1="{top}" y2="{top + ph}"/>'
                        f'<text class="tick" x="{x_of(v):.1f}" y="{top + ph + 15}" text-anchor="middle">{fmt.format(v)}</text>')
        for i, m in enumerate(models):
            cy = top + row_h * (i + .5)
            body.append(f'<line class="grid" x1="{x0:.1f}" x2="{x0 + pw:.1f}" y1="{cy:.1f}" y2="{cy:.1f}"/>')
            vals = [r[key] for r in res if r["model"] == m and r.get(key) is not None]
            if not vals:
                continue
            q = boxstats(vals)
            stats[m][key] = q[2]
            marks = [f'<circle class="jit" cx="{x_of(v):.1f}" cy="{cy + rnd.uniform(-14, 14):.1f}" r="4"/>' for v in vals]
            marks.append(f'<line class="ci" x1="{x_of(q[0]):.1f}" x2="{x_of(q[1]):.1f}" y1="{cy:.1f}" y2="{cy:.1f}"/>'
                         f'<line class="ci" x1="{x_of(q[3]):.1f}" x2="{x_of(q[4]):.1f}" y1="{cy:.1f}" y2="{cy:.1f}"/>'
                         f'<rect class="box" x="{x_of(q[1]):.1f}" y="{cy - 11:.1f}" width="{max(1.5, x_of(q[3]) - x_of(q[1])):.1f}" height="22" rx="2"/>'
                         f'<line class="med" x1="{x_of(q[2]):.1f}" x2="{x_of(q[2]):.1f}" y1="{cy - 11:.1f}" y2="{cy + 11:.1f}"/>')
            f2 = lambda v: f"{v:.1f}" if key != "gpu_pct" else f"{v:.0f}%"
            tips = [[f2(q[2]), f"median · {nm(m)}"], [f"{f2(q[1])}–{f2(q[3])}", "hinges (box)"],
                    [str(len(vals)), "sampled runs"], [label, "measure"]]
            body.append(hit(x0, cy - row_h / 2, pw, row_h, tips, f"{nm(m)}, {label}: median {f2(q[2])}", "".join(marks), roles[m]))
    for m in models:
        mine = [r for r in res if r["model"] == m]
        med = lambda key: (fivenum([r[key] for r in mine if r.get(key) is not None]) or [None] * 5)[2] if any(
            r.get(key) is not None for r in mine) else None
        cell = lambda v, f="{:.1f}": "–" if v is None else f.format(v)
        rows_tbl.append([nm(m), len(mine), cell(med("gpu_pct"), "{:.0f}"), cell(med("model_gb")), cell(med("mem_gb")), cell(med("swap_gb")),
                         cell(med("in_tok"), "{:.0f}"), cell(med("out_tok"), "{:.0f}"), cell(med("seconds"), "{:.0f}")])
    header = ["model", "sampled runs", "GPU %", "model GB", "Mac memory GB", "swap GB",
              "input tokens", "output tokens", "seconds"]
    return svg(top + ph + 22, "".join(body), title), (header, rows_tbl)


# ---------------------------------------------------------------- dashboard page

CSS = """
:root{color-scheme:light;--page:#fff;--panel:#fff;--border:#c2c2c2;--grid:#ebebeb;--strip:#ebebeb;
--strip-ink:#1a1a1a;--ink:#191919;--ink-2:#4d4d4d;--hair:#e7e7e7;--rule:#c2c2c2;--series:#257de0;
--better:#008a17;--worse:#ec4647;--other:#a6a6a6;--hover:rgba(0,0,0,.04);
--m0:#257de0;--m1:#f47230;--m2:#00b894;--m3:#6a4ce2;
--q0:#9dc8f7;--q1:#84b9f3;--q2:#6aabf1;--q3:#519ced;--q4:#338ced;--q5:#257de0;--q6:#2370cd;--q7:#1b64be;
--q8:#1757ac;--q9:#0f4a96;--q10:#0e3d7e}
@media (prefers-color-scheme:dark){:root:where(:not([data-theme="light"])){DARK}}
:root[data-theme="dark"]{DARK}
[hidden]{display:none!important}
body{margin:0;background:var(--page);color:var(--ink);font:14px/1.4 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:1080px;margin:0 auto;padding:18px 20px 28px}
.top{display:flex;align-items:baseline;gap:16px}.top a{margin-left:auto;color:var(--ink-2);font-size:13px}
h1{font-size:19px;font-weight:600;margin:0}
figure{margin:26px 0 0}
.fighead{display:flex;flex-wrap:wrap;align-items:baseline;gap:6px 16px}.fighead>:nth-child(2){margin-left:auto}
h2{font-size:15px;font-weight:600;margin:0}
.legend{display:flex;gap:14px;font-size:12px;color:var(--ink-2)}
.legend svg.ico{display:inline-block;width:12px;height:12px;margin:0 5px 0 0;vertical-align:-1px;overflow:visible}
.deflt{fill:var(--ink-2);font-weight:400}
button,select{font:inherit;font-size:12px;color:var(--ink-2);background:var(--page);border:1px solid var(--rule);border-radius:4px;padding:2px 8px}
button{cursor:pointer}
svg{display:block;width:100%;height:auto;margin-top:6px;overflow:visible}
svg text{font-family:system-ui,-apple-system,"Segoe UI",sans-serif}
.panel{fill:var(--panel);stroke:var(--border);stroke-width:1}.na{fill:var(--panel);stroke:var(--border);stroke-width:1}
.grid{stroke:var(--grid);stroke-width:1}
.strip{fill:var(--strip);stroke:var(--border);stroke-width:1}.stript{fill:var(--strip-ink);font-size:11px}
.tick{fill:var(--ink-2);font-size:11px;font-variant-numeric:tabular-nums}.tick2{fill:var(--ink-2);font-size:10px}
.lab{fill:var(--ink);font-size:11.5px}.lab.strong{font-weight:600}
.dlab{fill:var(--ink);font-size:10.5px;font-weight:600;font-variant-numeric:tabular-nums}
.r-better{--c:var(--better)}.r-base{--c:var(--series)}.r-worse{--c:var(--worse)}.r-other{--c:var(--other)}
.sw{fill:var(--c)}
.ci{stroke:var(--c,var(--series));stroke-width:2;stroke-linecap:round}
.pt{fill:var(--c,var(--series));stroke:var(--panel);stroke-width:2}
.box{fill:color-mix(in srgb,var(--c,var(--series)) 14%,transparent);stroke:var(--c,var(--series));stroke-width:2}
.med{stroke:var(--c,var(--series));stroke-width:3}
.jit{fill:var(--c,var(--series));fill-opacity:.5;stroke:var(--panel);stroke-width:1.5}
.tout{stroke:var(--c,var(--series));stroke-width:2;stroke-linecap:round;fill:none}
.ref{stroke:var(--ink-2);stroke-width:1.5;stroke-dasharray:6 4}.reft{fill:var(--ink-2);font-size:11px}
.band{fill:transparent}.hit{outline:none}
.hit:hover .band,.hit:focus-visible .band{fill:var(--hover)}.hit:focus-visible .band{stroke:var(--ink-2);stroke-width:1}
Q
.tablewrap{overflow-x:auto;margin-top:8px}
table{border-collapse:collapse;font-size:12px;font-variant-numeric:tabular-nums}
th,td{padding:3px 12px 3px 0;text-align:right;border-bottom:1px solid var(--hair);white-space:nowrap}
th{font-weight:600;color:var(--ink-2)}th:first-child,td:first-child{text-align:left}
footer{margin-top:26px;font-size:12px;color:var(--ink-2)}
#tip{position:fixed;z-index:9;pointer-events:none;background:var(--page);border:1px solid var(--rule);border-radius:6px;
padding:6px 9px;font-size:12px;box-shadow:0 2px 10px rgba(0,0,0,.14);max-width:340px}
#tip div{display:flex;gap:8px;align-items:baseline}#tip strong{font-weight:600;color:var(--ink)}#tip span{color:var(--ink-2)}
"""
DARK = ("color-scheme:dark;--page:#191919;--panel:#191919;--border:#474747;--grid:#303030;--strip:#2a2a2a;"
        "--strip-ink:#efefef;--ink:#efefef;--ink-2:#9c9c9c;--hair:#303030;--rule:#474747;--series:#338ced;"
        "--better:#008a17;--worse:#eb6263;--other:#5f5f5f;--hover:rgba(255,255,255,.06);"
        "--m0:#338ced;--m1:#e76624;--m2:#00a888;--m3:#9887ef;" + "".join(
            f"--q{i}:{c};" for i, c in enumerate(["#0e3d7e", "#0f4a96", "#1757ac", "#1b64be", "#2370cd", "#257de0",
                                                  "#338ced", "#519ced", "#6aabf1", "#84b9f3", "#9dc8f7"])))
QCSS = "".join(f".q{i}{{fill:var(--q{i})}}" for i in range(11)) + "".join(f".m-{i}{{--c:var(--m{i})}}" for i in range(4))

JS = """
const tip=document.getElementById("tip");
function show(g,x,y){tip.replaceChildren();
 for(const [v,l] of JSON.parse(g.dataset.tip)){const row=document.createElement("div"),b=document.createElement("strong"),s=document.createElement("span");
  b.textContent=v;s.textContent=l;row.append(b,s);tip.append(row)}
 tip.hidden=false;const r=tip.getBoundingClientRect();let L=x+14,T=y+14;
 if(L+r.width>innerWidth-8)L=x-r.width-14;if(T+r.height>innerHeight-8)T=y-r.height-14;
 tip.style.left=Math.max(4,L)+"px";tip.style.top=Math.max(4,T)+"px"}
document.addEventListener("pointermove",e=>{const g=e.target.closest&&e.target.closest(".hit");if(g)show(g,e.clientX,e.clientY);else tip.hidden=true});
document.addEventListener("focusin",e=>{const g=e.target.closest&&e.target.closest(".hit");if(g){const b=g.getBoundingClientRect();show(g,b.right,b.top)}});
document.addEventListener("focusout",()=>{tip.hidden=true});
for(const b of document.querySelectorAll("button[data-for]"))b.addEventListener("click",()=>{
 const f=document.getElementById(b.dataset.for),t=f.querySelector(".tablewrap"),s=f.querySelector("svg");
 t.hidden=!t.hidden;s.style.display=t.hidden?"":"none";b.textContent=t.hidden?"Table":"Chart";b.setAttribute("aria-expanded",String(!t.hidden))});
const sel=document.getElementById("theme"),root=document.documentElement;
function setTheme(v){if(v)root.dataset.theme=v;else delete root.dataset.theme;sel.value=v;document.getElementById("methods").href="methods.html"+(v?"#"+v:"")}
sel.addEventListener("change",()=>setTheme(sel.value));
if(location.hash==="#dark"||location.hash==="#light")setTheme(location.hash.slice(1));
"""


def table_html(header, rows):
    th = "".join(f"<th>{esc(h)}</th>" for h in header)
    tr = "".join("<tr>" + "".join(f"<td>{esc(c)}</td>" for c in row) + "</tr>" for row in rows)
    return f'<div class="tablewrap" hidden><table><thead><tr>{th}</tr></thead><tbody>{tr}</tbody></table></div>'


LEGEND = {"better": f"better than {BASELINE} (p < {ALPHA})", "base": f"{BASELINE} (baseline)",
          "worse": f"worse than {BASELINE} (p < {ALPHA})", "other": "no clear difference"}
GROUP_WORDS = {"better": "green ▲", "base": "blue ●", "worse": "red ▼", "other": "gray ●"}


def model_legend(models):
    icon = lambda m: (f'<svg class="ico" viewBox="-7 -7 14 14" aria-hidden="true">{marker(0, 0, "base", 4.5, "sw")}</svg>')
    return '<span class="legend">' + "".join(f'<span class="m-{SLOT[m]}">{icon(m)}{esc(nm(m))}</span>'
                                             for m in sorted(models, key=SLOT.get)) + "</span>"


def legend_html(roles):
    present = [r for r in ("better", "base", "worse", "other") if r in roles.values()]
    icon = lambda r: (f'<svg class="ico" viewBox="-7 -7 14 14" aria-hidden="true">{marker(0, 0, r, 4.5, "sw")}</svg>')
    return '<span class="legend">' + "".join(f'<span class="r-{r}">{icon(r)}{esc(LEGEND[r])}</span>' for r in present) + "</span>"


def rate(rs):
    k = sum(r["ok"] for r in rs)
    return k, len(rs), (k / len(rs) if rs else 0)


def finding_figs(same, timed, data, tutor, noplug, order, roles, pooled, legend):
    """The dashboard's chapters, in story order; each title is the finding, computed from the runs."""
    best = order[0]
    kb, nb = pooled[best]
    kl, nl = pooled[BASELINE]
    figs = [(f"{nm(best)} passes {pct(kb / nb)} of data drills; {nm(BASELINE)} {pct(kl / nl)}",
             fig_models(same, order, roles, "models"), legend)]
    r0 = rate([r for r in data if r["model"] == BASELINE and r["phase"] == "R0" and r["set"] == "r"])
    r7 = rate([r for r in data if r["model"] == BASELINE and xkey(r) == "v0.7.2" and r["set"] == "r"])
    figs.append((f"Plugin lifted {nm(BASELINE)} on RAM drills: {pct(r0[2])} → {pct(r7[2])}",
                 fig_phases(data, [s for s in SETS if s[0] in DATA_SETS], DATA_PHASES, 5, 170, "data", order, roles),
                 model_legend({r["model"] for r in data})))
    dm = DEFAULT_NOW
    if noplug:
        a = rate([r for r in noplug if r["set"] in DATA_SETS])
        b = rate([r for r in same if r["model"] == dm and r["set"] in DATA_SETS])
        pseudo = [dict(r, model=f"{nm(dm)} · no plugin") for r in noplug] + \
                 [dict(r, model=f"{nm(dm)} · v0.7.2") for r in same if r["model"] == dm]
        names = [f"{nm(dm)} · v0.7.2", f"{nm(dm)} · no plugin"]
        figs.append((f"{nm(dm)} without the plugin: {pct(a[2])} of data drills; with v0.7.2 {pct(b[2])}"
                     f" (Fisher {fmt_p(fisher(a[0], a[1], b[0], b[1]))})",
                     fig_models(pseudo, names, {names[0]: "base", names[1]: "other"}, "noplugin"), ""))
    hd = rate([r for r in tutor if r["model"] == dm and xkey(r) == "v0.7.2" and r["set"] == "h"])
    hl = max(rate(g)[2] for g in ([r for r in tutor if r["model"] == BASELINE and xkey(r) == x and r["set"] == "h"]
                                  for x in TUTOR_PHASES) if g)
    figs.append((f"Held-out tutor drills: {nm(dm)} {pct(hd[2])}; {nm(BASELINE)} never above {pct(hl)}",
                 fig_phases(tutor, [("d", "main d1–d5"), ("h", "held out h1–h3")], TUTOR_PHASES, 1, 150, "tutor",
                            order, roles), model_legend({r["model"] for r in tutor})))
    z = {m: rate([r for r in same if r["model"] == m and r["set"] == "z"]) for m in order}
    zb = max(z, key=lambda m: z[m][2])
    figs.append((f"Untuned z drills: best {nm(zb)} {pct(z[zb][2])}", fig_heatmap(same, order, roles, "heatmap"), ""))
    med = {m: st.median(r["seconds"] for r in timed if r["model"] == m and r["seconds"]) for m in order}
    fast = min(med, key=med.get)
    figs.append((f"Median answer: {nm(fast)} {med[fast]:.0f} s, {nm(dm)} {med[dm]:.0f} s, {nm(BASELINE)} {med[BASELINE]:.0f} s",
                 fig_latency(timed, order, roles, "latency"), legend))
    return figs


def dashboard_page(figs, n_runs, stamp):
    parts = []
    for i, (title, (chart, table), legend) in enumerate(figs):
        parts.append(f'<figure id="f{i}"><div class="fighead"><h2>{esc(title)}</h2>{legend}'
                     f'<button type="button" data-for="f{i}" aria-expanded="false">Table</button></div>'
                     f'{chart}{table_html(*table)}</figure>')
    css = CSS.replace("DARK", DARK).replace("Q\n", QCSS + "\n")
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1"><title>Hermes drills</title>'
            f'<style>{css}</style></head><body><main><div class="top"><h1>Hermes drills</h1>'
            f'<a id="methods" href="methods.html">Methods</a><select id="theme" aria-label="Theme"><option value="">Auto</option>'
            f'<option value="light">Light</option><option value="dark">Dark</option></select></div>{"".join(parts)}'
            f'<footer>{n_runs} graded runs · {stamp}</footer></main><div id="tip" hidden></div>'
            f'<script>{JS}</script></body></html>')


# ---------------------------------------------------------------- methods page

PHAT = "<mover><mi>p</mi><mo>^</mo></mover>"
Z2 = "<msup><mi>z</mi><mn>2</mn></msup>"


def binom(top, bottom):
    return f'<mrow><mo>(</mo><mfrac linethickness="0">{top}{bottom}</mfrac><mo>)</mo></mrow>'


def fx(f, arg):
    """f(arg) with parentheses that do not stretch to the height of the row around them."""
    return f'<mi>{f}</mi><mo stretchy="false">(</mo>{arg}<mo stretchy="false">)</mo>'


def math_block(inner):
    return f'<math display="block"><mrow>{inner}</mrow></math>'


MDARK = "color-scheme:dark;--bg:#191919;--ink:#efefef;--ink-2:#9c9c9c;--rule:#303030;--link:#84b9f3"
METHODS_CSS = """
:root{color-scheme:light;--bg:#fff;--ink:#191919;--ink-2:#4d4d4d;--rule:#e7e7e7;--link:#1b64be}
@media (prefers-color-scheme:dark){:root:where(:not([data-theme="light"])){MDARK}}
:root[data-theme="dark"]{MDARK}
body{margin:0;font:15px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif;color:var(--ink);background:var(--bg)}
a{color:var(--link)}
main{max-width:800px;margin:0 auto;padding:22px 22px 40px}
h1{font-size:21px;font-weight:600;margin:0 0 4px}h2{font-size:17px;font-weight:600;margin:30px 0 6px}
p,li,dd{max-width:72ch}dt{font-weight:600;margin-top:10px}dd{margin:2px 0 0 18px}
code{font:13px ui-monospace,SFMono-Regular,Menlo,monospace}
math[display="block"]{margin:10px 0 10px 18px;font-size:17px}
table{border-collapse:collapse;font-size:13px;margin:8px 0}
th,td{border-bottom:1px solid var(--rule);padding:4px 12px 4px 0;text-align:left;vertical-align:top}
th{font-weight:600}td.n{text-align:right;font-variant-numeric:tabular-nums}
.small{font-size:13px;color:var(--ink-2)}
"""


def methods_page(ctx):
    e = ctx["example"]
    phase_rows = "".join(f"<tr><td>{esc(p)}</td><td>{esc(HARNESS.get(p, ''))}</td><td>{esc(PHASE_NOTES.get(p, ''))}</td></tr>"
                         for p in ctx["phases"])
    set_rows = "".join(f"<tr><td>{esc(SET_NAME[k])}</td><td>{esc(a)}</td><td>{esc(b)}</td><td>{esc(c)}</td></tr>"
                       for k, (a, b, c) in SET_NOTES.items())
    model_rows = "".join(
        f"<tr><td>{esc(nm(m))}</td><td><code>{esc(m)}</code></td><td>{esc(f.get('parameters', '?'))}</td>"
        f"<td>{esc(f.get('quantization', '?'))}</td><td>{esc(f.get('architecture', '?'))}</td>"
        f"<td class='n'>{esc(f.get('context', '?'))}</td></tr>" for m, f in ctx["facts"].items())
    rank_rows = "".join(
        f"<tr><td>{esc(nm(m))}</td><td class='n'>{k}</td><td class='n'>{n}</td><td class='n'>{pct(k / n)}</td>"
        f"<td class='n'>{pct(wilson(k, n)[0])}–{pct(wilson(k, n)[1])}</td><td class='n'>{esc(ctx['p_base'].get(m, '–'))}</td>"
        f"<td>{esc(GROUP_WORDS[ctx['roles'][m]])}</td></tr>"
        for m, (k, n) in ctx["ranking"])
    dropped = "".join(f"<li>{esc(reason)}: {n}</li>" for reason, n in ctx["dropped"].items() if n)
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Hermes drills · methods</title>
<style>{METHODS_CSS.replace("MDARK", MDARK)}</style>
<script>if(location.hash==="#dark"||location.hash==="#light")document.documentElement.dataset.theme=location.hash.slice(1)</script>
</head><body><main>
<h1>Hermes drills · methods</h1>
<p class="small">What each term on <a href="dashboard.html">the dashboard</a> means and how each number is computed.
Examples use the same data ({ctx['n_runs']} graded runs, {esc(ctx['stamp'])}). Code: <code>scripts/dashboard.py</code>.</p>
<script>for(const a of document.querySelectorAll('a[href="dashboard.html"]'))a.href+=location.hash</script>

<h2>1. Runs, drills, rounds, phases</h2>
<dl>
<dt>Drill</dt><dd>A fixed prompt plus fixed checks, in <code>exercises/drills*/NAME.json</code>. The checks that decide
pass or fail (its <em>outcome list</em>) were written before the drill's first run.</dd>
<dt>Run</dt><dd>One <code>hermes -z</code> call on one drill: the answer, the tools called and the check results are
saved in <code>exercises/runs/</code>.</dd>
<dt>Round</dt><dd>One pass over a list of drills, logged in <code>exercises/rounds.log</code> with a start tag. Each run is
matched to its round by drill name and time.</dd>
<dt>Phase</dt><dd>The rounds run on one harness version (plugin, prompts, memory). Phases B0–F used the tutor drills;
R0–R3 the data drills; M1–M3 compare models on harness v0.7.2.</dd>
<dt>Harness</dt><dd>Everything around the model: Hermes, the pantano-harness plugin, AGENTS.md, skills, memory.</dd>
<dt>Model</dt><dd>The Ollama model that answered (<code>hermes -z -m MODEL</code>; without <code>-m</code>, Pedro's default
llama3.1:8b).</dd>
<dt>Graded runs</dt><dd>Runs counted on the dashboard. Left out:<ul>{dropped}</ul></dd>
</dl>
<table><thead><tr><th>phase</th><th>harness</th><th>what changed</th></tr></thead><tbody>{phase_rows}</tbody></table>

<h2>2. Drill sets</h2>
<table><thead><tr><th>set</th><th>question about</th><th>expected answer</th><th>status</th></tr></thead><tbody>{set_rows}</tbody></table>
<p><em>Tuned</em>: the harness was changed after reading failures on these drills, so their scores overstate what the
model does on new questions. <em>Held out</em>: not looked at while changing the harness. <em>Fresh</em>: written before
the current harness version was tried on any question of this kind.</p>

<h2>3. Pass or fail</h2>
<p>A run passes when every check in its drill's outcome list is true (logical AND):</p>
{math_block("<mi>pass</mi><mo>=</mo><msub><mo>⋀</mo><mi>i</mi></msub><msub><mi>c</mi><mi>i</mi></msub>")}
<ul>
<li><strong>Tool checks</strong>, from the session trace: required tools used, forbidden tools not used (for example web
search on a local-data question), a tool call contains a given text, a file exists with given content.</li>
<li><strong>Answer checks</strong>, on the reply text: every expected value present (regular expressions; for the RAM
sheet the values are computed from the sheet snapshot of the run's time); no forbidden value present; every R$ amount and
product link must belong to rows that fit the question; a reply that is the plugin's "Not done" notice or a JSON-wrapped
tool result is not an answer.</li>
<li>Grader rules found by hand audits are applied to every phase (all runs re-graded), so old and new phases are
judged by the same rules.</li>
<li>A run stopped at the {ctx['limit']} s time limit has no saved answer: it counts as a failed run of {ctx['limit']} s.</li>
</ul>

<h2>4. Pass rate</h2>
<p><var>k</var> runs passed out of <var>n</var> runs:</p>
{math_block(f"{PHAT}<mo>=</mo><mfrac><mi>k</mi><mi>n</mi></mfrac>")}

<h2>5. 95% CI: the Wilson score interval</h2>
<p>The whiskers on every pass rate. With <var>z</var> = 1.959964 (the 97.5% point of the standard normal):</p>
{math_block(f"<mi>c</mi><mo>=</mo><mfrac><mrow>{PHAT}<mo>+</mo><mfrac>{Z2}<mrow><mn>2</mn><mi>n</mi></mrow></mfrac></mrow><mrow><mn>1</mn><mo>+</mo><mfrac>{Z2}<mi>n</mi></mfrac></mrow></mfrac>")}
{math_block(f"<mi>h</mi><mo>=</mo><mfrac><mi>z</mi><mrow><mn>1</mn><mo>+</mo><mfrac>{Z2}<mi>n</mi></mfrac></mrow></mfrac><msqrt><mfrac><mrow>{PHAT}<mo stretchy='false'>(</mo><mn>1</mn><mo>−</mo>{PHAT}<mo stretchy='false'>)</mo></mrow><mi>n</mi></mfrac><mo>+</mo><mfrac>{Z2}<mrow><mn>4</mn><msup><mi>n</mi><mn>2</mn></msup></mrow></mfrac></msqrt>")}
{math_block("<mtext>CI</mtext><mo>=</mo><mo>[</mo><mi>max</mi><mo>(</mo><mn>0</mn><mo>,</mo><mi>c</mi><mo>−</mo><mi>h</mi><mo>)</mo><mo>,</mo><mspace width='0.3em'/><mi>min</mi><mo>(</mo><mn>1</mn><mo>,</mo><mi>c</mi><mo>+</mo><mi>h</mi><mo>)</mo><mo>]</mo>")}
<p>Wilson is used instead of the textbook <math><mrow>{PHAT}<mo>±</mo><mi>z</mi><msqrt><mrow>{PHAT}<mo stretchy="false">(</mo><mn>1</mn><mo>−</mo>{PHAT}<mo stretchy="false">)</mo><mo>/</mo><mi>n</mi></mrow></msqrt></mrow></math> because that
one collapses to a single point at 0 of <var>n</var> or <var>n</var> of <var>n</var>, which is common here (n = 2 to 15 per cell).
Example: {e['who']} on all data drills, {e['k']} of {e['n']} → <math>{PHAT}</math> = {e['p']:.3f}, CI = [{e['lo']:.3f}, {e['hi']:.3f}].
For 0 of 3 the interval is [0, 0.561]; for 3 of 3 it is [0.439, 1].</p>

<h2>6. Comparing two models: Fisher's exact test</h2>
<p>Shown on hover and in the table of the model chart as "vs {BASELINE}". The two models' runs form a 2×2 table
(model × pass/fail). With the margins fixed (<var>N</var> = <var>n<sub>A</sub></var> + <var>n<sub>B</sub></var> runs,
<var>K</var> = <var>k<sub>A</sub></var> + <var>k<sub>B</sub></var> passes), the number of passes <var>x</var> that falls to model A
follows the hypergeometric distribution:</p>
{math_block(f"{fx('P', '<mi>x</mi>')}<mo>=</mo><mfrac><mrow>{binom('<mi>K</mi>', '<mi>x</mi>')}{binom('<mrow><mi>N</mi><mo>−</mo><mi>K</mi></mrow>', '<mrow><msub><mi>n</mi><mi>A</mi></msub><mo>−</mo><mi>x</mi></mrow>')}</mrow>{binom('<mi>N</mi>', '<msub><mi>n</mi><mi>A</mi></msub>')}</mfrac>")}
<p>The two-sided p-value adds the probabilities of every table at least as unlikely as the one observed
(the convention of R's <code>fisher.test</code>), over max(0, <var>n<sub>A</sub></var> − (<var>N</var> − <var>K</var>)) ≤ <var>x</var> ≤ min(<var>n<sub>A</sub></var>, <var>K</var>):</p>
{math_block(f"<mi>p</mi><mo>=</mo><munder><mo>∑</mo><mrow><mi>x</mi><mo>:</mo>{fx('P', '<mi>x</mi>')}<mo>≤</mo>{fx('P', '<msub><mi>k</mi><mi>A</mi></msub>')}</mrow></munder>{fx('P', '<mi>x</mi>')}")}
<p>Example: {e['f_who']} vs {BASELINE} on all data drills, {e['f_k1']}/{e['f_n1']} vs {e['f_k2']}/{e['f_n2']} → p = {e['f_p']:.4f}.
Check value: 7/21 vs 1/21 gives p = 0.0448.</p>

<h2>7. Row order, colors and shapes</h2>
<p>Rows are sorted by each model's pooled pass rate on the data drills (RAM, practice, fuel, fresh, daily job), the drills
every model ran on harness v0.7.2; ties go to the higher Wilson lower bound. Colors and shapes mark four groups, computed from
the same pooled counts against the baseline, {BASELINE} (Hermes's default until 16 Dec 2026 and the reference of every
experiment), with Fisher's two-sided test:</p>
<ul>
<li><strong>green ▲</strong>: pass rate higher than {BASELINE}'s, p &lt; {ALPHA};</li>
<li><strong>blue ●</strong>: {BASELINE}, the baseline;</li>
<li><strong>red ▼</strong>: pass rate lower than {BASELINE}'s, p &lt; {ALPHA};</li>
<li><strong>gray ●</strong>: no clear difference (p ≥ {ALPHA}).</li>
</ul>
<p>The shape repeats what the color says, for readers who cannot tell red from green. "· default" marks Hermes's current
default model ({esc(ctx['default'] or 'unknown')}). Model names are on the axis. A model can change group when new runs are added.</p>
<table><thead><tr><th>model</th><th>passed</th><th>runs</th><th>rate</th><th>95% CI</th><th>p vs {BASELINE}</th><th>group</th></tr></thead><tbody>{rank_rows}</tbody></table>

<h2>8. Heatmap tiles</h2>
<p>One tile per model and drill: <var>k</var>/<var>n</var> for that pair. The fill is step
<var>q</var> = round(10·<var>k</var>/<var>n</var>) of an 11-step blue scale (light = 0%, dark = 100%; reversed in dark mode).
An empty tile means that model never ran that drill.</p>

<h2>9. Seconds per answer</h2>
<dl>
<dt>Seconds</dt><dd>Wall time of one <code>hermes -z</code> process, from start to exit: Hermes start-up, every model call,
every tool call, and loading the model when Ollama had to load it.</dd>
<dt>Log scale</dt><dd>The x position is linear in log<sub>10</sub>(seconds), so equal steps are equal ratios (3, 10, 30, 100, 300 s).</dd>
<dt>Box (Tukey)</dt><dd>Computed on <var>v</var> = log<sub>10</sub>(seconds), as R's <code>fivenum</code> and
<code>boxplot.stats</code>. With the values sorted, <var>v</var><sub>(1)</sub> ≤ … ≤ <var>v</var><sub>(<var>n</var>)</sub>:</dd>
</dl>
{math_block("<msub><mi>n</mi><mn>4</mn></msub><mo>=</mo><mfrac><mrow><mo>⌊</mo><mo>(</mo><mi>n</mi><mo>+</mo><mn>3</mn><mo>)</mo><mo>/</mo><mn>2</mn><mo>⌋</mo></mrow><mn>2</mn></mfrac><mo>,</mo><mspace width='0.6em'/><mi>d</mi><mo>∈</mo><mo>{</mo><mn>1</mn><mo>,</mo><msub><mi>n</mi><mn>4</mn></msub><mo>,</mo><mfrac><mrow><mi>n</mi><mo>+</mo><mn>1</mn></mrow><mn>2</mn></mfrac><mo>,</mo><mi>n</mi><mo>+</mo><mn>1</mn><mo>−</mo><msub><mi>n</mi><mn>4</mn></msub><mo>,</mo><mi>n</mi><mo>}</mo>")}
{math_block("<mtext>value at </mtext><mi>d</mi><mo>=</mo><mfrac><mn>1</mn><mn>2</mn></mfrac><mo>(</mo><msub><mi>v</mi><mrow><mo>(</mo><mo>⌊</mo><mi>d</mi><mo>⌋</mo><mo>)</mo></mrow></msub><mo>+</mo><msub><mi>v</mi><mrow><mo>(</mo><mo>⌈</mo><mi>d</mi><mo>⌉</mo><mo>)</mo></mrow></msub><mo>)</mo>")}
<dl>
<dd>The five values are the minimum, lower hinge <var>H<sub>L</sub></var>, median, upper hinge <var>H<sub>U</sub></var> and maximum.
The box runs from <var>H<sub>L</sub></var> to <var>H<sub>U</sub></var>; the thick line is the median.
IQR = <var>H<sub>U</sub></var> − <var>H<sub>L</sub></var>. Whiskers reach the most extreme values inside
[<var>H<sub>L</sub></var> − 1.5·IQR, <var>H<sub>U</sub></var> + 1.5·IQR]. Example: {e['b_who']}, {e['b_n']} runs:
median {e['b_med']:.0f} s, hinges {e['b_lo']:.0f}–{e['b_hi']:.0f} s, whiskers {e['b_w0']:.0f}–{e['b_w1']:.0f} s.</dd>
<dt>Dots</dt><dd>Every run, moved up or down by a random amount (±14 px, fixed seed) so they overlap less. The vertical
position means nothing.</dd>
<dt>×</dt><dd>A run stopped at the {ctx['limit']} s limit; its true time is at least {ctx['limit']} s.</dd>
</dl>

<h2>10. Resources per answer</h2>
<p><code>scripts/resmon.py</code> samples the Mac once a second, read-only, without sudo. A run uses the samples inside
its window (end − seconds, end]; runs with less than 90% of their seconds sampled are left out
({ctx['n_res']} sampled runs so far: {esc(', '.join(ctx['res_models']) or 'none')}).</p>
<dl>
<dt>GPU busy, mean %</dt><dd>The GPU's "Device Utilization %" (<code>ioreg</code>, IOAccelerator), averaged over the
answer. It is for the whole Mac, but during a run the model is the main GPU user.</dd>
<dt>Model in GPU memory</dt><dd>The loaded model's size in GPU memory as Ollama reports it (<code>/api/ps</code>,
size_vram): weights plus the 65,536-token context cache. On this Mac GPU memory is part of the 16 GB of RAM;
macOS lets the GPU use about 10.7 GB of it.</dd>
<dt>Mac memory in use, peak</dt><dd>The highest (active + wired + compressed pages) × page size during the answer
(<code>vm_stat</code>): everything running on the Mac, not only Hermes and the model.</dd>
<dt>swap GB, input/output tokens</dt><dd>Swap in use at the peak (<code>sysctl vm.swapusage</code>); tokens the model
read and wrote in the run's Hermes session (<code>~/.hermes/state.db</code>), table only.</dd>
</dl>
<p>Box and dots as in section 9, on a linear scale with its own range per measure.</p>

<h2>11. Models</h2>
<table><thead><tr><th>label</th><th>Ollama tag</th><th>parameters</th><th>quantization</th><th>architecture</th><th>max context</th></tr></thead>
<tbody>{model_rows}</tbody></table>
<p>Every model ran on the same Mac with the same Ollama settings: a 65,536-token context window, whatever its maximum.</p>

<h2>12. Limits</h2>
<ul>
<li>The intervals and p-values treat runs as independent. Runs of the same drill repeat the same question, so they are
not; the real uncertainty is larger than shown.</li>
<li>About {ctx['n_tests']} model-vs-baseline comparisons are shown; at p &lt; 0.05 roughly one in twenty would look
different by chance alone.</li>
<li>Tuned sets (RAM, practice, fuel, tutor d) favor the harness version tuned on them; the fresh set is the fairest
cross-model test, and it is small (7 drills).</li>
<li>Seconds depend on what else the Mac was doing and on model loading; they compare models only roughly.</li>
</ul>
</main></body></html>"""


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default=str(ROOT / "reports"))
    a = ap.parse_args()
    runs, dropped = load_runs()
    runs += load_timeouts()
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    runs = [r for r in runs if r["model"] not in DROPPED_MODELS]
    plain = [r for r in runs if r["variant"] in ("", f"-m {r['model']}")]  # no other flags (e.g. -t tool lists)
    tutor = [r for r in plain if r["set"] in "dh" and xkey(r) in TUTOR_PHASES]
    data = [r for r in plain if r["set"] in DATA_SETS and xkey(r) in DATA_PHASES]
    same = [r for r in runs if r["tag"] >= SAME_HARNESS_FROM and r["phase"] != "N0"]
    noplug = [r for r in plain if r["phase"] == "N0"]
    timed = [r for r in same if not lf_up(r)]
    order, pooled = rank_models(same)
    roles = roles_for(order, pooled)
    legend = legend_html(roles)
    figs = finding_figs(same, timed, data, tutor, noplug, order, roles, pooled, legend)
    res = attach_resources(timed)
    if res:
        mem = sorted(st.median(r["mem_gb"] for r in res if r["model"] == m) for m in {r["model"] for r in res})
        figs.append((f"Peak Mac memory: {mem[0]:.0f}–{mem[-1]:.0f} of 16 GB (median per model)",
                     fig_resources(res, order, roles, "resources"), legend))
    out_dir = Path(a.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "dashboard.html").write_text(dashboard_page(figs, len(runs), stamp), encoding="utf-8")

    best = order[0]
    rival = next(m for m in order if m != BASELINE) if BASELINE in pooled else best
    secs = [max(1, r["seconds"]) for r in same if r["model"] == best and r["seconds"]]
    b = [10 ** v for v in boxstats([math.log10(s) for s in secs])]
    k, n = pooled[best]
    f_args = (*pooled[rival], *pooled.get(BASELINE, (0, 0)))
    n_tests = len({(r["model"], r["set"]) for r in same if r["model"] != BASELINE}) + len(order) - 1
    ctx = {"stamp": stamp, "n_runs": len(runs), "n_res": len(res), "default": DEFAULT_NOW,
           "res_models": sorted({nm(r["model"]) for r in res}), "dropped": dropped, "limit": 600, "roles": roles,
           "phases": list(dict.fromkeys([ph for ph, _ in PHASES.values()] + [ph for _, ph in LATER_PHASES])), "facts": model_facts(order),
           "p_base": {m: fmt_p(fisher(*pooled[m], *pooled[BASELINE])) for m in order
                      if m != BASELINE and BASELINE in pooled},
           "ranking": [(m, pooled[m]) for m in order], "n_tests": n_tests,
           "example": {"who": nm(best), "k": k, "n": n, "p": k / n, "lo": wilson(k, n)[0], "hi": wilson(k, n)[1],
                       "f_who": nm(rival), "f_k1": f_args[0], "f_n1": f_args[1], "f_k2": f_args[2], "f_n2": f_args[3],
                       "f_p": fisher(*f_args) if f_args[3] else float("nan"),
                       "b_who": nm(best), "b_n": len(secs), "b_med": b[2], "b_lo": b[1], "b_hi": b[3],
                       "b_w0": b[0], "b_w1": b[4]}}
    (out_dir / "methods.html").write_text(methods_page(ctx), encoding="utf-8")

    # the numbers the pages plot, for checking against the ledger and regrade.py
    for name, rs, key in (("tutor", tutor, lambda r: f"{xkey(r)} {nm(r['model'])}"),
                          ("data", data, lambda r: f"{xkey(r)} {nm(r['model'])}"),
                          ("models", same, lambda r: nm(r["model"]))):
        t = tally(rs, lambda r: (key(r), r["set"]))
        print(f"[{name}]")
        known = TUTOR_PHASES + DATA_PHASES + [nm(m) for m in order]
        for k_ in sorted({k_ for k_, _ in t}, key=lambda k_: known.index(k_) if k_ in known else len(known)):
            cells = [f"{s} {t[(k_, s)][0]}/{t[(k_, s)][1]}" for s, _ in SETS if (k_, s) in t]
            tot = [sum(t[(k_, s)][i] for s, _ in SETS if (k_, s) in t) for i in (0, 1)]
            print(f"  {k_:16s} {'  '.join(cells)}   all {tot[0]}/{tot[1]}")
    print("ranking (data drills pooled):", ", ".join(f"{nm(m)} {pooled[m][0]}/{pooled[m][1]} ({roles[m]})" for m in order))
    print(f"timeouts: {[(nm(r['model']), r['drill']) for r in runs if r['timeout']]}")
    print(f"left out: {dropped}")
    print(f"resources: {len(res)} sampled runs " + ", ".join(
        f"{nm(m)} {sum(r['model'] == m for r in res)}" for m in order if any(r['model'] == m for r in res)))
    print(f"wrote {out_dir}/dashboard.html and methods.html ({len(runs)} runs)")


if __name__ == "__main__":
    main()
