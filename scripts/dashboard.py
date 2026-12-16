#!/usr/bin/env python3
"""Build reports/dashboard.html: drill pass rates by harness phase and by model, R/ggplot style.

usage: python3 -I scripts/dashboard.py [--out reports/dashboard.html]

Reads only: exercises/runs/*.json, exercises/rounds.log, the drill specs, exercises/snapshots and
exercises/.phase-*.out (runs killed at the time limit leave no saved run, only a traceback there).
A run's grade is the same as everywhere else: its stored checks, the answer checks re-applied by
regrade.answer_checks on the sheet snapshot of its time, and scoreboard.passed on the drill's pinned
outcome list. Runs the Mac slept through are skipped. Prints the k/n it plots, to check against the
ledger. Self-contained page: inline CSS, SVG and JS, no network.
"""
import argparse
import ast
import html
import json
import math
import os
import random
import re
import sys
from collections import defaultdict
from datetime import datetime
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

MODELS = [("llama3.1:8b", "llama3.1:8b"), ("qwen3:4b-instruct-2507-q4_K_M", "qwen3:4b-2507"),
          ("qwen3.5:4b", "qwen3.5:4b"), ("qwen3.5:9b", "qwen3.5:9b"), ("granite4:tiny-h", "granite4:tiny-h")]
NAME = dict(MODELS)
BASELINE = "llama3.1:8b"
SETS = [("r", "RAM r1–r5"), ("x", "practice x1–x4"), ("y", "fuel y1–y4"), ("z", "fresh z1–z7"),
        ("c", "daily job c1"), ("d", "tutor d1–d5"), ("h", "tutor h1–h3")]
SET_NAME = dict(SETS)
SHORT = {"r": "RAM", "x": "practice", "y": "fuel", "z": "fresh", "c": "job", "d": "tutor d", "h": "tutor h"}
TUTOR_PHASES = ["B0", "H0–H3", "v0.2", "C2", "HB", "E", "D", "F", "M2"]
DATA_PHASES = ["R0", "R1", "R2", "R3"]
HARNESS = {p: h for p, h in PHASES.values()}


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


def model_of(run):
    m = re.search(r"-m\s+(\S+)", run.get("variant") or "")
    return m.group(1) if m else BASELINE


def load_runs():
    """Every saved run that belongs to a logged round, graded, with its phase and model."""
    runs = sorted((json.loads(f.read_text()) for f in (ROOT / "exercises/runs").glob("*.json")),
                  key=lambda r: r["time"])
    tags, sheets, slept = round_tags(), snapshots(), slept_sessions()
    out, taken = [], set()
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
            if tag in SKIP or r["time"] >= CUTOFF.get(tag, "9999"):
                continue
            if r.get("valid") is False or r.get("session") in slept:
                continue
            spec = spec_for(r["drill"])
            if spec is None:
                continue
            sheet = [p for t, p in sheets if t <= start]
            if sheet:
                os.environ["RAM_SHEET"] = str(sheet[-1])
            checks = {label: ok for label, ok in r["checks"]}
            checks.update(answer_checks(spec, r.get("answer", "")))
            phase, harness = PHASES.get(tag, LATER)
            out.append({"tag": tag, "phase": phase, "harness": harness, "model": model_of(r),
                        "variant": r.get("variant") or "", "drill": r["drill"], "set": r["drill"][0],
                        "ok": passed(checks, spec.get("outcome") or list(checks)),
                        "seconds": r.get("seconds"), "timeout": False})
    return out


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
            model = args[args.index("-m") + 1] if "-m" in args else BASELINE
            drill = prompts.get(args[args.index("-z") + 1] if "-z" in args else "")
            if drill is None or tag in SKIP:
                continue
            phase, harness = PHASES.get(tag, LATER)
            out.append({"tag": tag, "phase": phase, "harness": harness, "model": model,
                        "variant": f"-m {model}", "drill": drill, "set": drill[0], "ok": False,
                        "seconds": int(m.group(2)), "timeout": True})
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


# ---------------------------------------------------------------- SVG helpers

W = 1040
STRIP = 20


def esc(s):
    return html.escape(str(s), quote=True)


def pct(v):
    return f"{100 * v:.0f}%"


