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
