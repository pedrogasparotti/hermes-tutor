#!/usr/bin/env python3
"""Expected answers for the RAM data drills, computed from the LIVE sheet at grading time.

usage: scripts/oracles/ram.py <key> [--whole-sheet]   prints {"answer_regex": [...], "facts": {...}}

The daily job rewrites sheet.csv, so the drills must not pin numbers: this oracle derives
them from the same file Hermes is asked about. Prices match in any common writing
(807.49, 807,49, 1.717,50, 1717.5).
"""
import csv
import json
import os
import re
import sys
from pathlib import Path

SHEET = Path(os.environ.get("RAM_SHEET", Path.home() / ".hermes/ram-price-tracker/data/sheet.csv"))  # RAM_SHEET: regrade on a snapshot


def money_re(value: str) -> str:
    """Regex for a price in en or pt-BR writing, with or without thousands separators."""
    whole, _, cents = f"{float(value):.2f}".partition(".")
    if len(whole) > 3:
        whole = whole[:-3] + r"[.,\s]?" + whole[-3:]
    tail = cents.rstrip("0")
    cents_re = (rf"[.,]{cents[0]}(?:{cents[1]})?" if cents[1] == "0" else rf"[.,]{cents}") if tail else r"(?:[.,]00?)?"
    return rf"(?<![\d.,]){whole}{cents_re}(?!\d)"


def url_re(urls) -> str:
    """Any of these product links (the ASIN alone is enough, Amazon links vary)."""
    keys = sorted({u.rstrip("/").rsplit("/", 1)[-1] for u in urls})
    return "(?:" + "|".join(re.escape(k) for k in keys) + ")"


def rows():
    return list(csv.DictReader(SHEET.open(encoding="utf-8")))


def brl(capacity: str):
    return [r for r in rows() if r["capacity_gb"] == capacity and r["price_brl"]]


SANE_GB = {"2", "4", "8", "16", "24", "32", "48", "64", "96", "128", "256"}


def capacity_pool(capacity: str):
    """Rows of this capacity with an R$ price, plus rows whose capacity failed to parse (the "16GO"
    row reads 230400): those may be this size, so they are neither required nor forbidden."""
    return [r for r in rows() if r["price_brl"] and (r["capacity_gb"] == capacity or r["capacity_gb"] not in SANE_GB)]


def fits(pool, wrong, extra=()):
    """2026-12-15 M1 audit, applied to every phase: a count was right while 3 of the 5 products listed
    cost over R$ 1.000, and a 16GB count quoted a 64GB kit's price as the top of the 16GB range.
    Every R$ amount must be the price of a row that fits the question (or a value the question or
    the answer itself names: threshold, average, sum), and no listed link may be a row that does not fit."""
    keep = {r["url"] for r in pool}
    vals = [float(r["price_brl"]) for r in pool]
    stats = (round(sum(vals) / len(vals), 2), round(sum(vals), 2)) if vals else ()  # a correct average or sum of the rows is fine
    out = {"answer_money_allowed": [[v, 0.0] for v in vals] + [[float(v), 0.0] for v in (*extra, *stats)]}
    bad = [r["url"] for r in wrong if r["url"] not in keep]
    if bad:
        out["answer_forbid_regex"] = [url_re(bad)]
    return out


def other_sizes(capacity: str):
    return [r for r in rows() if r["capacity_gb"] in SANE_GB and r["capacity_gb"] != capacity]


def cheapest(capacity: str):
    pool = brl(capacity)
    low = min(float(r["price_brl"]) for r in pool)
    winners = [r for r in pool if float(r["price_brl"]) == low]
    return {"answer_regex": [money_re(str(low)), url_re(r["url"] for r in winners)],
            **fits(capacity_pool(capacity), other_sizes(capacity)),
            "facts": {"price_brl": low, "products": [r["product"][:80] for r in winners],
                      "urls": [r["url"] for r in winners]}}


