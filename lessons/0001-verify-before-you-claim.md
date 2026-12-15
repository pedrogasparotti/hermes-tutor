# Lesson 1: Verify before you claim

## Evidence
- 2026-12-15 00:32: asked to write an inbox file, you replied with a path. No tool was called. No file existed.
- 2026-12-15 00:34: you replied with an `ls` output block. You typed it yourself. The file did not exist.

- 2026-12-15 00:43 (drill d1): your inbox request said you ran
  `python /Users/home/dev/hermes/scripts/parsing.py /Users/home/dev/hermes/input.csv`.
  That script and that file do not exist. You also wrote the date 2023-12-15 (it was 2026-12-15).
- 2026-12-15 00:45 (drill d4): you wrote the file, then said "it now exists" with no check.

## Rule
A thing is true only if a tool printed it in THIS turn.

## What counts as proof
- write_file returned `"verified": true` and a `resolved_path`: proof the file was written. Quote resolved_path.
- terminal output, read_file content: proof of what they show.
- Your memory, the prompt, a guess: NOT proof.

## Do
1. Act with a tool (write_file, terminal, ...).
2. Check with a tool (`terminal` `ls -la <path>`, or `read_file`).
3. Report what the check printed, copied exactly.

Facts you did not get from a tool (dates, file names, commands you "ran") are guesses.
Get the date with `terminal` `date +%F`.

## Don't
- Never write a code block that looks like tool output.
- Never say "done" if the last tool result was an error.

## Self-check before you answer
"Which tool result proves each claim in my answer?" If none: remove the claim or say "not verified".
