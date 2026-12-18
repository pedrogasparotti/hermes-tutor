## Rules learned
- Never edit AGENTS.md, lessons, skills, drill files or the runner while a batch is running.
- Plugin changes need `hermes gateway restart`: check the network first, never during a batch or a
  chat, confirm "[Discord] Connected as hal9000". (Config edits do not: the gateway rereads config.yaml.)
- Audit passes as well as failures: every audit so far found false passes (right number, wrong rows or
  a wrong extra claim) and false failures (English-only words, number formats). Grader rules apply to
  every phase; record the before/after in the ledger.
- `hermes -z` one-shots and drills run INSIDE the gateway (tag platform:cli). Env vars set for the client
  never reach plugins, and a running gateway keeps its dependency environment, so a new plugin dependency
  needs `hermes gateway restart`. Enabling or disabling a plugin is live.
- Before reading latency, check Ollama's prompt cache (server.log prefix_cache lines). The same drills ran
  1.8x slower when the cache was being dropped.
