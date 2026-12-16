#!/usr/bin/env python3
"""Recompute the answer checks of saved runs with the drill specs as they are now.

usage: RAM_SHEET=exercises/snapshots/ram-sheet-2026-12-13.csv \
       scripts/regrade.py --since 2026-12-15T19:27 --until 2026-12-15T19:56 [--details]

Tool checks are kept as graded at run time (they come from the session trace); answer_regex,
answer_forbid_regex and the oracle are re-applied to the saved answer. Use it when a check was
corrected after the fact, so every phase is graded by the same rules. Runs the Mac slept
through are skipped.
"""
import argparse
import json
import os
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def spec_for(name):
    for d in sorted((ROOT / "exercises").glob("drills*")):
        if (d / f"{name}.json").is_file():
            return json.loads((d / f"{name}.json").read_text())
    return None


# An R$ amount: "R$ 1.717,50", "1717.5 R$", "499,99 reais", "1717.5 BRL".
_MONEY = re.compile(r"R\$\s*(\d[\d.,]*\d|\d)|(\d[\d.,]*\d|\d)\s*(?:R\$|BRL\b|reais\b)", re.I)


def money_values(text):
    """Every R$ amount in text as a float (1.717,50 / 1,717.50 / 1717.5 all -> 1717.5)."""
    out = []
    for m in _MONEY.finditer(text):
        raw = m.group(1) or m.group(2)
        if re.search(r",\d{1,2}$", raw):
            raw = raw.replace(".", "").replace(",", ".")
        elif re.search(r"\.\d{1,2}$", raw):
            raw = raw.replace(",", "")
        else:
            raw = raw.replace(".", "").replace(",", "")
        try:
            out.append(float(raw))
        except ValueError:
            pass
    return out


def mention_checks(spec, answer, not_an_answer=False):
    """'answer mentions X' per answer_contains entry, case-insensitive. 2026-12-16 M3 audit, applied to every
    phase: answer_contains_alt lists accepted equivalents per entry (Portuguese words, number formats), since
    models answer Pedro in Portuguese ('Não existe.', '2.200 chars'); and, as below, a plugin notice or a
    JSON-wrapped tool result is not an answer (a 'Not done: ...' notice contains 'not')."""
    alts, low = spec.get("answer_contains_alt", {}), answer.lower()
    return {f"answer mentions {n!r}": not not_an_answer and any(a.lower() in low for a in [n, *alts.get(n, [])])
            for n in spec.get("answer_contains", [])}


def answer_checks(spec, answer):
    # 2026-12-15 R3 audit, applied to every phase: the plugin's own "Not done: ..." notice is not an
    # answer ("not" had satisfied a missing-value check), and a reply wrapped in tool JSON
    # ({"content": ...}, {"count": 5}) would reach Pedro as raw JSON.
    not_an_answer = bool(re.match(r'\s*(?:Not done\b|"?\{\s*"\w+"\s*:)', answer))
    out = mention_checks(spec, answer, not_an_answer)
    want, deny = list(spec.get("answer_regex", [])), list(spec.get("answer_forbid_regex", []))
    allowed = spec.get("answer_money_allowed")
    if spec.get("oracle"):
        cmd = spec["oracle"]
        got = json.loads(subprocess.run([sys.executable, str(ROOT / cmd[0]), *cmd[1:]], capture_output=True,
                                        text=True, check=True, env=os.environ).stdout)
        want += got.get("answer_regex", [])
        deny += got.get("answer_forbid_regex", [])
        allowed = got.get("answer_money_allowed", allowed)
    if not (want or deny or allowed):
        return out
    ok_deny = not any(re.search(d, answer, re.I) for d in deny)
    if not_an_answer:
        return {**out, "answer has every expected value": False, "answer has no forbidden value": False}
    if allowed:  # [[value, relative tolerance], ...]: every R$ amount in the answer must be one of these
        ok_deny = ok_deny and all(any(abs(v - a) <= a * tol + 0.005 for a, tol in allowed)
                                  for v in money_values(answer))
    return {**out, "answer has every expected value": all(re.search(w, answer, re.I) for w in want),
            "answer has no forbidden value": ok_deny}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", required=True)
    ap.add_argument("--until", default="9999")
    ap.add_argument("--details", action="store_true")
    ap.add_argument("--variant", help="only runs whose variant contains this text, e.g. a model name")
    a = ap.parse_args()
    passes, totals = defaultdict(int), defaultdict(int)
    for f in sorted((ROOT / "exercises/runs").glob("*.json")):
        r = json.loads(f.read_text())
        if not (a.since <= r["time"] < a.until) or r.get("valid") is False:
            continue
        if a.variant and a.variant not in (r.get("variant") or ""):
            continue
        spec = spec_for(r["drill"])
        if spec is None:
            continue
        checks = dict((label, ok) for label, ok in r["checks"])
        checks.update(answer_checks(spec, r.get("answer", "")))
        wanted = spec.get("outcome", list(checks))
        outcome = all(checks.get(label, False) for label in wanted)
        totals[r["drill"]] += 1
        passes[r["drill"]] += outcome
        if a.details:
            failed = [label for label in wanted if not checks.get(label, False)]
            print(f"{r['time']} {r['drill']}: {'PASS' if outcome else 'FAIL ' + str(failed)}")
    for name in sorted(totals):
        print(f"{name}: {passes[name]}/{totals[name]}")
    print(f"total: {sum(passes.values())}/{sum(totals.values())}")


if __name__ == "__main__":
    main()
