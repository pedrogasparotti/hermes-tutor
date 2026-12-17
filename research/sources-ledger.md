# Sources ledger: research used to make the Hermes harness run weaker models

Rule: no harness change ships from a source alone. Each claim is checked against the
installed Hermes (checkout /Users/home/.hermes/hermes-agent, its website/docs and
hermes_cli/config_defaults.py) or measured with the drills before it is applied.
Brief: research/2026-12-15-self-hosted-hermes-brief.md (verbatim, 2026-12-15).
Reliability key (from the brief): O official, C community, V vendor, B blog, I issue, M mirror.

Status: VERIFIED (checked locally) · MEASURED (checked by drill or command) ·
UNVERIFIED (not checked) · CONTRADICTED · N/A (not relevant to this machine)

## Read in full or in part on 2026-12-15 (by Claude, via web fetch)

| # | Source | Type | Claim used | Local check | Status | Harness action |
|---|---|---|---|---|---|---|
| S1 | OnlyTerp guide 04-local-models.md | C | `agent.tool_use_enforcement: true` for models that describe tool use instead of calling | config_defaults.py:153 — "auto" = gpt/codex only, so llama3.1 never got it | VERIFIED key; MEASURED no gain (E vs D) | H1: set true, reverted to auto 09:35 |
| S2 | OnlyTerp guide | C | `agent.execution_guidance: true` for models that claim done without checking (~830 tokens) | config_defaults.py:159 — "auto" list excludes llama | VERIFIED key; MEASURED no gain (E vs D) | H1: set true, reverted to auto 09:35 |
| S3 | OnlyTerp guide | C | trim tools for small models; prefix ~5.1K tokens (terminal,file) vs ~14K default | `hermes prompt-size`: 19.0 KB prompt + 32.4 KB schemas (19 tools) | MEASURED | H4: experiment, deferral not removal |
| S4 | OnlyTerp guide | C | serve >= 64K context, set on server; `model.ollama_num_ctx` | `ollama ps` CONTEXT 65536; config ollama_num_ctx 65536 | VERIFIED | none needed |
| S5 | Issue #43900 | I | Ollama /v1 drops num_ctx -> 4096 default | `ollama ps` shows 65536 on this machine | N/A here | none; recheck after Ollama updates |
| S6 | OnlyTerp guide | C | `delegation.max_concurrent_children` 1-2 on one GPU | default 10 (config_defaults.py:1323); 16 GB Mac | VERIFIED key | H5: set 2 |
| S7 | OnlyTerp guide | C | `OLLAMA_KEEP_ALIVE=24h` avoids reloads | `ollama ps` UNTIL "3 minutes from now" | VERIFIED symptom | proposal only (Ollama service, not Hermes) |
| S8 | OnlyTerp guide | C | `model.streaming: false` if tool calls leak into text | key exists (config.yaml comment: escape hatch for servers whose streaming tool-call path leaks calls into text); symptom measured: 4 of 75 drill answers were tool-call JSON printed as text, 3 of them failed | MEASURED symptom, cause UNVERIFIED | not applied: at ~5% a test needs ~200 runs, and streaming off also drops stall detection. Revisit if the rate grows |
| S9 | hermesagentai.org local-models | B | check with `hermes prompt-size` and `hermes tools` | commands exist in installed CLI | VERIFIED | used for H4 measurement |
| S10 | Glukhov skill authoring | B | router-style description; sections When to use / Quick reference / Procedure / Pitfalls / Verification; deterministic helpers in scripts/ | Hermes skills doc: progressive disclosure, skill_view on demand | VERIFIED (format) | H3: restructure tutor-channel, add scripts/ |
| S11 | Substack SKILL.md article | B | `name` must match folder or loader skips silently; test with `hermes -s <name>` | tutor-channel name == folder | VERIFIED | keep; add `-s` test to drills |
| S12 | arXiv SkillReducer 2603.29919 | B (preprint) | every injected skill token costs attention; keep core rules in body, move the rest to references | general study, not Hermes | UNVERIFIED for 8B | guide only: keep SKILL.md short |
| S13 | Hermes Atlas token bill | C | bill is mostly fixed overhead; slimmers remove capability ("the agent can only use tools it can still see") | prompt-size above | MEASURED | H4 keeps tools reachable via deferral |
| S14 | Glukhov production setup | B | one profile per responsibility; "expose the smallest useful surface" | profiles documented in installed docs | VERIFIED (exists) | proposal: separate 8B profile if H4 hurts Discord work |
| S15 | NeuralTrust security | V (sells security) | one-shot (-z) runs deny dangerous commands; plugin pre_tool_call can block | -z help: "approvals are auto-bypassed"; pantano-harness uses pre_tool_call block | PARTLY CONTRADICTED (help text says approvals bypassed in -z) | H2: guards live in plugin hooks, which run regardless of approval mode |
| S16 | Dangerous-patterns plugin wiki | C | deny via pre_tool_call `{"action": "block"}` survives --yolo/approvals off; agent can edit its own safety config | pantano-harness code returns the same shape | VERIFIED (shape) | H2; ledger note: Hermes can edit ~/.hermes/plugins (same filesystem) |
| S17 | Hermes security doc (installed) | O | `HERMES_WRITE_SAFE_ROOT` confines writes; credential paths always denied | website/docs/user-guide/security.md:420-436 | VERIFIED | proposal: drill runs confined to /Users/home/dev/hermes |

