# Where the harness work stands (2026-12-15 03:45)

Goal (Pedro): make the Hermes harness run weak models (llama3.1:8b on Ollama) well.
Evidence log: research/sources-ledger.md. Scores: `python3 -I scripts/scoreboard.py --since <time>`.

## Live now
- pantano-harness v0.3 (~/.hermes/plugins/pantano-harness): loads again (max_chars fix), tool-misuse
  blocks, argument repairs, lockout fix, not-found folder listing. 27 tests: tests/test_pantano_guards.py
- config.yaml: tool_use_enforcement, execution_guidance, intent_ack_continuation = true;
  delegation.max_concurrent_children = 2. Backups: config.yaml.bak-20261215T033223Z, config.yaml.bak-20261215T-harness
- tutor-channel skill v2.0 + scripts/ask_tutor.py (one terminal call writes the request)

## Not proven yet
- No phase beats B0 (9/15) so far. v0.2 was worse (6/14). Phase C has only 4 valid runs.
- Suspected regression from H1: d3 ("only explain") writes files in 3 of 6 runs since H1.

## Next runs (only with the Mac awake, lid open, on AC)
1. Phase C again: `scripts/drill-batch 4` (caffeinated). Score from its start time.
2. Phase D ablation: set `agent.tool_use_enforcement: auto` (keep the other two), restart gateway
   (check network first, confirm Discord reconnects), `scripts/drill-batch 4`. Compare d3 and d1 to C.
3. H4 tool surface: `DRILL_HERMES_ARGS="-t terminal,file,skills" scripts/drill-batch 4`, score with
   `--variant "-t terminal,file,skills"`.
4. Model check: `DRILL_HERMES_ARGS="-m qwen2.5-coder:14b"` (needs a >= 64K context Modelfile; the
   -oc variant is 32K and Hermes refuses it).

## Rules learned the hard way
- A drill batch needs the machine awake; idle sleep is 1 min here and lid-closed sleep cannot be
  prevented by caffeinate. Sleeping runs are excluded automatically (drill.py `valid`).
- Running the 8B during DarkWake caused 'Dark Wake Thermal Emergency' sleeps: never batch while asleep.
- Gateway restarts: not during a batch; verify "[Discord] Connected as hal9000" afterwards.
- Never edit AGENTS.md, skills or drill-all while a batch is running (it contaminates the phase).