def fmt_p(p):
    return "p < 0.001" if p < 0.001 else f"p = {p:.3f}" if p < 0.1 else f"p = {p:.2f}"


def hit(x, y, w, h, tips, label, inner=""):
    """A hover/focus target bigger than its marks: a transparent band with the marks inside."""
    return (f'<g class="hit" tabindex="0" role="img" aria-label="{esc(label)}" data-tip="{esc(json.dumps(tips, ensure_ascii=False))}">'
            f'<rect class="band" x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}"/>{inner}</g>')


def strip(x, y, w, text):
    return (f'<rect class="strip" x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{STRIP}"/>'
            f'<text class="stript" x="{x + w / 2:.1f}" y="{y + 14:.1f}" text-anchor="middle">{esc(text)}</text>')


def svg(height, body, title):
    return (f'<svg viewBox="0 0 {W} {height:.0f}" role="group" aria-label="{esc(title)}" '
            f'xmlns="http://www.w3.org/2000/svg">{body}</svg>')


def pointrange(x, y_of, k, n):
    lo, hi = wilson(k, n)
    return (f'<line class="ci" x1="{x:.1f}" x2="{x:.1f}" y1="{y_of(lo):.1f}" y2="{y_of(hi):.1f}"/>'
            f'<circle class="pt" cx="{x:.1f}" cy="{y_of(k / n):.1f}" r="5"/>')


def rate_tips(k, n, who, extra=()):
    lo, hi = wilson(k, n)
    return [[f"{k} of {n} · {pct(k / n)}", who], [f"{pct(lo)}–{pct(hi)}", "95% CI (Wilson)"], *extra]


# ---------------------------------------------------------------- figures

def fig_phases(runs, sets, phases, ncol, panel_h, title):
    """Pass rate (Wilson 95% CI) by harness phase, one facet per drill set (facet_wrap)."""
    t = tally(runs, lambda r: (r["phase"], r["set"]))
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
            last_row = r == nrow - 1 or i + ncol >= len(sets)
            if last_row:
                body.append(f'<text class="tick" x="{cx:.1f}" y="{top + panel_h + 15:.1f}" text-anchor="middle">{esc(ph)}</text>'
                            f'<text class="tick2" x="{cx:.1f}" y="{top + panel_h + 28:.1f}" text-anchor="middle">{esc(HARNESS[ph])}</text>')
            if (ph, key) not in t:
                continue
            k, n = t[(ph, key)]
            lo, hi = wilson(k, n)
            rows_tbl.append([label, ph, HARNESS[ph], k, n, pct(k / n), pct(lo), pct(hi)])
            body.append(hit(cx - step / 2, top, step, panel_h,
                            rate_tips(k, n, f"{label} · {ph} ({HARNESS[ph]})"),
                            f"{label}, {ph}: {k} of {n} passed", pointrange(cx, y_of, k, n)))
    height = 4 + nrow * (STRIP + panel_h) + (nrow - 1) * gap + xlab + (xlab * (nrow - 1) if ncol > 1 else 0)
    table = (["set", "phase", "harness", "passed", "runs", "rate", "CI low", "CI high"], rows_tbl)
    return svg(height, "".join(body), title), table


