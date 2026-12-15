---
name: tutor-channel
description: "Ask the Claude tutor for help after 2 failed tries, or read tutor answers and lessons; one terminal command writes the request."
version: 2.0.0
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
- A tool failed twice in the same way.
- You are unsure, and a wrong guess is costly.
- The user asks you to ask the tutor, or to read tutor answers or lessons.

## Quick reference
- Ask: ONE `terminal` call to `scripts/ask_tutor.py` (below). It picks the number, date and template, writes the file and checks it.
- Answers: /Users/home/dev/hermes/outbox/  Lessons: /Users/home/dev/hermes/lessons/
- There is no tutor tool. Do not use skill_manage here.

## Procedure
1. Call `terminal` with this command (replace the text in quotes; keep the flags):
   ```
   python3 /Users/home/dev/hermes/skills/tutor-channel/scripts/ask_tutor.py --goal "what you want to do" --question "your one question" --error "the exact error text"
   ```
   - The user named an exact file? Add `--path /Users/home/dev/hermes/inbox/0001-name.md`
   - The user said no to notify? Add `--no-notify`
   - You really called tools before? Add `--tried "tool + arguments"`. Otherwise leave it out.
   - Inside a value use single quotes, never double quotes: `--error "duplicate column name: 'price'"`
2. Read the output. Reply with the `written:` line and the `notify:` line, copied exactly.

To read an answer: `terminal` `ls /Users/home/dev/hermes/outbox`, then `read_file` one exact name from that list.

## Pitfalls
- Do not write the request with write_file or skill_manage. Use the script.
- Do not guess the error or what you tried. Copy real text or leave the flag out.
- `refused:` in the output means nothing was written. Fix the flag it names and run once more.

## Verification
The output line `written: /Users/home/dev/hermes/inbox/NNNN-....md` is the proof. No `written:` line = no request.
