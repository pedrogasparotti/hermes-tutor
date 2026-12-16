# Where the harness work stands (2026-12-16 08:30)

Goal (Pedro): make the Hermes harness run weak local models well, first of all reading simple data
(RAM price sheet, small CSV/JSON files) and the daily RAM job.
Evidence: research/sources-ledger.md (sources -> local check -> change -> drill result).
Dashboard: reports/dashboard.html (methods: reports/methods.html), rebuilt by
`python3 -I scripts/dashboard.py`. Single scores: `python3 -I scripts/regrade.py --since <time> [--variant MODEL]`.
Research: research/harness-literature.md (what peer-reviewed work says about harnesses, 41 works, mapped to
our H-rows, with a "next, smallest first" list). LinkedIn draft: posts/linkedin-harness-research.md.

## Live now
- pantano-harness v0.7.2 (~/.hermes/plugins/pantano-harness): tool-misuse guards and repairs, task card,
  table summaries for data files, question -> datatable.py query, one-command jobs reply with the output.
- Pedro's default model: qwen3.5:4b since 2026-12-16 08:03 (ledger H17; was llama3.1:8b; backup
  ~/.hermes/config.yaml.bak-20261216T0803-qwen). The gateway rereads config.yaml each turn, so Discord
  chats use it without a restart. The 08:00 job ran on llama3.1:8b on 16 Dec and runs qwen3.5:4b from 17 Dec.
- Drills without `-m` now run qwen3.5:4b. Baseline runs need `DRILL_HERMES_ARGS="-m llama3.1:8b"`.
  The dashboard labels every run by the model in state.db (sessions.model), so old and new runs stay apart.
- Installed models: qwen3.5:4b, qwen3.5:9b, qwen3:4b-instruct-2507-q4_K_M, llama3.1:8b (+ older coder
  models). granite4:tiny-h deleted on 16 Dec (Pedro approved).
- Resource sampler: `python3 -I scripts/resmon.py --until <time>` -> exercises/resources/resmon-*.csv,
  joined to runs by the dashboard (figure 6).

## Results on harness v0.7.2 (data drills pooled; ledger sections M2-M4 and 2026-12-16 have every number)
- qwen3.5:9b 76% (1 round), qwen3.5:4b 71%, qwen3:4b-2507 68%, llama3.1:8b 48%, granite4:tiny-h 0%.
  Each qwen beats the 8B (Fisher p 0.004-0.03); the qwens tie with each other (p >= 0.6).
  Dashboard colors: green triangle = better than llama3.1:8b, blue = llama3.1:8b (baseline), red = worse.
- Reliability, pass^3 (right three times out of three): qwen3-2507 0.58, qwen3.5:4b 0.52, llama3.1:8b 0.30.
- Tutor drills: qwen3.5:4b 16/16, qwen3.5:9b 7/8 (one timeout), qwen3-2507 19/24, llama3.1:8b 14/24.
- Median seconds per answer: qwen3-2507 18, qwen3.5:4b 39, llama3.1:8b 48, qwen3.5:9b 134.
- GPU memory: 4.6 GB (qwen3.5:4b), 5.3 (qwen3-2507), 6.9 (8B), 8.9 (9b); the Mac peaks at 12-15 of 16 GB.
- Still weak for every model: new phrasings of subset counts and averages (fresh z set: 9b 2/7,
  qwen3.5:4b 11/21), US$ vs R$ rows, listing rows that do not fit the question.

## Next, if continued
1. Watch the 08:00 job on 17 and 18 Dec (first runs on qwen3.5:4b): output file, last_status, and the
   posted numbers against the sheet. Rerun the data sets once on the default (no -m).
2. Harness levers from research/harness-literature.md, smallest first: pass^k and drill-clustered
   intervals on the dashboard; check every number in a data answer against the turn's tool results;
   H4 tool-surface A/B (trimmed tool list, shorter descriptions); constrained tool arguments via Ollama
   `format` if Hermes's tool path allows it; re-run H8's placement test and the "runs datatable.py itself"
   count on qwen3.5:4b.
3. More fresh questions (a z2 set) before tuning anything on z: z is the only untuned test.
4. No automated optimizer (DSPy, Meta-Harness style) before the grader is audited again and fresh
   holdouts exist: an optimizer learns the grader's mistakes too.

## Rules learned the hard way
- Run batches only with the Mac awake: `scripts/drill-batch` (caffeinate -i -s). Sleeping runs are
  marked invalid and skipped. No batch near the 08:00 job (07:00-12:00 guard in the chains).
- Never edit AGENTS.md, lessons, skills, drill files or the runner while a batch is running.
- Plugin changes need `hermes gateway restart`: check the network first, never during a batch or a
  chat, confirm "[Discord] Connected as hal9000". (Config edits do not: the gateway rereads config.yaml.)
- Audit passes as well as failures: every audit so far found false passes (right number, wrong rows or
  a wrong extra claim) and false failures (English-only words, number formats). Grader rules apply to
  every phase; record the before/after in the ledger.
- Models answer in Portuguese even to English prompts (Hermes memory: Pedro writes Portuguese).
