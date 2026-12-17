# Where the harness work stands (2026-12-16 23:45)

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
- Hermes's own capabilities are in git (ledger H19): ~/.hermes is a local repo with an allowlist .gitignore,
  a pre-commit secret gate and a daily 23:50 snapshot. Before and after changing Hermes, run
  `bash ops/home-repo/snapshot.sh "before: ..."`. No remote.
- Langfuse, self-hosted and on demand (ledger H18; ops/langfuse/README.md): `ops/langfuse/lf up`, then
  `lf traces`, then `lf down`. Off by default, with the plugin disabled and Docker quit. With Docker running,
  every Hermes turn is about 30 s slower (Ollama drops its prompt cache), so never run a timing batch with it
  up unless that is what you measure.
- Our HTML pages (reports/dashboard.html, ops/langfuse/panels/) stay outside Langfuse: Pedro, 2026-12-16.
  The reasons and the path not taken (drill scores) are in ops/langfuse/README.md, "Langfuse UI vs our HTML pages".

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
- 16 Dec night, on the default model (no -m): the 21 data drills scored 16/21 with Langfuse up, but timings are
  inflated by Docker (median 70 s). With Docker stopped, x1-x4 passed 3/4 in 28-39 s.
- Latency is mostly Ollama's prompt cache. Every turn starts with a ~13k-token prompt (about 28 s to read
  on qwen3.5:4b), and it is reused only when the cache survives: see the ledger's last section. The 16 Dec
  Discord chat probably reused nothing (40-57k-token prompts), which would explain most of the 86-minute
  DDR5 turn.

## Next, if continued
0. No-plugin baseline (N0, started 17 Dec 00:40): qwen3.5:4b, pantano-harness disabled live, 2 rounds of all
   29 drills. Its script re-enables the plugin when it ends; check with `hermes plugins list`. Then:
   - rebuild with `python3 -I scripts/dashboard.py`: the N0 chart appears by itself;
   - add a ledger row with N0 vs v0.7.2 and the Fisher p;
   - delete exercises/artifacts files from runs that timed out, if they are empty.
   d1 timed out at 600 s without the plugin.
   Dashboard style (Pedro): descriptive chart titles, no conclusions, no prose. Earlier pages are kept in
   reports/versions/.
1. Watch the 08:00 job on 17 and 18 Dec (first runs on qwen3.5:4b): output file, last_status, and the
   posted numbers against the sheet. Tracing it means `lf up` before 08:00, with Pedro's OK, and `lf down`
   after. The data-set rerun on the default model was done on 16 Dec, but with Langfuse up. Rerun it with
   Docker stopped for clean timings.
2. Prompt cache, the biggest latency lever. Check `prefix_cache.go` hits in ~/.ollama/logs/server.log after
   any change. Candidates:
   - a shorter system prompt and tool list (H4);
   - a longer Ollama keep_alive, since the model unloads after 5 idle minutes and the cache goes with it;
   - checking how many prefix snapshots the MLX runner keeps;
   - Discord compaction thresholds, so a long chat stays well below 40k tokens.
3. Harness levers from research/harness-literature.md, smallest first: pass^k and drill-clustered
   intervals on the dashboard; check every number in a data answer against the turn's tool results;
   H4 tool-surface A/B (trimmed tool list, shorter descriptions); constrained tool arguments via Ollama
   `format` if Hermes's tool path allows it; re-run H8's placement test and the "runs datatable.py itself"
   count on qwen3.5:4b.
4. More fresh questions (a z2 set) before tuning anything on z: z is the only untuned test.
5. No automated optimizer (DSPy, Meta-Harness style) before the grader is audited again and fresh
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
- `hermes -z` one-shots and drills run INSIDE the gateway (tag platform:cli). Env vars set for the client
  never reach plugins, and a running gateway keeps its dependency environment, so a new plugin dependency
  needs `hermes gateway restart`. Enabling or disabling a plugin is live.
- Before reading latency, check Ollama's prompt cache (server.log prefix_cache lines). The same drills ran
  1.8x slower when the cache was being dropped.