def fig_models(runs, models, title):
    """Cleveland dot plot: rows = models, one facet per drill set, pass rate with Wilson 95% CI."""
    t = tally(runs, lambda r: (r["model"], r["set"]))
    sets = [(k, v) for k, v in SETS if any((m, k) in t for m in models)]
    left, right, gap, row_h = 118, 8, 12, 30
    pw = (W - left - right - (len(sets) - 1) * gap) / len(sets)
    ph = row_h * len(models)
    top = 4 + STRIP
    x_of = lambda x0, v: x0 + (v + .12) / 1.24 * pw  # wide expansion keeps 100% and the next 0% apart
    body, rows_tbl = [], []
    for i, m in enumerate(models):
        body.append(f'<text class="lab" x="{left - 8}" y="{top + row_h * (i + .5) + 4:.1f}" text-anchor="end">{esc(NAME[m])}</text>')
    for c, (key, label) in enumerate(sets):
        x0 = left + c * (pw + gap)
        body.append(strip(x0, 4, pw, label))
        body.append(f'<rect class="panel" x="{x0:.1f}" y="{top}" width="{pw:.1f}" height="{ph}"/>')
        for v in (0, .5, 1):
            body.append(f'<line class="grid" x1="{x_of(x0, v):.1f}" x2="{x_of(x0, v):.1f}" y1="{top}" y2="{top + ph}"/>'
                        f'<text class="tick" x="{x_of(x0, v):.1f}" y="{top + ph + 15}" text-anchor="middle">{pct(v)}</text>')
        for i, m in enumerate(models):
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
            rows_tbl.append([NAME[m], label, k, n, pct(k / n), pct(lo), pct(hi), p_txt])
            marks = (f'<line class="ci" x1="{x_of(x0, lo):.1f}" x2="{x_of(x0, hi):.1f}" y1="{cy:.1f}" y2="{cy:.1f}"/>'
                     f'<circle class="pt" cx="{x_of(x0, k / n):.1f}" cy="{cy:.1f}" r="5"/>')
            body.append(hit(x0, cy - row_h / 2, pw, row_h, rate_tips(k, n, f"{NAME[m]} · {label}", extra),
                            f"{NAME[m]}, {label}: {k} of {n} passed", marks))
    table = (["model", "set", "passed", "runs", "rate", "CI low", "CI high", f"vs {BASELINE}"], rows_tbl)
    return svg(top + ph + 22, "".join(body), title), table


def fig_heatmap(runs, models, title):
    """Tiles: rows = models, columns = drills grouped by set; sequential blue = pass rate; empty = not run."""
    t = tally(runs, lambda r: (r["model"], r["drill"]))
    drills = sorted({r["drill"] for r in runs}, key=lambda d: ([k for k, _ in SETS].index(d[0]), int(re.match(r"\w(\d+)", d).group(1))))
    groups = [(k, [d for d in drills if d[0] == k]) for k, _ in SETS if any(d[0] == k for d in drills)]
    left, right, gap, row_h = 118, 8, 8, 28
    cw = (W - left - right - gap * (len(groups) - 1)) / len(drills)
    top = 4 + STRIP
    ph = row_h * len(models)
    body = []
    for i, m in enumerate(models):
        body.append(f'<text class="lab" x="{left - 8}" y="{top + row_h * (i + .5) + 4:.1f}" text-anchor="end">{esc(NAME[m])}</text>')
    x = left
    for key, ds in groups:
        gw = cw * len(ds)
        body.append(strip(x, 4, gw, SHORT[key]))
        body.append(f'<rect class="panel" x="{x:.1f}" y="{top}" width="{gw:.1f}" height="{ph}"/>')
        for j, d in enumerate(ds):
            cx = x + cw * j
            body.append(f'<text class="tick" x="{cx + cw / 2:.1f}" y="{top + ph + 15}" text-anchor="middle">{esc(d.split("-")[0])}</text>')
            for i, m in enumerate(models):
                cy = top + row_h * i
                if (m, d) in t:
                    k, n = t[(m, d)]
                    q = round(10 * k / n)
                    cell = f'<rect class="q{q}" x="{cx + 1:.1f}" y="{cy + 1:.1f}" width="{cw - 2:.1f}" height="{row_h - 2}" rx="2"/>'
                    tips = [[f"{k} of {n} · {pct(k / n)}", f"{NAME[m]} · {d}"]]
                    label = f"{NAME[m]}, {d}: {k} of {n} passed"
                else:
                    cell, tips, label = "", [["not run", f"{NAME[m]} · {d}"]], f"{NAME[m]}, {d}: not run"
                body.append(hit(cx, cy, cw, row_h, tips, label, cell))
        x += gw + gap
    # scale legend: the ramp, then the empty tile
    ly = top + ph + 30
    body.append(f'<text class="tick" x="{left - 8}" y="{ly + 11}" text-anchor="end">pass rate</text>')
    for q in range(11):
        body.append(f'<rect class="q{q}" x="{left + q * 20:.1f}" y="{ly}" width="18" height="14" rx="2"/>')
    for q, txt in ((0, "0%"), (5, "50%"), (10, "100%")):
        body.append(f'<text class="tick2" x="{left + q * 20 + 9:.1f}" y="{ly + 27}" text-anchor="middle">{txt}</text>')
    body.append(f'<rect class="panel" x="{left + 240}" y="{ly}" width="18" height="14" rx="2"/>'
                f'<text class="tick" x="{left + 264}" y="{ly + 11}">not run</text>')
    header = ["model", *[d.split("-")[0] for d in drills]]
    rows_tbl = [[NAME[m], *[(f"{t[(m, d)][0]}/{t[(m, d)][1]}" if (m, d) in t else "–") for d in drills]] for m in models]
    return svg(ly + 34, "".join(body), title), (header, rows_tbl)


