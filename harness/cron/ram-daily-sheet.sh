#!/bin/bash
# Cron job ram-price-daily-sheet, run with no model (no_agent). Switched 2026-12-15 by Claude for
# Pedro: the model-driven run worked 1 of 6 days (Dec 10-15) and once posted fake tool calls.
# fetch + sheet, then a short summary; stdout is the Discord post. Source: ~/dev/hermes/harness/cron.
cd /Users/home/.hermes/ram-price-tracker || { echo "RAM job: /Users/home/.hermes/ram-price-tracker is missing"; exit 1; }
py=.venv/bin/python
log=$(mktemp)
if $py -m ram_price_tracker.cli fetch >"$log" 2>&1; then
  note="$(grep -o 'ingested [0-9]* RAM record(s)' "$log" | head -1)"
else
  note="fetch falhou hoje ($(tail -1 "$log" | cut -c1-120)); preços da última coleta"
fi
if ! $py -m ram_price_tracker.cli sheet >>"$log" 2>&1; then
  echo "RAM job: sheet failed: $(tail -3 "$log")"; rm -f "$log"; exit 1
fi
rm -f "$log"
exec $py /Users/home/.hermes/scripts/ram_daily_post.py "$note"
