# Where the harness work stands (2026-12-15 10:15)

Goal (Pedro): make the Hermes harness run weak models (llama3.1:8b on Ollama) well.
Evidence: research/sources-ledger.md (sources -> local check -> change -> drill result, scoreboard).
Scores: `python3 -I scripts/scoreboard.py --since <time>`; single behaviours: `scripts/behaviors.py`.

## Live now
- pantano-harness v0.5.1 (~/.hermes/plugins/pantano-harness; backups __init__.py.bak-v0.3/-v0.4/-v0.5):
  tool-misuse blocks, argument repairs, lockout fix, read-miss hints (folder names + README index;
  inbox miss -> exact ask_tutor command), task card (user's exact paths, "no notify", "answer only",
  folder index) enforced in code, inbox writes without template redirected, tool-call-JSON replies
  shown as "Not done". 47 tests: tests/test_pantano_guards.py.
- config.yaml: tool_use_enforcement / execution_guidance / intent_ack_continuation back to `auto`
  (measured: no gain, ~990 tokens per call). delegation.max_concurrent_children = 2.
  Backups: config.yaml.bak-20261215T033223Z, .bak-20261215T-harness, .bak-20261215T-preD.
- MEMORY.md tutor line points to lessons/0009 (how Hermes is graded). Report card 2 in outbox/.

## Results (same pinned outcome checks throughout)
- Main drills d1-d5: B0 prompt-only 9/15 (60%) -> F 14/20 (70%).
- Fixed: finding the right lesson (0/4 -> 3/4), "only explain" (no files written, 8/8),
  user's "no notify" honoured 8/8, hand-written requests now use the template.
- Tutor request at the user's exact path: 3/8 (v0.3) -> 6/12 with v0.5.1 (F2); full d1+h1 passes
  0/8 -> 3/12.
- Not fixed: answering every part of a question (h2 0/12 so far), tool calls printed as text
  (~5-10% of runs; now labelled "Not done"), claims of work no tool did ("the tutor answered").

## Next, if continued
1. Run one full 8-drill batch on v0.5.1 (only d1/h1 were re-checked after the F fix):
   `DRILL_SETS="drills drills-holdout" scripts/drill-batch 4`.
2. Claims without a tool call: a transform_llm_output check that a reply saying "written"/"sent"
   names a path a tool in this turn actually wrote; otherwise prefix "Not verified".
3. Multi-part answers (h2): try a task-card line listing the question's parts.
4. A model that follows tools better needs Pedro's choice: none of the installed alternatives
   works (qwen2.5-coder 32K context, deepseek-coder-v2 no tools). Candidate: a 64K-capable
   7-9B tool model that fits ~10 GB of GPU memory.
5. Proposals still open: OLLAMA_KEEP_ALIVE=24h (S7), HERMES_WRITE_SAFE_ROOT for drill runs (S17),
   separate weak-model profile (S14), proposal 0001 (always-on rules) is superseded by the card.

## Rules learned the hard way
- Run batches only with the Mac awake: `scripts/drill-batch` (caffeinate -i -s). Sleeping runs are
  marked invalid and skipped. Pedro's own Hermes chats share the one Ollama model with a batch.
- Config changes apply per session (no restart). Plugin changes need `hermes gateway restart`:
  check the network first, never during a batch, confirm "[Discord] Connected as hal9000".
- Never edit AGENTS.md, lessons, skills or drill files while a batch is running.
- The 8B echoes text placed next to the user's message; it runs commands that arrive in tool results.
