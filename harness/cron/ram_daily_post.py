#!/usr/bin/env python3
"""Discord summary of the RAM sheet: cheapest 16GB and 32GB in R$ with links, big drops.
usage: ram_daily_post.py [note]   (note: what fetch said, e.g. 'ingested 44 RAM record(s)')

Accuracy (2026-12-15 check): the sheet keeps the last price of products the latest fetch did not
see, with no date (some were from Nov 18). Each line now says when its price was last seen, and
drops are listed only for products seen in the latest fetch.
"""
import csv
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

SHEET = Path.home() / ".hermes/ram-price-tracker/data/sheet.csv"
HISTORY = SHEET.with_name("history.db")


def last_seen() -> dict:
    """sku -> local datetime of its latest observation (empty if the history is unreadable)."""
    try:
        con = sqlite3.connect(f"file:{HISTORY}?mode=ro", uri=True)
        rows = con.execute("SELECT sku, MAX(timestamp) FROM price_history GROUP BY sku").fetchall()
        con.close()
    except sqlite3.Error:
        return {}
    out = {}
    for sku, ts in rows:
        try:
            out[sku] = datetime.fromisoformat(ts).astimezone()
        except (TypeError, ValueError):
            pass
    return out


def brl(value: float) -> str:
    return "R$ " + f"{value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def main() -> int:
    rows = list(csv.DictReader(SHEET.open(encoding="utf-8")))
    seen = last_seen()
    newest = max(seen.values()) if seen else None

    def fresh(r) -> bool:
        return bool(newest and r["sku"] in seen and newest - seen[r["sku"]] < timedelta(hours=6))

    def age(r) -> str:
        if not seen or fresh(r):
            return ""
        return f" · ⚠ preço visto em {seen[r['sku']]:%d/%m}" if r["sku"] in seen else " · ⚠ data do preço desconhecida"
    priced = [r for r in rows if r["price_brl"] and r["capacity_gb"] in ("16", "32", "64")]
    when = datetime.fromtimestamp(SHEET.stat().st_mtime).strftime("%d/%m %H:%M")
    note = f" · {sys.argv[1]}" if len(sys.argv) > 1 and sys.argv[1] else ""
    out = [f"**RAM DDR4 p/ X570 · planilha de {when}** ({len(rows)} produtos, {len(priced)} com preço em R$){note}"]
    for cap, top in (("16", 3), ("32", 3)):
        best = sorted((r for r in priced if r["capacity_gb"] == cap), key=lambda r: float(r["price_brl"]))[:top]
        if best:
            out.append(f"**{cap}GB, mais baratas:**")
            out += [f"• {brl(float(r['price_brl']))} · {r['product'][:70]} · <{r['url']}>{age(r)}" for r in best]
    drops = sorted((r for r in priced if r["delta_24h_pct"] not in ("", "None") and float(r["delta_24h_pct"]) <= -5
                    and (fresh(r) or not seen)), key=lambda r: float(r["delta_24h_pct"]))[:3]
    if drops:
        out.append("**Quedas (produtos vistos nesta coleta, vs. o preço anterior):**")
        out += [f"• {float(r['delta_24h_pct']):+.1f}% → {brl(float(r['price_brl']))} · {r['product'][:60]} · <{r['url']}>"
                for r in drops]
    if seen:
        old = sum(1 for r in priced if not fresh(r))
        if old:
            out.append(f"{old} de {len(priced)} preços não foram vistos nesta coleta (valem da última vez que apareceram).")
    out.append(f"Planilha completa: {SHEET}")
    print("\n".join(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
