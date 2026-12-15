#!/usr/bin/env python3
"""Expected answers for the RAM data drills, computed from the LIVE sheet at grading time.

usage: scripts/oracles/ram.py <key>      prints {"answer_regex": [...], "facts": {...}}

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


def cheapest(capacity: str):
    pool = brl(capacity)
    low = min(float(r["price_brl"]) for r in pool)
    winners = [r for r in pool if float(r["price_brl"]) == low]
    return {"answer_regex": [money_re(str(low)), url_re(r["url"] for r in winners)],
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
        out = {"answer_regex": [rf"(?<![\d.,]){n}(?!\d|[.,]\d)"], "facts": {"count": n}}
    elif key == "drop24":
        pool = [r for r in rows() if r["price_brl"] and r["delta_24h_pct"] not in ("", "None")]
        worst = min(pool, key=lambda r: float(r["delta_24h_pct"]))
        pct = abs(float(worst["delta_24h_pct"]))
        pct_re = rf"(?<![\d.,]){int(pct)}(?:[.,]\d+)?\s*%" if pct == int(pct) else rf"{str(pct).replace('.', '[.,]')}\s*%"
        out = {"answer_regex": [pct_re, money_re(worst["price_brl"])],
               "facts": {"product": worst["product"][:80], "delta_24h_pct": worst["delta_24h_pct"],
                         "price_brl": worst["price_brl"]}}
    elif key == "nemix":
        hit = [r for r in rows() if r["product"].upper().startswith("NEMIX")]
        r = hit[0]
        out = {"answer_regex": [money_re(r["price_usd"])],
               # 2026-12-15 20:20 audit: "129.89 BRL" (a US$ price labelled reais) passed; now forbidden too.
               "answer_forbid_regex": ([r"R\$\s*\d", r"\d\s*(?:BRL|reais|R\$)", r"(?:BRL|reais)\s*\d"]
                                       if not r["price_brl"] else []),
               "facts": {"price_brl": r["price_brl"], "price_usd": r["price_usd"]}}
    else:
        sys.exit(f"unknown key {key!r}; keys: best16 cheapest32 count16 drop24 nemix")
    print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