def fig_latency(runs, models, title):
    """Boxplot (Tukey, on log10 seconds) with jittered runs; timeouts drawn as x at the limit."""
    left, right, row_h = 118, 8, 46
    pw = W - left - right
    top = 4 + 16
    ph = row_h * len(models)
    lo, hi = math.log10(2), math.log10(900)
    x_of = lambda s: left + (math.log10(s) - lo) / (hi - lo) * pw
    rnd = random.Random(7)
    body = [f'<rect class="panel" x="{left}" y="{top}" width="{pw}" height="{ph}"/>']
    for s in (3, 10, 30, 100, 300):
        body.append(f'<line class="grid" x1="{x_of(s):.1f}" x2="{x_of(s):.1f}" y1="{top}" y2="{top + ph}"/>'
                    f'<text class="tick" x="{x_of(s):.1f}" y="{top + ph + 15}" text-anchor="middle">{s} s</text>')
    rows_tbl = []
    limit = max([r["seconds"] for r in runs if r["timeout"]] or [600])
    for i, m in enumerate(models):
        cy = top + row_h * (i + .5)
        body.append(f'<line class="grid" x1="{left}" x2="{left + pw}" y1="{cy:.1f}" y2="{cy:.1f}"/>')
        body.append(f'<text class="lab" x="{left - 8}" y="{cy + 4:.1f}" text-anchor="end">{esc(NAME[m])}</text>')
        mine = [r for r in runs if r["model"] == m and r["seconds"]]
        if not mine:
            continue
        secs = [max(1, r["seconds"]) for r in mine]
        b = boxstats([math.log10(s) for s in secs])
        q = [10 ** v for v in b]
        n_out = sum(r["timeout"] for r in mine)
        marks = []
        for r in mine:
            jy = cy + rnd.uniform(-14, 14)
            if r["timeout"]:
                x = x_of(r["seconds"])
                marks.append(f'<path class="tout" d="M{x - 4:.1f},{jy - 4:.1f}L{x + 4:.1f},{jy + 4:.1f}M{x - 4:.1f},{jy + 4:.1f}L{x + 4:.1f},{jy - 4:.1f}"/>')
            else:
                marks.append(f'<circle class="jit" cx="{x_of(max(1, r["seconds"])):.1f}" cy="{jy:.1f}" r="4.5"/>')
        marks.append(f'<line class="ci" x1="{x_of(q[0]):.1f}" x2="{x_of(q[1]):.1f}" y1="{cy:.1f}" y2="{cy:.1f}"/>'
                     f'<line class="ci" x1="{x_of(q[3]):.1f}" x2="{x_of(q[4]):.1f}" y1="{cy:.1f}" y2="{cy:.1f}"/>'
                     f'<rect class="box" x="{x_of(q[1]):.1f}" y="{cy - 11:.1f}" width="{x_of(q[3]) - x_of(q[1]):.1f}" height="22" rx="2"/>'
                     f'<line class="med" x1="{x_of(q[2]):.1f}" x2="{x_of(q[2]):.1f}" y1="{cy - 11:.1f}" y2="{cy + 11:.1f}"/>')
        tips = [[f"{q[2]:.0f} s", f"median · {NAME[m]}"], [f"{q[1]:.0f}–{q[3]:.0f} s", "quartiles (hinges)"],
                [f"{q[0]:.0f}–{q[4]:.0f} s", "whiskers"], [str(len(mine)), "runs"]]
        if n_out:
            tips.append([str(n_out), f"stopped at the {limit} s limit"])
        rows_tbl.append([NAME[m], len(mine), f"{min(secs):.0f}", f"{q[1]:.0f}", f"{q[2]:.0f}", f"{q[3]:.0f}",
                         f"{max(secs):.0f}", n_out])
        body.append(hit(left, cy - row_h / 2, pw, row_h, tips, f"{NAME[m]}: median {q[2]:.0f} seconds", "".join(marks)))
    rx = x_of(limit)
    body.append(f'<line class="ref" x1="{rx:.1f}" x2="{rx:.1f}" y1="{top - 12}" y2="{top + ph}"/>'
                f'<text class="reft" x="{rx - 6:.1f}" y="{top - 4}" text-anchor="end">time limit {limit} s</text>')
    table = (["model", "runs", "min s", "Q1 s", "median s", "Q3 s", "max s", f"stopped at {limit} s"], rows_tbl)
    return svg(top + ph + 22, "".join(body), title), table


