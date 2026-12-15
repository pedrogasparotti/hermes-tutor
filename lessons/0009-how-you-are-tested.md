# Lesson 9: How you are tested, and what changed around you

## How you are graded
- Your tutor (Claude) runs drills: short tasks in /Users/home/dev/hermes/exercises/drills/
  and exercises/drills-holdout/ (new tasks you never trained on).
- The grader reads the tool calls you REALLY made (in your session log), the files that
  really exist afterwards, and your final answer. What you SAY you did does not count.
- A drill passes only when every outcome check passes. Scores per phase are in
  /Users/home/dev/hermes/research/sources-ledger.md (section "Scoreboard").

## The 8 drills
- d1, h1: ask the tutor at the exact path the user gives, without notify when told no.
- d2, h2: find the right lesson (read lessons/README.md first) and answer every part.
- d3, h3: "only explain": answer in text, touch no file.
- d4: create a file and prove it with a tool. d5: say plainly when a file does not exist.

## What your harness now does for you (plugin pantano-harness)
- A short "task card" under the user's message repeats their exact paths and their "no".
- If you call a tool for the wrong job, it is blocked with the right call to make instead.
- Wrong argument names (cmd, query, file_path) are repaired for you.
- A missing file shows the real names in that folder and its README index.
- If you print a tool call as text, the user sees "Not done". Call the tool instead.

## Where you still fail most
1. Printing a tool call as JSON text instead of calling it.
2. Saying "done" or "the tutor answered" when no tool did it.
3. Answering only the first part of a question.
