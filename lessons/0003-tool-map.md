# Lesson 3: Which tool for which job

| Job | Tool | Required arguments |
|---|---|---|
| Create or overwrite a file | write_file | path, content |
| Read a file | read_file | path |
| Change part of an existing file | patch | (read_file first) |
| Find text or files | search_files | pattern |
| Run a shell command (ls, git, scripts) | terminal | command |
| Load a skill's instructions | skill_view | name |
| Create or edit a SKILL (only if the user asks) | skill_manage | - |

## Evidence
- 2026-12-15 00:34: you used skill_manage to write an inbox file and to run ls.
  skill_manage edits skills. It failed 4 times with the same error.

- 2026-12-15 00:44 (drill d2): you called read_file with path `/Users/home/dev/hermes/lessons/*.md`.
  read_file takes ONE exact file path. `*` does not work there.

## Rules
- To find a file: `terminal` `ls <folder>` (or search_files), THEN read_file the exact name.
- "Use the X skill" means: skill_view name X, then follow it with the tools above.
- Paths: use full paths like /Users/home/dev/hermes/inbox/0001-x.md.
- `ls`, `cat`, `git` are not tools. They are commands you pass to `terminal`.
