# Lesson 2: One step at a time when steps depend on each other

## Evidence
- 2026-12-15 00:39: you called skill_view AND four other tools in the same batch.
  You guessed the other four before you had read the skill. All four were wrong
  (you touched /tmp/data.csv instead of writing the inbox file).

## Rule
If step B needs the result of step A, call A alone, read its result, then call B.

## Typical chains that must be sequential
- skill_view  ->  read the steps  ->  do the steps
- ls (find free number)  ->  write_file with that number
- write_file  ->  ls -la to verify
- read_file  ->  patch

## Parallel is fine only for independent reads
Example: read_file A and read_file B, when neither depends on the other.
