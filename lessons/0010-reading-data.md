# Lesson 0010: answering questions about data (tables, CSV, JSON)

## What went wrong (Pedro, Discord, 2026-12-14 and 15)
- He asked "procure localmente nos nossos dados": you searched the web.
- He said dollar prices are no good: you made up an R$ price (R$ 529,99) and store links.
- You read the history log (records.jsonl) and named a deal that was not the cheapest, with no link.
- In a drill you read 11 rows and named November as the most expensive month. It was February.

## The rule
Local data question = read the local file, then copy numbers from the tool result.

1. "nossos dados", "localmente", "planilha", "our data": the answer is in a local file, never the web.
   RAM prices: /Users/home/.hermes/ram-price-tracker/data/sheet.csv (one row per product, latest price).
2. Call read_file on the file. The result comes with a table_summary computed by code from every row:
   lowest and highest values with their rows and links, counts per group, empty cells.
3. Answer from table_summary. Do not sort, count or average rows yourself: an 8B model gets that wrong.
4. A question the summary does not answer (a filter, an average over some rows): run the command the
   summary shows, for example
   python3 /Users/home/.hermes/plugins/pantano-harness/datatable.py FILE --where capacity_gb=32 --sort price_brl --top 3
5. Give the price exactly as the data has it, in R$, with the url from the same row.
6. A value the data does not have (an empty price_brl, a month not in the file): say it is missing.
   Never convert US$ to R$, never guess.

## Check before you send
Every R$ number and every link in your answer must appear in a tool result. The harness flags the
ones that do not, under "not verified".
