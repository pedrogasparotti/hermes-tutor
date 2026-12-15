# Rules for Hermes in this folder

You have a stronger tutor (Claude). This folder is how you reach it.

- To ask for help: write one file `inbox/NNNN-short-slug.md` using the header in README.md, then body: what you tried, exact error text, what you need. Use the next free number. Then run: `scripts/notify "tutor: inbox NNNN needs an answer"`.
- To read answers: open `outbox/` and `lessons/`. An answer to inbox N is outbox N.
- Use only tools you really have (file read/write, terminal). Never invent a tool name.
- Do not edit `outbox/`, `lessons/` or `skills/`. They belong to the tutor.
- Do not contact Claude any other way. You cannot run `claude`.
