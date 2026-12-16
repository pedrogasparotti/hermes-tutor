# Where the harness work stands (2026-12-16 07:40)

Goal (Pedro): make the Hermes harness run weak local models well, first of all reading simple data
(RAM price sheet, small CSV/JSON files) and the daily RAM job.
Evidence: research/sources-ledger.md (sources -> local check -> change -> drill result).
Dashboard: reports/dashboard.html (methods: reports/methods.html), rebuilt by
`python3 -I scripts/dashboard.py`. Single scores: `python3 -I scripts/regrade.py --since <time> [--variant MODEL]`.

## Live now
- pantano-harness v0.7.2 (~/.hermes/plugins/pantano-harness): tool-misuse guards and repairs, task card,
  table summaries for data files, question -> datatable.py query, one-command jobs reply with the output.
- Pedro's default model: llama3.1:8b (unchanged). Daily job ram-price-daily-sheet at 08:00 runs it.
- Drills run other models with `hermes -z -m MODEL` (DRILL_HERMES_ARGS), never touching the default.
- Resource sampler: `python3 -I scripts/resmon.py --until <time>` -> exercises/resources/resmon-*.csv,
  joined to runs by the dashboard (figure 6).

## Results on harness v0.7.2 (data drills pooled; ledger section M2-M4 has every number)
- qwen3.5:9b 76% (1 round), qwen3.5:4b 71%, qwen3:4b-2507 68%, llama3.1:8b 48%, granite4:tiny-h 0%.
  Each qwen beats the 8B (Fisher p 0.004-0.03); the qwens tie with each other (p >= 0.6).
- Tutor drills: qwen3.5:4b 16/16, qwen3.5:9b 7/8 (one timeout), qwen3-2507 19/24, llama3.1:8b 14/24.
- Median seconds per answer: qwen3-2507 18, qwen3.5:4b 39, llama3.1:8b 48, qwen3.5:9b 134.
- GPU memory: 4.6 GB (qwen3.5:4b), 5.3 (qwen3-2507), 6.9 (8B), 8.9 (9b); the Mac peaks at 12-15 of 16 GB.
- Still weak for every model: new phrasings of subset counts and averages (fresh z set: 9b 2/7,
  qwen3.5:4b 11/21), US$ vs R$ rows, listing rows that do not fit the question.

## Next, if continued
1. Pedro decides whether to switch the default model (candidates: qwen3.5:4b for accuracy and tutor
   drills at 4.6 GB, qwen3-2507 for speed). Not to be changed without Pedro. After a switch: watch the
   08:00 job for two days and rerun the data sets once.
2. More fresh questions (a z2 set) before tuning anything on z: z is the only untuned test.
3. Delete granite4:tiny-h (4.2 GB) only if Pedro says yes.

## Rules learned the hard way
- Run batches only with the Mac awake: `scripts/drill-batch` (caffeinate -i -s). Sleeping runs are
  marked invalid and skipped. No batch near the 08:00 job (07:00-12:00 guard in the chains).
- Never edit AGENTS.md, lessons, skills, drill files or the runner while a batch is running.
- Plugin changes need `hermes gateway restart`: check the network first, never during a batch or a
  chat, confirm "[Discord] Connected as hal9000".
- Audit passes as well as failures: every audit so far found false passes (right number, wrong rows or
  a wrong extra claim) and false failures (English-only words, number formats). Grader rules apply to
  every phase; record the before/after in the ledger.
- Models answer in Portuguese even to English prompts (Hermes memory: Pedro writes Portuguese).
