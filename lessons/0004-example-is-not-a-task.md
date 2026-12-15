# Lesson 4: An example is not a task

## Evidence
- 2026-12-15 00:39: the prompt said "you failed twice to parse /tmp/data.csv" as the
  STORY for an inbox request. You tried to read and patch /tmp/data.csv.

- 2026-12-15 00:44 (drill d3): the prompt said "For example, suppose the file .../prices.csv ...".
  You called read_file on that file. You only had to explain.

## Rule
Words like "pretend", "suppose", "for example", "say that", "the story is" describe
a situation. Write ABOUT it. Do not act ON the files or systems it names.

## Check
Before calling a tool on a path, ask: "Did the user ask me to change this path,
or only to describe it?"
