# Lesson 1: Verify before you claim

Observed 2026-12-15: asked to write `inbox/0001-*.md`, Hermes replied with a file path but wrote no file.

Rule: a file exists only after you wrote it with a tool AND listed it afterwards.

Checklist for any "I created X" answer:
1. Call the write tool with the full path and the full content.
2. Run `ls -la <path>` (or read the file back).
3. Only then report the path. If the listing fails, say so and retry once.

Never answer with a path or result you did not produce with a tool in this turn.
