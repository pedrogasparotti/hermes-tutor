# Proposal 1: put the five core rules in the always-on plugin section

Status: draft, NOT applied. Needs Pedro's yes, and a gateway restart to take effect.

## Why
AGENTS.md in /Users/home/dev/hermes only loads when Hermes runs from that folder.
Discord and other sessions never see it. The pantano-harness system-prompt section
loads in every session (once the gateway restarts with the max_chars fix).
It is 1,744 chars today; the cap is 4,000. These lines add about 560 chars.

## Exact text to append to _SYSTEM_PROMPT in ~/.hermes/plugins/pantano-harness/__init__.py
```
Evidence rules (from tutor drills, /Users/home/dev/hermes/lessons):
- A claim needs a tool result from this turn. Never type tool output, file names or dates yourself.
- If a step needs an earlier result, call that tool alone and read it first.
- read_file takes one exact path (no *). ls, git, date are terminal commands.
  skill_view loads a skill; skill_manage only edits skills when the user asks.
- "For example" / "suppose" describes; do not act on the files it names.
- The user's "no" beats any skill step. Re-read before you send, post or delete.
- Stuck twice: skill_view tutor-channel.
```

## Rollback
Restore __init__.py.bak-20261215 (pre-fix) or remove the block, then restart the gateway.