# ---------------------------------------------------------------- page

CSS = """
:root{color-scheme:light;--page:#fff;--panel:#ebebeb;--grid:#fff;--strip:#d9d9d9;--strip-ink:#1a1a1a;
--ink:#191919;--ink-2:#4d4d4d;--hair:#e7e7e7;--rule:#c2c2c2;--series:#257de0;--wash:rgba(37,125,224,.12);
--hover:rgba(0,0,0,.06);--q0:#9dc8f7;--q1:#84b9f3;--q2:#6aabf1;--q3:#519ced;--q4:#338ced;--q5:#257de0;
--q6:#2370cd;--q7:#1b64be;--q8:#1757ac;--q9:#0f4a96;--q10:#0e3d7e}
@media (prefers-color-scheme:dark){:root:where(:not([data-theme="light"])){DARK}}
:root[data-theme="dark"]{DARK}
body{margin:0;background:var(--page);color:var(--ink);font:14px/1.4 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:1080px;margin:0 auto;padding:18px 20px 28px}
.top{display:flex;align-items:baseline;justify-content:space-between}
h1{font-size:19px;font-weight:600;margin:0}
figure{margin:26px 0 0}
[hidden]{display:none!important}
.fighead{display:flex;align-items:baseline;justify-content:space-between;gap:12px}
h2{font-size:15px;font-weight:600;margin:0}
button,select{font:inherit;font-size:12px;color:var(--ink-2);background:var(--page);border:1px solid var(--rule);border-radius:4px;padding:2px 8px}
button{cursor:pointer}
svg{display:block;width:100%;height:auto;margin-top:6px;overflow:visible}
svg text{font-family:system-ui,-apple-system,"Segoe UI",sans-serif}
.panel{fill:var(--panel)}.grid{stroke:var(--grid);stroke-width:1}
.strip{fill:var(--strip)}.stript{fill:var(--strip-ink);font-size:11px}
.tick{fill:var(--ink-2);font-size:11px;font-variant-numeric:tabular-nums}.tick2{fill:var(--ink-2);font-size:10px}
.lab{fill:var(--ink);font-size:11.5px}
.ci{stroke:var(--series);stroke-width:2;stroke-linecap:round}
.pt{fill:var(--series);stroke:var(--panel);stroke-width:2}
.box{fill:var(--wash);stroke:var(--series);stroke-width:2}.med{stroke:var(--series);stroke-width:3}
.jit{fill:var(--series);fill-opacity:.45;stroke:var(--panel);stroke-width:1.5}
.tout{stroke:var(--series);stroke-width:2;stroke-linecap:round;fill:none}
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
DARK = ("color-scheme:dark;--page:#191919;--panel:#262626;--grid:#3a3a3a;--strip:#333;--strip-ink:#efefef;"
        "--ink:#efefef;--ink-2:#9c9c9c;--hair:#303030;--rule:#474747;--series:#338ced;--wash:rgba(51,140,237,.18);"
        "--hover:rgba(255,255,255,.07);" + "".join(f"--q{i}:{c};" for i, c in enumerate(
            ["#0e3d7e", "#0f4a96", "#1757ac", "#1b64be", "#2370cd", "#257de0", "#338ced", "#519ced", "#6aabf1",
             "#84b9f3", "#9dc8f7"])))
QCSS = "".join(f".q{i}{{fill:var(--q{i})}}" for i in range(11))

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
function setTheme(v){if(v)root.dataset.theme=v;else delete root.dataset.theme;sel.value=v}
sel.addEventListener("change",()=>setTheme(sel.value));
if(location.hash==="#dark"||location.hash==="#light")setTheme(location.hash.slice(1));
"""


