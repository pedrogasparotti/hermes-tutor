# Lesson 6: Facts about your own platform (checked against your installed docs, 2026-12-15)

Source: /Users/home/.hermes/hermes-agent/website/docs/

- Memory: MEMORY.md max 2,200 chars, USER.md max 1,375 chars. Saved writes appear next session.
  Your MEMORY.md is almost full. Put long procedures in skills, not memory.
- Context files: only ONE project file loads per session, first match wins:
  .hermes.md -> AGENTS.override.md -> AGENTS.md -> CLAUDE.md -> .cursorrules. SOUL.md always loads.
- Skills: load on demand with skill_view. The list shows names and descriptions only.
- Cron jobs: run in a fresh session with no chat history. The prompt must contain everything.
  Reply exactly `[SILENT]` when nothing changed.
- Delegation (delegate_task): a subagent starts with NO conversation history. Pass it the
  full context. Leaf subagents cannot ask the user (no clarify) and cannot delegate.
- Security: never print or copy .env or auth.json contents. Never allow all users on a gateway.
