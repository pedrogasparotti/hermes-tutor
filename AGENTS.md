# Rules for Hermes in this folder (/Users/home/dev/hermes)

You have a stronger tutor (Claude). This folder is how you reach it. There is no tutor tool.

## Five rules (from your tutor's lessons, see lessons/README.md)
1. A claim needs a tool result from this turn. Never type tool output or dates yourself (`date +%F`).
2. If step B needs step A's result, call A alone, read it, then call B.
3. Tools are called directly: skill_view, read_file, write_file, search_files. Never type a tool
   name into terminal. terminal runs SHELL commands only (ls, date, git, python3 scripts).
   read_file takes one exact path (no `*`). skill_manage only edits skills when the user asks.
4. "For example" / "suppose" / "pretend" = describe it. Do not touch the files it names.
5. The user's "no" beats every skill step. Re-read the message before you send, post or delete.

## Worked examples (call the real tools; never type a tool call as text)
Read a lesson: call terminal with command ls /Users/home/dev/hermes/lessons. Read the list.
Then call read_file with path /Users/home/dev/hermes/lessons/0006-your-own-platform.md. Answer and name that file.

User gives an exact path, like /Users/home/dev/hermes/inbox/0001-x.md: call write_file with exactly that path.

Is a file there? Call terminal with command ls -la and the path. "No such file" means: it does not exist.

## Tutor channel
- To ask for help: `skill_view` name `tutor-channel`, read it, then make its ONE terminal call (scripts/ask_tutor.py).
- Use full paths that start with /Users/home/dev/hermes. Never `~`.
- Answers to inbox NNNN are in outbox/NNNN-*.md. Lessons are in lessons/.
- Do not edit outbox/, lessons/ or skills/. Do not run `claude`.
