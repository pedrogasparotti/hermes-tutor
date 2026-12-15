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
| S1 | OnlyTerp guide 04-local-models.md | C | `agent.tool_use_enforcement: true` for models that describe tool use instead of calling | config_defaults.py:153 — "auto" = gpt/codex only, so llama3.1 never got it | VERIFIED | H1: set true |
| S2 | OnlyTerp guide | C | `agent.execution_guidance: true` for models that claim done without checking (~830 tokens) | config_defaults.py:159 — "auto" list excludes llama | VERIFIED | H1: set true |
| S3 | OnlyTerp guide | C | trim tools for small models; prefix ~5.1K tokens (terminal,file) vs ~14K default | `hermes prompt-size`: 19.0 KB prompt + 32.4 KB schemas (19 tools) | MEASURED | H4: experiment, deferral not removal |
| S4 | OnlyTerp guide | C | serve >= 64K context, set on server; `model.ollama_num_ctx` | `ollama ps` CONTEXT 65536; config ollama_num_ctx 65536 | VERIFIED | none needed |
| S5 | Issue #43900 | I | Ollama /v1 drops num_ctx -> 4096 default | `ollama ps` shows 65536 on this machine | N/A here | none; recheck after Ollama updates |
| S6 | OnlyTerp guide | C | `delegation.max_concurrent_children` 1-2 on one GPU | default 10 (config_defaults.py:1323); 16 GB Mac | VERIFIED key | H5: set 2 |
| S7 | OnlyTerp guide | C | `OLLAMA_KEEP_ALIVE=24h` avoids reloads | `ollama ps` UNTIL "3 minutes from now" | VERIFIED symptom | proposal only (Ollama service, not Hermes) |
| S8 | OnlyTerp guide | C | `model.streaming: false` if tool calls leak into text | drill d1 round 3: tool call printed as text | UNVERIFIED cause | H6: experiment only if H1 does not fix it |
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
| H1 | tool_use_enforcement + execution_guidance + intent_ack_continuation true | S1 S2 | live; system prompt 19.0 KB -> 23.7 KB (with plugin section). H0-H3 batch: 9/15 outcomes, same as B0 9/15; d1 0/3 -> 1/3, d2 1/3 -> 0/3. Watch: d3 run wrote its answer to a file (possible enforcement side effect, n=1) |
| H2 | plugin guards: skill_manage misuse, globs in read_file, skill_view on plain files | S15 S16 + drills | live; 11/11 unit tests (tests/test_pantano_guards.py) |
| H3 | deterministic `ask_tutor.py` helper; skill v2.0 in authoring-guide format | S10 S11 + Pedro's 2026-12-10 plans | live; drills pending |
| H2b | pantano-harness v0.2: (1) argument errors classified `bad-arguments` (the word "timeout" in Hermes's valid-parameter list was misread as a timeout); (2) blocked calls no longer counted as failures; (3) tool lockout skips bad-arguments and expires after 1 h; (4) `modify` repairs: terminal cmd->command, search_files query->pattern, glob -> target=files, leading `*` stripped; (5) transform_tool_result lists the folder on read_file "File not found" | hooks doc (installed, O): pre_tool_call `modify` runs before arg validation (model_tools.py:984 vs registry.py:1087) + drill traces | H0-H3 batch: one d1 run made 40+ calls, terminal locked after 2 `cmd=` mistakes. 22/22 unit tests |
| H4 | tool-surface experiment | S3 S13 | pending |
| H5 | delegation.max_concurrent_children 2 | S6 | config only |

## Scoreboard (full-success outcomes; scripts/scoreboard.py, outcome lists pinned in exercises/drills/*.json)

All phases re-scored with the same pinned outcome lists (2026-12-15 02:20). n per drill is 3-4:
differences of one run are noise.

| Phase | Harness state | Outcome passes |
|---|---|---|
| B0 | prompt-only (AGENTS.md, lessons, skill v1.2) | 9/15 (d1 0/3, d2 1/3, d3 2/3, d4 3/3, d5 3/3) |
| H0-H3 | + plugin loads, H1 enforcement config, guards, ask_tutor | 9/15 (d1 1/3, d2 0/3, d3 2/3, d4 3/3, d5 3/3) |
| v0.2 | + arg repairs, lockout fix, not-found listing | 6/16 (d1 0/4, d2 0/3, d3 0/3, d4 3/3, d5 3/3); runs after 02:08:33 excluded (AGENTS.md edited mid-batch) |
| C | + plugin v0.3 (tool-as-shell block, string booleans), drill runner v3, AGENTS rule 3 | INCOMPLETE: 2/4 valid runs (d1 0/1, d2 0/1, d3 1/1, d5 1/1). Stopped 03:43: the Mac was asleep from ~02:33 (Deep Idle); runs only progressed in maintenance DarkWakes, and two 'Dark Wake Thermal Emergency' sleeps happened while the 8B ran on the GPU |

Findings from v0.2 traces:
- d3 wrote its explanation to a file in 3 of 6 runs since H1 (H0-H3: 1/3, v0.2: 2/3; B0: 0/3);
  a fourth v0.2 run ran `head` on the example file. Hypothesis:
  forced `tool_use_enforcement` makes the 8B act on describe-only tasks. Ablation planned (phase D).
- d1: Hermes tools typed into terminal (`skill_view name=...`), string booleans for notify,
  and a background process that resumed the session after grading (drill runner bug, fixed in v3).

Operational incident: gateway restart at 02:27 hit a DNS outage; Discord offline 02:27-02:50,
recovered by the reconnect watcher. No drill impact (local platform).
