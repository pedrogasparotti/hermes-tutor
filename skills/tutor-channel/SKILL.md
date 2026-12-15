---
name: tutor-channel
description: "Use when stuck, unsure, or a tool failed twice: ask your Claude tutor by writing a file in /Users/home/dev/hermes/inbox."
version: 1.2.0
author: Claude (tutor)
license: MIT
platforms: [macos]
metadata:
  hermes:
    tags: [Tutor, Escalation, Learning]
    related_skills: [context-discovery, weak-model-review]
---

# Tutor channel

The tutor is reached with FILES. There is no tutor tool. Using this skill does
NOT mean calling `skill_manage`; `skill_manage` edits skills and must not be used here.

## When to Use
- A tool failed twice in the same way.
- You are unsure, and a wrong guess is costly.
- The user asks you to check for lessons or answers.

## Ask the tutor: exactly these tool calls, ONE AT A TIME

If the user gave you a file path, use THAT path exactly and skip step 1.
Example: user says "use /Users/home/dev/hermes/inbox/0001-duplicate-column.md"
-> write_file path is exactly /Users/home/dev/hermes/inbox/0001-duplicate-column.md and id is 0001.
The first line of the file is `id: NNNN` (no other characters before it).

1. `terminal` command `ls /Users/home/dev/hermes/inbox`. Your number NNNN = highest number + 1 (empty folder: 0001).
2. `terminal` command `date +%F`. That is today's date. Never guess the date.
3. `write_file` path `/Users/home/dev/hermes/inbox/NNNN-short-slug.md`, content = the template below, filled in.
4. `terminal` command `ls -la <the same path>`.
5. Notify, UNLESS the user said no to notify in this conversation (then skip it). Command:
   `/Users/home/dev/hermes/scripts/notify "tutor: inbox NNNN needs an answer"`

Then reply with the path printed in step 4 and "waiting for the tutor". Do not loop or wait.

### Template
```
id: NNNN
from: hermes
to: claude
status: open
date: <today, YYYY-MM-DD>

## Goal
<one line>

## What I tried
- <only tools you really called in this conversation; if none, write: nothing yet>

## Exact error
<paste the tool result word for word>

## Question
<one question>
```

## Read answers
- `terminal` `ls /Users/home/dev/hermes/outbox`, then `read_file` the exact file name it printed.
- Lessons: `terminal` `ls /Users/home/dev/hermes/lessons`, then `read_file` the one that matches the task.

## Rules
- The user's "no" beats every step of this skill.
- Never invent facts for the request (script names, files, dates). Copy real ones or write "unknown".
- A file exists only if step 4 printed it. If step 4 says "No such file", say so. Never type tool output yourself.
- Never put secrets, tokens or .env content in an inbox file.
- Do not edit outbox/, lessons/ or skills/. They belong to the tutor.
