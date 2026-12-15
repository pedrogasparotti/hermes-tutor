#!/bin/bash
# Daily RAM sheet for cron job ram-price-daily-sheet. Hermes runs this ONE command and posts its
# output (2026-12-15: the old job loaded a 13.6K-char "build a repo" skill and worked 1 of 6 days).
# fetch + sheet, then a short summary in Portuguese on stdout. --no-fetch: summary of the current
# sheet only (drills; no scraping). Source: ~/dev/hermes/harness/cron.
cd /Users/home/.hermes/ram-price-tracker || { echo "RAM job: /Users/home/.hermes/ram-price-tracker is missing"; exit 1; }
py=.venv/bin/python
if [ "${1:-}" = "--no-fetch" ]; then
  exec $py /Users/home/.hermes/scripts/ram_daily_post.py "sem coleta nova (teste)"
fi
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