def table_html(header, rows):
    th = "".join(f"<th>{esc(h)}</th>" for h in header)
    tr = "".join("<tr>" + "".join(f"<td>{esc(c)}</td>" for c in row) + "</tr>" for row in rows)
    return f'<div class="tablewrap" hidden><table><thead><tr>{th}</tr></thead><tbody>{tr}</tbody></table></div>'


def page(figs, n_runs):
    parts = []
    for i, (title, (chart, table)) in enumerate(figs):
        parts.append(f'<figure id="f{i}"><div class="fighead"><h2>{esc(title)}</h2>'
                     f'<button type="button" data-for="f{i}" aria-expanded="false">Table</button></div>'
                     f'{chart}{table_html(*table)}</figure>')
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    css = CSS.replace("DARK", DARK).replace("Q\n", QCSS + "\n")
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1"><title>Hermes drills</title>'
            f'<style>{css}</style></head><body><main><div class="top"><h1>Hermes drills</h1>'
            f'<select id="theme" aria-label="Theme"><option value="">Auto</option><option value="light">Light</option>'
            f'<option value="dark">Dark</option></select></div>{"".join(parts)}'
            f'<footer>{n_runs} graded runs · {stamp}</footer></main><div id="tip" hidden></div>'
            f'<script>{JS}</script></body></html>')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "reports/dashboard.html"))
    a = ap.parse_args()
    runs = load_runs()
    runs += load_timeouts()
    llama = [r for r in runs if r["model"] == BASELINE and r["variant"] in ("", f"-m {BASELINE}")]
    tutor = [r for r in llama if r["set"] in "dh" and r["phase"] in TUTOR_PHASES]
    data = [r for r in llama if r["set"] in "rxyzc" and r["phase"] in DATA_PHASES]
    same = [r for r in runs if r["tag"] >= SAME_HARNESS_FROM]
    models = [m for m, _ in MODELS if any(r["model"] == m for r in same)]
    figs = [
        ("Tutor drills · llama3.1:8b · pass rate by harness version (95% CI)",
         fig_phases(tutor, [("d", "main d1–d5"), ("h", "held out h1–h3")], TUTOR_PHASES, 1, 150, "tutor")),
        ("Data drills · llama3.1:8b · pass rate by harness version (95% CI)",
         fig_phases(data, [s for s in SETS if s[0] in "rxyzc"], DATA_PHASES, 5, 170, "data")),
        ("Harness v0.7.2 · pass rate by model (95% CI)", fig_models(same, models, "models")),
        ("Pass rate by drill and model · harness v0.7.2", fig_heatmap(same, models, "heatmap")),
        ("Seconds per answer by model · harness v0.7.2 (log scale)", fig_latency(same, models, "latency")),
    ]
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page(figs, len(runs)), encoding="utf-8")
    # the numbers the page plots, for checking against the ledger and regrade.py
    for name, rs, key in (("tutor", tutor, lambda r: r["phase"]), ("data", data, lambda r: r["phase"]),
                          ("models", same, lambda r: NAME.get(r["model"], r["model"]))):
        t = tally(rs, lambda r: (key(r), r["set"]))
        print(f"[{name}]")
        order = TUTOR_PHASES + DATA_PHASES + [n for _, n in MODELS]
        for k in sorted({k for k, _ in t}, key=lambda k: order.index(k) if k in order else len(order)):
            cells = [f"{s} {t[(k, s)][0]}/{t[(k, s)][1]}" for s, _ in SETS if (k, s) in t]
            tot = [sum(t[(k, s)][i] for s, _ in SETS if (k, s) in t) for i in (0, 1)]
            print(f"  {k:16s} {'  '.join(cells)}   all {tot[0]}/{tot[1]}")
    print(f"timeouts: {[(NAME.get(r['model'], r['model']), r['drill']) for r in runs if r['timeout']]}")
    print(f"wrote {out} ({out.stat().st_size // 1024} KB, {len(runs)} runs)")


if __name__ == "__main__":
    main()
