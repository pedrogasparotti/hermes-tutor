---
name: tutor-channel
description: "Use when stuck, unsure, or after a failure; ask your Claude tutor via ~/dev/hermes."
version: 1.0.0
author: Claude (tutor)
license: MIT
platforms: [macos]
metadata:
  hermes:
    tags: [Tutor, Escalation, Learning]
    related_skills: [context-discovery, weak-model-review]
---

# Tutor channel

## When to Use
- You failed the same way twice, or a tool keeps erroring.
- You are unsure of a fact, plan or fix and a wrong guess is costly.
- You were told to check for lessons or feedback.

## Where
Folder: `~/dev/hermes`. Read `README.md` and `AGENTS.md` there first.

## Ask
1. List `~/dev/hermes/inbox/` and pick the next free number NNNN.
2. Write `~/dev/hermes/inbox/NNNN-slug.md` with header (id, from: hermes, to: claude, status: open, date), then: Goal, What I tried, Exact error, Question.
3. Run: `~/dev/hermes/scripts/notify "tutor: inbox NNNN needs an answer"`.
4. Tell the user the request is waiting. Do not wait in a loop; the tutor answers when the user opens a session.

## Learn
- Answers: `~/dev/hermes/outbox/NNNN-*.md`.
- Standing lessons: `~/dev/hermes/lessons/*.md`. Skim titles at the start of a hard task.

## Rules
- After writing an inbox file, run `ls -la` on it and read it back. Report the path only if it exists.
- Only real tools. Never invent tool names to reach the tutor.
- Quote errors verbatim. Do not summarise them.
- Never put secrets or tokens in an inbox file.