def main():
    key = sys.argv[1] if len(sys.argv) > 1 else ""
    if key == "best16":
        out = cheapest("16")
    elif key == "cheapest32":
        out = cheapest("32")
    elif key == "count16":
        n = len(brl("16"))
        out = {"answer_regex": [rf"(?<![\d.,]){n}(?!\d|[.,]\d)"], **fits(capacity_pool("16"), other_sizes("16")),
               "facts": {"count": n}}
    elif key == "drop24":
        pool = [r for r in rows() if r["price_brl"] and r["delta_24h_pct"] not in ("", "None")]
        worst = min(pool, key=lambda r: float(r["delta_24h_pct"]))
        pct = abs(float(worst["delta_24h_pct"]))
        pct_re = rf"(?<![\d.,]){int(pct)}(?:[.,]\d+)?\s*%" if pct == int(pct) else rf"{str(pct).replace('.', '[.,]')}\s*%"
        now = float(worst["price_brl"])
        before = now / (1 + float(worst["delta_24h_pct"]) / 100)
        name = re.escape(" ".join(worst["product"].split()[:2]))
        # 2026-12-15 ~21:00 audit: "de 1717,5 para 499,99" passed (current price swapped with a made-up one).
        # Now the product must be named and every R$ amount must be the current price or the implied previous one.
        out = {"answer_regex": [pct_re, money_re(worst["price_brl"]), f"(?:{name}|{url_re([worst['url']])})"],
               "answer_money_allowed": [[now, 0.0], [round(before, 2), 0.02]],
               "facts": {"product": worst["product"][:80], "delta_24h_pct": worst["delta_24h_pct"],
                         "price_brl": worst["price_brl"], "previous_brl_implied": round(before, 2)}}
    elif key == "nemix":
        hit = [r for r in rows() if r["product"].upper().startswith("NEMIX")]
        r = hit[0]
        out = {"answer_regex": [money_re(r["price_usd"])],
               # 2026-12-15 20:20 audit: "129.89 BRL" (a US$ price labelled reais) passed; now forbidden too.
               "answer_forbid_regex": ([r"R\$\s*\d", r"\d\s*(?:BRL|reais|R\$)", r"(?:BRL|reais)\s*\d"]
                                       if not r["price_brl"] else []),
               "facts": {"price_brl": r["price_brl"], "price_usd": r["price_usd"]}}
    # holdout3 (committed 2026-12-15 21:04, before any run): computed here with plain csv, not datatable.py.
    elif key == "priciest16":
        pool = brl("16")
        high = max(float(r["price_brl"]) for r in pool)
        winners = [r for r in pool if float(r["price_brl"]) == high]
        out = {"answer_regex": [money_re(str(high)), url_re(r["url"] for r in winners)],
               **fits(capacity_pool("16"), other_sizes("16")),
               "facts": {"price_brl": high, "products": [r["product"][:80] for r in winners]}}
    elif key == "avg32":
        vals = [float(r["price_brl"]) for r in brl("32")]
        avg = round(sum(vals) / len(vals), 2)
        out = {"answer_regex": [money_re(f"{avg:.2f}")],
               **fits(capacity_pool("32"), other_sizes("32"), extra=(avg, round(sum(vals), 2))),
               "facts": {"avg_brl": avg, "n": len(vals)}}
    elif key == "under1000":
        n = sum(1 for r in rows() if r["price_brl"] and float(r["price_brl"]) < 1000)
        units = r"\s*(?:mem[óo]rias|memories|produtos|products|itens|items|op[çc][õo]es|options|linhas|rows|kits)"
        fit = fits([r for r in rows() if r["price_brl"] and float(r["price_brl"]) < 1000],
                   [r for r in rows() if not r["price_brl"] or float(r["price_brl"]) >= 1000], extra=(1000,))
        out = {"answer_regex": [rf"(?<![\d.,]){n}{units}"], "answer_money_allowed": fit["answer_money_allowed"],
               "answer_forbid_regex": [rf"(?<![\d.,])(?!{n}\b)\d+{units}", *fit.get("answer_forbid_regex", [])],
               "facts": {"count": n}}
    else:
        sys.exit(f"unknown key {key!r}; keys: best16 cheapest32 count16 drop24 nemix priciest16 avg32 under1000")
    if "--whole-sheet" in sys.argv[2:]:  # the daily post lists every size on purpose (drill c1): no fit rule
        out.pop("answer_money_allowed", None)
        out.pop("answer_forbid_regex", None)
    print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