## Listed in the brief, not read by Claude

Not used for any change. Read before relying on them: Fast.io guides, Hostinger, RevOS,
Hermes Atlas deployment list, Composio, Vectorize, Cognee, DEV articles, Trilogy review,
NVIDIA playbook, Medium articles, issues #9459 #344 #7708 #31516 #24445 #5563 #58075 #523 #44771,
work-machine guide (redirected to another domain, not followed), PyPI hermes-ollama-native
(bot challenge page, not read).

## Harness changes and the evidence for each (filled as they ship)

| ID | Change | Sources | Drill effect |
|---|---|---|---|
| H0 | pantano-harness `max_chars` 6000 -> 4000 so it loads at all | local log | live after gateway restart 2026-12-15 01:11 (59 plugins enabled, was 58) |
| H1 | tool_use_enforcement + execution_guidance + intent_ack_continuation true | S1 S2 | live; system prompt 19.0 KB -> 23.7 KB (with plugin section). H0-H3 batch: 9/15 outcomes, same as B0 9/15; d1 0/3 -> 1/3, d2 1/3 -> 0/3. Watch: d3 run wrote its answer to a file (possible enforcement side effect, n=1) **Reverted to auto 2026-12-15 09:35**: phase E (all true) 15/32 vs phase D (all auto) 17/32 on the same plugin v0.4 and drills; per-behaviour rates equal within noise; the three flags cost ~990 input tokens per model call (first call 13,310 -> 12,322). S1/S2 claims not supported for llama3.1:8b on these drills |
| H2 | plugin guards: skill_manage misuse, globs in read_file, skill_view on plain files | S15 S16 + drills | live; 11/11 unit tests (tests/test_pantano_guards.py) |
| H3 | deterministic `ask_tutor.py` helper; skill v2.0 in authoring-guide format | S10 S11 + Pedro's 2026-12-10 plans | live; drills pending |
| H2b | pantano-harness v0.2: (1) argument errors classified `bad-arguments` (the word "timeout" in Hermes's valid-parameter list was misread as a timeout); (2) blocked calls no longer counted as failures; (3) tool lockout skips bad-arguments and expires after 1 h; (4) `modify` repairs: terminal cmd->command, search_files query->pattern, glob -> target=files, leading `*` stripped; (5) transform_tool_result lists the folder on read_file "File not found" | hooks doc (installed, O): pre_tool_call `modify` runs before arg validation (model_tools.py:984 vs registry.py:1087) + drill traces | H0-H3 batch: one d1 run made 40+ calls, terminal locked after 2 `cmd=` mistakes. 22/22 unit tests |
| H4 | tool-surface experiment | S3 S13 | not run: superseded by per-call evidence that the failures are tool-call formatting and instruction-following, not tool choice; tools stay reachable (S13) |
| H5 | delegation.max_concurrent_children 2 | S6 | config only (kept) |
| H6 | pantano-harness v0.4: (1) `pre_llm_call` task card repeats the user's exact paths, "no notify", "answer only" and a folder's README index next to the request (installed hook contract: hermes_cli/plugins.py, agent/turn_context.py; context goes to the API copy, not the stored message); (2) the same intent is enforced in `pre_tool_call`: answer-only blocks write_file/patch/skill_manage, no-notify blocks scripts/notify and `hermes send` and adds `--no-notify` to ask_tutor.py, a user-given inbox path is added as `--path`; (3) read_file miss in the tutor inbox says the request is CREATED and gives the exact command; a miss elsewhere includes the folder's README index; (4) ask_tutor.py refuses the skill's example text and prints "tutor answer: none yet"; lessons/README.md names what 0006/0007 hold | S16 (enforce in code, survives approvals off) S10 (deterministic helper scripts) S12 (keep injected text short: card <= 5 lines) + drill traces C2 | 42/42 unit tests; smoke d1 9/9 (the 8B copied the command from the inbox hint). Phase E 15/32 (main 11/20, held-out 4/12) vs C2+HB 14/32: d2 0/4 -> 3/4, right lesson 4/8 -> 6/8, template 0/3 -> 2/2, no-notify 7/8 -> 8/8; request at exact path flat (3/8 -> 2/8); d3 0/4 only on the keyword 'duplicate' (no file written in 8/8 explain-only runs) |

| H7 | pantano-harness v0.5: task card gives the exact ask_tutor.py command for a user-named inbox path; write_file/patch into the inbox without the template is redirected to that command; a final reply that is only tool-call JSON (also truncated, e.g. Pedro's TUI 08:59 `clarify` leak) becomes "Not done: ..." via `transform_llm_output`; lesson 0009 (how you are graded) + MEMORY pointer | S16 S10 S8 (symptom) + E traces + Pedro's TUI paste | 47/47 unit tests; smoke d1 9/9 in 2 calls. h1 no longer held out for v0.5. Phase F 18/32 (best total): main 14/20, held-out 4/12; right lesson 7/8, no-notify 8/8, explain-only clean 8/8; leak marker fired 3x as designed. REGRESSION: request at exact path 1/8 (E 2/8): with the command in the task card the 8B replied WITH the command text (3 of 8 tutor runs) instead of running it -> v0.5.1 |

| H8 | pantano-harness v0.5.1: the ask_tutor.py command removed from the task card (kept in tool results: inbox read miss, blocked inbox write). Finding: the 8B RUNS a command it receives in a tool result but ECHOES a command placed next to the user's message | phase F traces | 47/47 unit tests. Tutor-flow check F2 (d1+h1 x6, 10:01-10:13): request at the user's exact path 6/12 (C2+HB 3/8, E 2/8, F 1/8), template 5/6, no-notify 12/12, full passes 3/12 (first h1 pass ever; one h1 pass falsely says the tutor already answered: the substring check cannot see that). Remaining: 3 leaked calls (shown as Not done), claims of work with no tool call |

| H9 | pantano-harness v0.6 (data questions, Pedro 2026-12-15 "interpret simple data", RAM deals first): read_file of CSV/TSV/JSON/JSONL returns a table summary computed by code (datatable.py: extremes with row + link, counts per group, empty cells) and the datatable.py command for other questions; "nossos dados/localmente" or a named data file puts the file in the task card (a path, not a command: H8) and blocks web tools; R$ amounts and links in the final reply that no tool result or user message contains are flagged "not verified"; leak catcher also for Python quotes and calls after text; made-up "OUT-OF-BAND USER MESSAGE" blocks removed; tool_call Python-quoted args repaired; clarify refused on chat platforms | brief §5.5 (deterministic code belongs in tools/plugins, not instructions), S10 (deterministic helpers), S12/S3 (summary kept short: 0.7-2.8K chars), S8 symptom (leaks; streaming switch still not applied) + Pedro's Discord sessions 2026-12-14/15 | live 19:55 (restart, Discord back in 10 s); 63 tests. R0 -> R1 below. The named-data-file rule was added after seeing R0 round 1 (web use on x2-x4): x1-x4 are no longer a clean hold-out, hence holdout2 |
| H10 | Hermes memory: MEMORY.md RAM line points to data/sheet.csv (current prices) instead of records.jsonl (history), stale stats removed; USER.md gets Pedro's price feedback (R$, BR stores, link, local data first, never convert or invent) | brief §5.6 (bounded memory, frozen per session) | live 19:55 with H9; backups ~/.hermes/backups/memories-20261215T1955 |
| H11 | daily cron job ram-price-daily-sheet: 13.6K-char "build a repo" skill removed; one-command prompt (terminal: bash ~/.hermes/scripts/ram-daily-sheet.sh, reply with its output). The model stays in the loop (Pedro: "the model should at least try to run the scripts"); fetch, sheet and arithmetic are in the script | brief §5.4 (self-contained prompts, pre-run scripts for data collection) | live 19:57; job drill c1: 2/3 before H9 (J0), 2/3 after (R1). First real cron run 2026-12-16 08:00 |
| H12 | pantano-harness v0.6.1 / datatable: change columns say "biggest drop/rise"; rows with no price listed (with the other currency); counts as "N rows (of these, M have a value)"; averages marked "of ALL rows" with the subset command; --where comparisons (COL>N); varied label column + second id for repeated labels | R1 failures (r2, r4, r5 training; x3 seen) | live 20:21; R2 below, with fresh holdout2 written before any run on it |

| H13 | daily post dates stale prices: each line shows when its price was last seen when the latest fetch missed it (history.db), drops listed only for products seen in that fetch, header "Quedas (produtos vistos nesta coleta...)" | accuracy check 2026-12-15: 12 of 58 R$ prices stale, oldest 18/11; "-69% in 24h" spanned weeks | installed 20:22 in ~/.hermes/scripts; output checked by hand |
| H14 | pantano-harness v0.7.0-v0.7.2: (a) one-command jobs: the command runs in the foreground and the final reply is its output word for word (the model still has to make the call); (b) data questions: the plugin maps the question to a datatable.py query (words that match the table's own columns and values) and puts the query's output first in the read_file result; empty cells printed "(EMPTY: no value in the file)", "no row matches" printed; (c) echoed datatable commands and calls to made-up hyphenated tools marked "Not done" | brief §5.5 (deterministic work in tools/plugins); R2: c1 0/3 (model ran the script 3/3, then made up "Command not found", ran it in the background and said "sheet is empty", or wrapped the output in JSON); 0 of 67 data runs ran datatable.py | (a) smoke c1 pass (reply replaced by the real output). (b) placement tried on tuned drills y2/r3: command at the end of the summary -> averaged by hand (3.94, true 3.96); first read blocked with the command -> command echoed as the answer (2/2); query output first -> 2/2 correct. Live 21:12 (v0.7.2) |

| H15 | tutor channel: a drill batch blocks only drill pings/requests (scripts/origin.py reads the calling session's source from state.db; notify, ask_tutor.py and the drill runner use it) | Pedro 2026-12-15 22:00: "the local model tried to reach you earlier but he couldn't". Search of every non-drill session since 12-13: no real attempt; the only ping (00:43) was a drill's, and its request was moved aside by the runner. But during batches every real ping would have been refused and every request hidden | origin.py checked inside a real Hermes run (tool output "oneshot"); guard still blocks unknown callers |
| H16 | other local models (Pedro 22:00: "you are allowed to experiment with other local models"): qwen3.5:4b (mlx, 4.7 GB at 64K), qwen3:4b-instruct-2507 (5.6 GB), granite4:tiny-h (4.7 GB); all 100% GPU at num_ctx 65536 | NEXT.md open item 4 (a 64K-capable tool model that fits) | screen M1 below; Pedro's default model unchanged (drills use hermes -z -m) |
| H17 | Pedro's default model llama3.1:8b -> qwen3.5:4b (Pedro 2026-12-16: "yes, change the defaults to qwen"), switched 08:03 after that day's 08:00 job had finished on llama3.1:8b (ok, 08:02:38). Only ~/.hermes/config.yaml line 84 changed; backup config.yaml.bak-20261216T0803-qwen; reasoning_effort "high" kept (the setting every qwen drill ran with). The gateway re-reads config.yaml every turn (gateway/run_runtime_init.py: fresh, mtime-cached read), so no restart. granite4:tiny-h deleted (Pedro: "Delete it"; 4.2 GB). Rollback: put back `default: "llama3.1:8b"` (or copy line 84 from the backup) | M2-M4 below (qwen3.5:4b 45/63 vs 40/84, p = 0.004; tutor 16/16; 4.6 GB GPU) | check 08:03:33: one-shot without -m recorded sessions.model = qwen3.5:4b in state.db; Ollama /api/ps showed qwen3.5:4b loaded (4.6 GB). From now on drills without -m run qwen3.5:4b; the dashboard labels every run by state.db sessions.model (default history in dashboard.py DEFAULTS for runs without a session row) |
| H18 | Self-hosted Langfuse 4.99.0 (ops/langfuse: Langfuse's compose file unmodified plus an override: 127.0.0.1-only ports, sign-up off, memory caps, ClickHouse low-memory settings; `lf`, `lfq.py`) and the official Hermes plugin `langfuse` 2.1.1 (catalog pin a42a3b2), keys in a marked block of ~/.hermes/.env, capture "sanitized". **On demand**: `lf up` / `lf down` start/stop Langfuse and Docker Desktop and enable/disable the plugin live (no gateway restart). `hermes -z` one-shots and drills run inside the gateway (tag platform:cli), so process env vars never reach the plugin; a drill is found by its session id (exercises/runs/*.json) | Pedro 2026-12-16 ("can we use langfuse to monitor?"); Langfuse self-hosting docs; plugin README | Gate 22:40 (21 data drills, Langfuse up): 16/21 vs 46/63 (p = 1.00); median 70 s vs 47 s (+49%, every drill slower); swap +2.4 GB at peak, so **failed** and Langfuse is on demand. Cause: with Docker running, Ollama's prompt cache reused 0 tokens in 51 requests. With Docker stopped, x1-x4 took 28-39 s (were 61-66). Details in the last section |
| H19 | Hermes's own capabilities versioned. ~/.hermes is a local git repo: the allowlist .gitignore keeps SOUL.md, config.yaml, memories, skills, cron/jobs.json, scripts, plugins and hooks, and secrets stay ignored. Pre-commit secret gate (ops/home-repo/scan_secrets.py, 10 tests, allow.txt). Daily 23:50 launchd snapshot (snapshot.sh, also run before and after each change); the RAM tracker repo is snapshotted too. Baseline e03b4e7 (332 files); plugin install f9fa340 | Pedro 2026-12-16 ("what about hermes own capabilities??"); Hermes docs profile-distributions.md | `hermes doctor` identical before and after (158 lines). Drill prompts unaffected: drill sessions run with cwd /Users/home and no git root, and the system prompt hash was the same before and after |

## Scoreboard (full-success outcomes; scripts/scoreboard.py, outcome lists pinned in exercises/drills/*.json)

All phases re-scored with the same pinned outcome lists (2026-12-15 02:20). n per drill is 3-4:
differences of one run are noise.

| Phase | Harness state | Outcome passes |
|---|---|---|
| B0 | prompt-only (AGENTS.md, lessons, skill v1.2) | 9/15 (d1 0/3, d2 1/3, d3 2/3, d4 3/3, d5 3/3) |
| H0-H3 | + plugin loads, H1 enforcement config, guards, ask_tutor | 9/15 (d1 1/3, d2 0/3, d3 2/3, d4 3/3, d5 3/3) |
| v0.2 | + arg repairs, lockout fix, not-found listing | 6/16 (d1 0/4, d2 0/3, d3 0/3, d4 3/3, d5 3/3); runs after 02:08:33 excluded (AGENTS.md edited mid-batch) |
| C | + plugin v0.3 (tool-as-shell block, string booleans), drill runner v3, AGENTS rule 3 | SUPERSEDED by C2. INCOMPLETE: 2/4 valid runs (d1 0/1, d2 0/1, d3 1/1, d5 1/1). Stopped 03:43: the Mac was asleep from ~02:33 (Deep Idle); runs only progressed in maintenance DarkWakes, and two 'Dark Wake Thermal Emergency' sleeps happened while the 8B ran on the GPU |

| C2 | same as C, rerun with the Mac awake (2026-12-15 08:10-08:27) | 11/20 (d1 0/4, d2 0/4, d3 4/4, d4 3/4, d5 4/4) |
| E | plugin v0.4, H1 true, all 8 drills (08:39-09:09) | 15/32: d1 0/4, d2 3/4, d3 0/4 (keyword only), d4 4/4, d5 4/4, h1 0/4, h2 0/4, h3 4/4 |
| F | plugin v0.5, H1 auto, lesson 0009 (09:37-10:00); final config is v0.5.1 = F minus the card command, checked on d1+h1 in F2 | 18/32: d1 0/4, d2 3/4, d3 3/4, d4 4/4, d5 4/4, h1 0/4, h2 0/4, h3 4/4. Main drills 14/20 = 70% (B0 9/15 = 60%) |
| F2 | plugin v0.5.1 (FINAL), d1 + h1 only, 6 rounds (10:01-10:13) | 3/12: d1 2/6, h1 1/6 |
| D | plugin v0.4, H1 auto (ablation, 09:09-09:35) | 17/32: d1 1/4, d2 2/4, d3 2/4, d4 4/4, d5 4/4, h1 0/4, h2 0/4, h3 4/4 |
| HB | held-out drills h1-h3 (written 08:2x, before any v0.4 result), v0.3 | 3/12 (h1 0/4, h2 0/4, h3 3/4) |

Findings from C2 and HB traces:
- d3 passed 4/4 with tool_use_enforcement on: the "enforcement makes d3 write files" hypothesis is
  not supported by the awake rerun. Earlier d3 failures overlapped the sleep-affected period.
- d1: every failure dropped `--path` (request written as 0001-parse-a-csv.md); one tried notify after
  "NOT allow notify"; one printed tool calls as JSON text (S8 symptom); answers claimed "the tutor has
  responded" when no answer existed.
- d2: guesses a name (0005-memory.md), gets the folder list, picks 0007-know-your-size.md by the word
  "size", and credits the 2,200 fact (from its own memory block) to the wrong file. README index never read.
- h1: writes the request with write_file (no template) instead of ask_tutor.py. h2: finds 0006 but
  answers only the file name, not the [SILENT] rule. Neither is targeted by v0.4; h1/h2 stay held out.

Model comparison (planned in NEXT.md): not possible with installed models. qwen2.5-coder:14b and
qwen2.5-coder-oc have 32K native context (Hermes needs >= 64K) and ~12.6 GB at 64K with the q4_0 KV
cache this Ollama uses (OLLAMA_KV_CACHE_TYPE=q4_0), above a 16 GB Mac's GPU budget;
deepseek-coder-v2:16b-lite has no `tools` capability in Ollama. A new model needs Pedro's choice.

Findings from v0.2 traces:
- d3 wrote its explanation to a file in 3 of 6 runs since H1 (H0-H3: 1/3, v0.2: 2/3; B0: 0/3);
  a fourth v0.2 run ran `head` on the example file. Hypothesis:
  forced `tool_use_enforcement` makes the 8B act on describe-only tasks. Ablation planned (phase D).
- d1: Hermes tools typed into terminal (`skill_view name=...`), string booleans for notify,
  and a background process that resumed the session after grading (drill runner bug, fixed in v3).

Operational incidents: (1) gateway restart at 02:27 coincided with the Mac's idle sleep (1 min);
Discord offline 02:27-02:50, recovered by the reconnect watcher. (2) The Mac stayed in Deep Idle
02:33-08:08; drills crawled through maintenance DarkWakes and the 8B triggered two "Dark Wake Thermal
Emergency" sleeps. Batch stopped at 03:43. Since then: scripts/drill-batch holds `caffeinate -i -s`,
drill.py marks runs the Mac slept through as invalid, scoreboard skips them. Restart at 08:38
(network checked first): Discord back in 7 s.

## Data-reading experiment (2026-12-15 evening; scripts/regrade.py, sheet snapshots in exercises/snapshots)

Drills: drills-data r1-r5 on Pedro's real RAM sheet (answers from scripts/oracles/ram.py), drills-data-holdout
x1-x4 on practice CSV/JSON, drills-jobs c1 (the daily-job prompt with --no-fetch). All pinned before the
first run. Graded on the saved answer text; two grader fixes after the fact, both re-applied to every phase:
x1 accepts "feb" (a correct English answer failed), r5 rejects a US$ price labelled BRL (a wrong answer passed).

| Phase | Harness | Data drills (r + x) | train r1-r5 | held out x1-x4 | web tool used | job c1 |
|---|---|---|---|---|---|---|
| R0 | v0.5.1 (19:27-19:52) | 2/27 | 2/15 | 0/12 | 14 of 27 runs | 2/3 (J0) |
| R1 | v0.6 + H10 + H11 (19:56-20:18) | 13/27 | 6/15 | 7/12 | 0 of 30 | 2/3 |
| R2 | v0.6.1 (20:21-20:57) | 12/27 | 4/15 | 8/12 | 0 of 42 | 0/3 |
| R3 | v0.7.2 (21:14-22:10) | 17/27 (x tuned) | 10/15 | 7/12 | 0 of 60 | 3/3 |

R1 per drill: r1 best 16GB 3/3 (was 0/3), r2 count 0/3, r3 cheapest 32GB 3/3 (0/3), r4 biggest drop 0/3,
r5 no R$ price 0/3, x1 max 3/3 (0/3), x2 cheapest 1TB with link 3/3 (0/3), x3 Jan-Jun average 0/3,
x4 missing month 1/3. Audit of all 16 R1 passes: 15 correct, 1 false pass (fixed above).
Failure modes left after R1: misreads a count from the summary line; answers "biggest drop" with the
cheapest row; borrows another row's price for a product with none (R$ 1270,15 for the NEMIX); for a subset
average copies the all-rows average from the summary instead of running datatable.py (0 of 3 tried).
Tool accuracy: the summary, datatable.py queries and the daily post match the sheet on 18/18 independent checks.
Data accuracy: after the first real fetch (20:20, 52 records), 12 of 58 R$ prices in the sheet were not seen
in that fetch and keep an older price with no date (oldest 18/11, incl. the "-69% in 24h" G.SKILL 64GB and
the cheapest 32GB from 02/12). Amazon refused automated page reads (503), so prices could not be checked
against live pages. The daily post now dates those prices; the sheet itself has no last-seen column
(proposal for Pedro: add one in ram_price_tracker cli.py sheet). Scraper bug: "16GO" parsed as 230400 GB.

R2 (v0.6.1, sheet of 20:20; audited, 16 grader passes -> 13 real): r1 3/3, r2 0/3, r3 0/3, r4 1/3, r5 0/3,
x1 3/3, x2 3/3, x3 0/3, x4 2/3; fresh holdout2 y1-y4 1/12 (y3 1/3); c1 0/3. v0.6.1's wording changes to the
summary did not move the score (12/27 vs 13/27) and did not generalize (1/12 on fresh questions).
Grader fixes from this audit, applied to every phase: r4 must name the product and every R$ amount must be
the current price or the implied previous one ("de 1717,5 para 499,99" had passed); y3 forbids Gleba (an
answer naming two stations passed); c1 forbids the tool's JSON wrapper; y1 counts need their unit ("semana 3"
had matched). Shared grading code: scripts/regrade.py answer_checks (drill.py imports it).
After R2 the y set is tuned (the v0.7 question matcher was tried on its questions); holdout3 z1-z7 was
committed (18763fc, 21:04) before any v0.7 run on it.

R3 (v0.7.2, audited; two false passes found and turned into grader rules for every phase: the plugin's
"Not done" notice satisfied a missing-value check (x4), and an answer with the right count cited wrong rows
(y1); JSON-wrapped replies now fail too). Per set: training r 10/15 (R2 4/15), x 7/12 and y 7/12 (both tuned
by now), fresh holdout3 z 2/21, daily-job c1 3/3 (R2 0/3). The model never ran datatable.py (0 of 60); the
plugin's question->query matcher computed the answer data. On the 7 fresh questions the matcher produced the
right data for 2 (z5, z7): "passaram de" was not read as "more than", "carne" did not match category
"carnes", "preço médio" was not read as an average, a sum without a price word fell back to a listing, and
the label column picked for the grocery file was the date. Even with the right data the 8B named the wrong
product next to the right price (z5, 0/3) or replied with raw JSON (z7, 2/3). Conclusion: the gains are
real on Pedro's own fixed questions (best 16GB, cheapest 32GB, daily job) and do not generalize to new
phrasings with this model; a keyword matcher is not "interpreting data".


M1 (model screen, 22:16-23:23, one round of r, x, y, z and c1 per model, plugin v0.7.2, sheet of 20:20,
Pedro's default untouched: drills run `hermes -z -m <model>`). Audited by hand, passes AND failures.
Grader changes from this audit, applied to every phase (commit 26cf897):
(1) RAM oracle "fits the question": every R$ amount must be the price of a row that fits (or the
threshold, a correct average or sum) and no listed link may be a row that does not fit. Caught: z7 count
right with 3 of 5 listed products over R$ 1.000 (qwen3-2507; also the 8B in R3), r2 quoting a 64GB kit's
R$ 8.999,99 as the top of the 16GB range (qwen3-2507), R0's r2 giving the all-rows average as the 16GB
average, qwen3.5's z5 inventing a R$ 131 gap (true 134,52). The daily post c1 is exempt (--whole-sheet).
(2) y3: Gleba forbidden only in the sentence that names the drop; the bare word had failed two correct
answers (a data table row; "a gasolina mais barata ... Gleba", true). Effect on old rounds: R0 r 2->1,
R3 y 7->8 and z 2->1; others unchanged.

| Model (one round) | r /5 | x /4 | y /4 | z /7 (fresh) | c1 | total /21 | time per run |
|---|---|---|---|---|---|---|---|
| llama3.1:8b (R3, mean of 3 rounds) | 3.3 | 2.3 | 2.7 | 0.3 | 1 | 9.7 | ~50 s |
| qwen3.5:4b | 3 | 4 | 4 | 3 (z2 timed out at 600 s) | 1 | 15 | ~2.4 min, up to 430 s |
| qwen3:4b-instruct-2507 | 4 | 3 | 3 | 3 | 1 | 14 | ~45 s |
| granite4:tiny-h | 0 | 0 | 0 | 0 | 0 | 0 | ~6 s |

granite4:tiny-h never made a valid tool call (it called the tool_search bridge without its arguments,
then gave up). Both qwen models answered from the plugin's answer data (read_file); qwen3.5 also wrote
its own code (execute_code) on 4 questions. Neither ran datatable.py. Wrong answers left: qwen3-2507 a
sum done by hand (300,00, true 302,22), a missing month answered with the previous month's bill, a count
with a 6,10 row as "over 6,20", "no 32GB prices" (24 exist); qwen3.5 a count with 32GB kits as 16GB, an
average over US$ and R$ mixed, a browser call for the biggest drop. One round each: M2 repeats it.


M2-M4 (2026-12-15 23:28 to 2026-12-16 03:10, plugin v0.7.2, sheet of 20:20, Pedro's default untouched).
M2: two more rounds of every set for qwen3-2507 and qwen3.5:4b, the tutor sets for llama3.1:8b.
M3: qwen3.5:9b (9.7B, nvfp4, thinking on), one round of every set. M4: one more round of every set for
llama3.1:8b and qwen3-2507 with the resource sampler on. Audited by hand, passes and failures.
Grader changes from this audit, applied to every phase (all runs regraded):
(1) x4: a value stated for December is forbidden (qwen3-2507 gave November's bill as December's and passed
because a later sentence said December is missing). y1: weeks 1, 4, 5 and any Gleba week are forbidden
(the right count with the wrong rows passed).
(2) The "answer mentions X" checks moved from drill.py into regrade.answer_checks (one implementation),
with accepted equivalents per drill (answer_contains_alt) and no credit for a plugin "Not done" notice.
qwen3.5:9b answered English prompts in Portuguese, correctly ("Não existe.", "2.200 chars", "nomes
duplicados"), and failed English-only words. d3's word "duplicate" (the prompt says "twice") had also
failed correct English paraphrases from every model since B0 ("the same name", "appears twice").
d2 accepts 2.200/2200, d3 the concept (duplicate/twice/same name, EN and PT), d5 "não" and "n't".
(3) r2: a count other than 3 of 16GB items "without a price" is forbidden (qwen3.5:4b: "29 das 32 ...
apenas 6 itens com 16GB estão sem preço").
Effect: 17 FAIL->PASS (all read: correct answers), 1 PASS->FAIL (r2 above). Old tutor phases for llama3.1:8b:
B0 9/15 -> 10/15, E 15/32 -> 17/32, D 17/32 -> 20/32, F 18/32 -> 19/32; data phases unchanged.

All rounds on plugin v0.7.2 (R3 onward), data = r, x, y, z, c1 pooled, Wilson 95% CI; Fisher p vs llama3.1:8b:

| Model | data rounds | r | x | y | z (fresh) | c1 | data pooled | p vs 8B | tutor d | tutor h | median s (hinges) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| qwen3.5:9b | 1 | 5/5 | 4/4 | 4/4 | 2/7 | 1/1 | 16/21 76% (55-89) | 0.027 | 5/5 | 2/3 (h1 timed out) | 134 (121-164) |
| qwen3.5:4b | 3 | 10/15 | 12/12 | 9/12 | 11/21 | 3/3 | 45/63 71% (59-81) | 0.004 | 10/10 | 6/6 | 39 (23-66) |
| qwen3:4b-instruct-2507 | 4 | 18/20 | 14/16 | 12/16 | 9/28 | 4/4 | 57/84 68% (57-77) | 0.012 | 11/15 | 8/9 | 18 (11-67) |
| llama3.1:8b | 4 (R3 x3, M4) | 13/20 | 10/16 | 11/16 | 2/28 | 4/4 | 40/84 48% (37-58) | - | 11/15 | 3/9 | 48 (45-54) |
| granite4:tiny-h | 1 | 0/5 | 0/4 | 0/4 | 0/7 | 0/1 | 0/21 | - | - | - | 5 |

The three qwen models do not differ from each other on the data drills (Fisher p 0.60-0.78).
Audit notes. qwen3.5:9b: no false pass; real failures z2 (alcatra, true: carne moída R$ 105,60), z3 ("7"
with 5 listed), z6 (no average), z7 (a US$ 33,99 row as R$ and kits over R$ 1.000), z4 (strict rule: right
that the price is missing, then offered soap and alcatra prices "to estimate"). qwen3.5:4b: one false pass
(r2, now caught); quality notes with the asked value right: a Chinese word in a Portuguese answer, a second
NEMIX row invented, contradictory side notes. llama3.1:8b M4: d5 said a missing file exists and gave a
made-up first line; h1 asked the user to run the command. qwen3-2507 M4: d2 left out the lesson name.

Resources (scripts/resmon.py, 1 s samples 00:51-08:40, no sudo; joined to runs by time window; 110 runs):
| Model | CPU cores busy | GPU busy | model in GPU memory | Mac memory in use, peak | input / output tokens |
|---|---|---|---|---|---|
| qwen3.5:9b | 0.11 | 98% | 8.9 GB | 14.9 GB | 28,404 / 235 |
| qwen3.5:4b | 0.24 | 100% | 4.6 GB | 13.1 GB | 10,540 / 340 |
| qwen3:4b-2507 | 0.09 | 99% | 5.3 GB | 11.9 GB | 1,691 / 118 |
| llama3.1:8b | 0.06 | 98% | 6.9 GB | 14.2 GB | 8,160 / 77 |
(medians per answer). Every model keeps the GPU busy for the whole answer (it drops to 0 only for the 1-2 s
Hermes spends between model calls); the CPU is nearly idle. Memory is the limit: the Mac (16 GB, Pedro's
apps open) peaked at 15.1 GB with the 9b. Swap grew from 3 GB to 12.5 GB over the night as models were
swapped in and out; it is shared state, not attributable to one model. Power needs sudo (powermetrics).

## 2026-12-16: pass^k and the literature digest

pass^k (tau-bench, ICLR 2025): the chance that k tries all succeed, estimated as the mean over drills of
C(c,k)/C(n,k) for c passes in n runs. Harness v0.7.2 data drills (21), same runs as the dashboard's model
figure (runs from 20261215T211521, sets r x y z c, timeouts count as failures):

| Model | runs per drill | pass@1 | pass^2 | pass^3 | drills passed in every run | never passed |
|---|---|---|---|---|---|---|
| qwen3.5:4b | 3 | 0.71 | 0.59 | 0.52 | 11/21 | 2/21 |
| qwen3:4b-2507 | 4 | 0.68 | 0.62 | 0.58 | 12/21 | 5/21 |
| llama3.1:8b | 4 | 0.48 | 0.36 | 0.30 | 6/21 | 7/21 |
| qwen3.5:9b | 1 | 0.76 | - | - | 16/21 | 5/21 |

The model with the best pass rate is not the most consistent (qwen3-2507 pass^3 0.58 vs 0.52 for
qwen3.5:4b); on 21 drills that gap is within noise.

Literature digest: research/harness-literature.md (41 works; venues checked in DBLP via Semantic Scholar,
OpenReview, the ACL Anthology and the ICLR proceedings; the 2026 harness-optimization papers are preprints and
marked so). Working log: ~/dev/research/sessions/agent-harness-improvement.md. LinkedIn draft (EN + PT-BR):
posts/linkedin-harness-research.md; every project number in it is in this ledger.

Daily job reference (resmon, 1 s samples): the 16 Dec 08:00 run, the last on llama3.1:8b, took 151 s.
During it the GPU was 99% busy (median), model memory on the GPU was 7.7 GB (max 8.4), and Mac memory
peaked at 14.7 GB of 16. Idle just before it: 0% GPU, 0.5 GB GPU memory, 9.2 GB in use. The first runs on
qwen3.5:4b (17-18 Dec) compare against this; the drills predict about 4.6 GB of GPU memory.

## 2026-12-16 night: Langfuse gate and Ollama's prompt cache

**Setup.** The gate (plan B6) was one round of the 21 data drills (sets r, x, y, z, c1) on the default model,
qwen3.5:4b without `-m`, with Langfuse up, from 22:40 to 23:17. Resources were sampled once a second in
exercises/resources/resmon-20261216T224013.csv.

| Same 21 drills, qwen3.5:4b, v0.7.2 | Runs | Passed (raw grader) | Median s | Quartiles s |
|---|---|---|---|---|
| Before (15-16 Dec) | 63 | 46 | 47 | 26-67 |
| Langfuse up | 21 | 16 (Fisher p = 1.00) | 70 | 66-93 |

- **Swap:** 6.0 GB used at the start, 8.4 GB at peak (+2.4 GB) and 6.6 GB at the end. The lowest free-memory level was 13%.
- **Verdict:** latency (+49%) and swap failed, so Langfuse runs on demand (ops/langfuse/README.md).

**Why.** Ollama's server.log records every prefix-cache decision (prefix_cache.go "cache hit/miss" lines):
- **Before:**
  - The first request of a drill matched about 13.1k tokens, the system prompt; 26 of 63 first requests were hits.
  - Later requests in a run were hits 77 times out of 100.
- **Langfuse up:** none of 51 requests reused anything, not even the second call of a turn. Every call re-read 13-22k tokens at about 465 tokens/s.
- **Docker stopped** (23:25, plugin still enabled):
  - Two identical one-shots took 32 s, then 2 s: 13,077 tokens were reused.
  - x1-x4 took 28-39 s. They took 61-66 s with Langfuse up and 18-34 s before.
  - Within-turn calls reused about 13.4k tokens.
  - Across drills, only one restored a cached prefix (8,192 tokens). So cross-drill reuse was weaker than before.
- **The plugin is not the cause:** it only reads requests in pre_api_request, and the system prompt hash was identical across all drills both nights.
- **Mechanism:** qwen3.5:4b is a hybrid model served by Ollama's MLX runner. Reusing a prefix needs a saved state at that position: the log reports "matched" (the common prefix) separately from "cached" (what was restored). The cache therefore depends on memory headroom.
- **Not tested, an inference:** the 16 Dec afternoon Discord chat had no Docker running, but its prompts reached 40-57k tokens.
  - It reused nothing: 0 hits in 44 requests after the 16:18 model load, although 10.3 GiB was free at that load.
  - This would explain most of the 86-minute DDR5 turn: each call re-read the whole conversation, about 100-150 s.
  - Free memory at model load alone does not predict hits.

Also learned: `hermes -z` one-shots and drills do not run in their own process. They run inside the gateway
(tui_gateway websocket), tagged platform:cli in Langfuse.

## 2026-12-17: no-plugin baseline (N0)

qwen3.5:4b with pantano-harness disabled live (everything else as now), 2 rounds of all 29 drills,
00:40-02:41, Docker off. Compared with the same model on v0.7.2 (all its rounds):

| Drills | No plugin | v0.7.2 | Fisher p |
|---|---|---|---|
| Data (r x y z c) | 23/42 (55%) | 65/88 (74%) | 0.044 |
| Tutor (d h) | 12/16 (75%), d1 timeout counted as a fail | 16/16 | 0.10 |

- Data by set, no plugin: r 2/10, x 7/8, y 5/8, z 8/14, c 1/2. The RAM sheet drills (r) drive the gap; the
  fixed-file sets are close.
- The d1 timeout (600 s, round 1) is missing from the dashboard. Its traceback went to the batch's stdout,
  not rounds.log, so the dashboard shows d 8/9.
- Median data answer without the plugin: 78.5 s, against 39 s on v0.7.2.
