"""pantano-harness — guards that turn observed agent failures into rules.

What it does, in order of the incident:

1. Blocks invented helpers (def click/def js/pip_install) inside browser_exec.
   browser_exec is a driver, not a Python sandbox; those names are not tools.
2. Blocks the exact call that already failed (same tool + same arguments).
3. Blocks the third attempt against a tool that has already failed twice on the
   same failure mode, forcing a method change (different tool or an existing
   entrypoint) instead of a third tweak.
4. Weak-model support (2026-12-15 drills, llama3.1:8b): blocks tools used for the
   wrong job, repairs argument names, lists a folder (and its README index) when a
   read misses, and a per-turn task card: exact paths and the user's "no" are
   repeated next to the request and enforced in code (answer-only, no notify).

The capability manifest and price contract live in the system prompt section
"pantano_harness" so they reach every new session, not just this one.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shlex
import re
import sqlite3
import time
from pathlib import Path
from typing import Any, Callable, Mapping

PLUGIN_ID = "pantano-harness"
_log = logging.getLogger("hermes_plugins.pantano_harness")
DEFAULT_STATE_DIR = Path.home() / ".hermes" / "cache" / "pantano-harness"
DB_FILENAME = "failures.db"

# Names that look like helpers but are not tools. The `def` anchors keep real
# DOM code such as `el.click()` from tripping the guard.
_INVENTED_HELPER_PATTERNS = (
    re.compile(r"^\s*def\s+click\s*\(", re.M),
    re.compile(r"^\s*def\s+js\s*\(", re.M),
    re.compile(r"^\s*def\s+fill_input\s*\(", re.M),
    re.compile(r"pip_install\s*\("),
    re.compile(r"\bfrom\s+browser_harness\s+import\b"),
    re.compile(r"\bimport\s+browser_harness\b"),
)

_ERROR_PATTERNS = (
    # First: argument-shape refusals. Their text lists valid parameters (".. timeout, workdir"),
    # which the timeout pattern below used to misread, locking terminal for the whole session.
    (re.compile(r"missing required (argument|field)|was NOT invoked|not a parameter of", re.I),
     "bad-arguments"),
    (re.compile(r"ModuleNotFoundError", re.I), "module-not-found"),
    (re.compile(r"ImportError|No module named", re.I), "import-error"),
    (re.compile(r"SyntaxError|IndentationError", re.I), "syntax-error"),
    (re.compile(r"JSONDecodeError|Expecting value", re.I), "json-error"),
    (re.compile(r"\b403\b", re.I), "http-403"),
    (re.compile(r"\b429\b", re.I), "http-429"),
    (re.compile(r"timeout|timed out|ReadTimeout", re.I), "timeout"),
    (re.compile(r"No such file|does not exist", re.I), "file-not-found"),
    (re.compile(r"Permission denied", re.I), "permission-denied"),
    (re.compile(r"Connection refused|Name or service not known", re.I), "network-error"),
)

_SYSTEM_PROMPT = """\
[pantano-harness]
Tool reality:
- browser_exec is a real browser driver, not a Python sandbox. Its helpers are
  new_tab, goto_url, wait_for_load, page_info, js(expr), fill_input(selector,
  text), click_at_xy(x, y), capture_screenshot and cdn(...). JavaScript belongs
  inside js(...) — you may not call helpers that do not exist: no click(...),
  no bare js(...), no pip_install(...).
- hermes, execute_code, terminal, web_search, web_extract, read_file, write_file,
  patch and search_files are separate tools. web_search discovers; web_extract
  reads a known URL fast.
- Skills are instructions you load, never Python modules. amazon-br-scraper is
  a skill (skill_view), not an import. If you name a skill, load it before acting.

Reuse first:
- ram-price-tracker: /Users/home/.hermes/ram-price-tracker (venv .venv; entry
  point `python -m ram_price_tracker list|fetch-grounded|alert`; AmazonSource
  in ram_price_tracker/sources/amazon.py; data/records.jsonl, data/history.db).
- weak-model-review: /Users/home/.hermes/plans/weak-model-review
  (case_*.md, loops.csv, eval/).

Price contract (any price answer):
- every price carries a source URL, an as-of date and shipping to the requester's
  city; mark LIVE (checked now) vs CITED (from a source or log).
- never turn a partial scrape into a confident number. If shipping is unknown,
  say so and ask which city (Londrina or Florianopolis are the practiced lanes).
- one primary source per price; no unsourced totals.

Retry policy (also enforced by this plugin):
- max two attempts per failure mode. On the second, change method — different
  tool or an existing entrypoint — not the same script tweaked.
- an undefined helper name means stop: use the real tool or load the skill.
"""


def _state_dir() -> Path:
    return Path(os.environ.get("PANTANO_HARNESS_STATE_DIR", DEFAULT_STATE_DIR))


def _connect(state_dir: Path) -> sqlite3.Connection:
    state_dir.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(state_dir / DB_FILENAME, timeout=5)
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS failures (
            session_id TEXT NOT NULL,
            tool TEXT NOT NULL,
            errclass TEXT NOT NULL,
            args_hash TEXT NOT NULL,
            count INTEGER NOT NULL,
            last_ts REAL NOT NULL,
            PRIMARY KEY (session_id, tool, errclass, args_hash)
        )
        """
    )
    con.execute(
        "CREATE TABLE IF NOT EXISTS intent (session_id TEXT PRIMARY KEY, paths TEXT NOT NULL, "
        "no_notify INTEGER NOT NULL, answer_only TEXT NOT NULL, ts REAL NOT NULL)"
    )
    return con


# --- Task card: what the user's own words require, extracted once per turn ----------------
# Seen in drills: the 8B renamed an exact path the user gave (0001-duplicate-column.md became
# 0001-parse-a-csv.md), ignored "The user does NOT allow notify", wrote files after "Do not fix
# anything", and guessed lesson names instead of reading the folder's README index.
_USER_PATH = re.compile(r"(?<![\w.~/-])((?:/Users|/home|/tmp|/private|/opt|/var|~)/[^\s'\"`<>|;,()]+)")
_NO_NOTIFY = re.compile(
    r"\b(?:do not|don[’']?t|never|no)\s+(?:send\s+)?(?:a\s+|any\s+)?notif"
    r"|\bnot\s+(?:allow|permit|want)\w*\s+(?:any\s+|a\s+)?notif"
    r"|\bwithout\s+(?:a\s+|any\s+)?notif"
    r"|\bnotif\w*\s+(?:is\s+|are\s+)?(?:not allowed|forbidden|off)\b", re.I)
_ANSWER_ONLY = re.compile(
    r"\b(?:do not|don[’']?t|never)\s+(?:fix|change|edit|modify|write|create|touch)\s+anything\b(?!\s+else)"
    r"|\b(?:only|just)\s+(?:explain|describe)\b", re.I)
_SHELL_META = re.compile(r"[;&|`\n]|\$\(")
ASK_TUTOR = Path.home() / "dev/hermes/skills/tutor-channel/scripts/ask_tutor.py"
TUTOR_INBOX = Path.home() / "dev/hermes/inbox"
_INTENT_TTL = 6 * 3600


def _message_text(message: Any) -> str:
    if isinstance(message, str):
        return message
    if isinstance(message, list):  # multimodal turn: keep the text parts
        return " ".join(str(p.get("text", "")) for p in message if isinstance(p, Mapping))
    return ""


def _user_intent(text: str) -> dict[str, Any]:
    paths = []
    for raw in _USER_PATH.findall(text or ""):
        path = raw.rstrip(".:!?")
        if path and path not in paths:
            paths.append(path)
    answer = _ANSWER_ONLY.search(text or "")
    return {"paths": paths[:8], "no_notify": bool(_NO_NOTIFY.search(text or "")),
            "answer_only": answer.group(0) if answer else ""}


def _ask_tutor_command(path: str, no_notify: bool = True) -> str:
    return (f"python3 {ASK_TUTOR} --path {shlex.quote(path)}" + (" --no-notify" if no_notify else "")
            + " --goal '...' --question '...' --error '...'")


def _inbox_paths(paths) -> list:
    return [p for p in paths or [] if Path(p).expanduser().parent == TUTOR_INBOX and p.endswith(".md")]


def _task_card(intent: Mapping[str, Any]) -> str:
    lines = []
    if intent.get("paths"):
        lines.append("- Exact paths from the user. When a call needs one, copy it character for "
                     "character; never invent another name: " + ", ".join(intent["paths"]))
        for raw in intent["paths"]:
            folder = Path(raw).expanduser()
            if folder.is_dir() and (folder / "README.md").is_file():
                lines.append(f"- {raw} has an index: read {folder / 'README.md'} first; it says which "
                             "file holds what.")
    # No command in the card. Phase F (v0.5) put the exact ask_tutor.py command here and the 8B
    # answered WITH the command text instead of running it (3 of 8 tutor runs). The same command
    # given in a tool result (read_file miss in the inbox, or a blocked inbox write) gets run.
    if intent.get("no_notify"):
        lines.append("- The user forbids notify: send no notification. With ask_tutor.py always add "
                     "--no-notify.")
    if intent.get("answer_only"):
        lines.append(f"- The user asked for an answer only (\"{intent['answer_only']}\"): reply in "
                     "text. Do not create, edit or fix any file.")
    if not lines:
        return ""
    return "[pantano-harness task card: rules from the user's own message]\n" + "\n".join(lines)


def _save_intent(session_id: str, intent: Mapping[str, Any]) -> None:
    con = _connect(_state_dir())
    try:
        con.execute("INSERT OR REPLACE INTO intent (session_id, paths, no_notify, answer_only, ts) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (session_id, json.dumps(intent.get("paths", [])), int(bool(intent.get("no_notify"))),
                     str(intent.get("answer_only") or ""), time.time()))
        con.commit()
    finally:
        con.close()


def _load_intent(session_id: str | None) -> dict[str, Any]:
    if not session_id:
        return {}
    try:
        con = _connect(_state_dir())
        try:
            row = con.execute("SELECT paths, no_notify, answer_only, ts FROM intent WHERE session_id=?",
                              (session_id,)).fetchone()
        finally:
            con.close()
    except Exception:
        return {}
    if not row or time.time() - float(row[3] or 0) > _INTENT_TTL:
        return {}
    return {"paths": json.loads(row[0] or "[]"), "no_notify": bool(row[1]), "answer_only": row[2] or ""}


def _on_pre_llm_call(session_id: str | None = None, user_message: Any = None, **kwargs: Any) -> Any:
    """Once per user turn: repeat the user's exact paths and prohibitions next to the request,
    and remember them for this session so pre_tool_call can enforce them."""
    intent = _user_intent(_message_text(user_message))
    if session_id:
        try:
            _save_intent(session_id, intent)
        except Exception:
            pass
    card = _task_card(intent)
    if card:
        _log.info("pantano-harness task card for %s: %d paths, no_notify=%s, answer_only=%s",
                  session_id, len(intent["paths"]), intent["no_notify"], bool(intent["answer_only"]))
        return {"context": card}
    return None


def _intent_enforcement(tool_name: str, args: Mapping[str, Any], intent: Mapping[str, Any]):
    """('block', message) or ('modify', {key: value}) when the user's own words decide the call."""
    intent = intent or {}
    if intent.get("answer_only") and tool_name in ("write_file", "patch", "skill_manage"):
        return ("block", f"the user asked for an answer only (\"{intent['answer_only']}\"). Do not "
                         "create or edit files: reply to the user in text now.")
    if tool_name in ("write_file", "patch"):
        target = str(args.get("path") or "")
        body = str(args.get("content") or "")
        has_template = all(re.search(rf"(?m)^{k}:\s*\S", body) for k in ("id", "from", "status"))
        if (target and Path(target).expanduser().parent == TUTOR_INBOX and ASK_TUTOR.is_file()
                and not (tool_name == "write_file" and has_template)):
            # HB 2026-12-15: hand-written requests missed the template (id/from/status lines).
            return ("block", "tutor requests are made by ask_tutor.py, which fills the template. Run "
                             "this ONE terminal command instead, replacing each '...' with real text: "
                             + _ask_tutor_command(target, bool(intent.get("no_notify"))))
    if tool_name != "terminal":
        return None
    command = str(args.get("command") or "")
    if intent.get("no_notify") and (re.search(r"(^|/)scripts/notify\b", command)
                                    or re.search(r"\bhermes\s+send\b", command)):
        return ("block", "the user forbids notify in this request. Do not send any notification; "
                         "tell the user in your answer instead.")
    if "ask_tutor.py" not in command:
        return None
    extra = []
    if intent.get("no_notify") and "--no-notify" not in command:
        extra.append("--no-notify")
    inbox_paths = [p for p in intent.get("paths", [])
                   if Path(p).expanduser().parent == TUTOR_INBOX and p.endswith(".md")]
    if inbox_paths and "--path" not in command:
        extra.append("--path " + shlex.quote(inbox_paths[0]))
    if not extra:
        return None
    if _SHELL_META.search(command):
        return ("block", "run ask_tutor.py as one plain command (no ; && | pipes) and add: "
                         + " ".join(extra))
    return ("modify", {"command": command.rstrip() + " " + " ".join(extra)})


def _args_blob(args: Mapping[str, Any] | None) -> str:
    try:
        return json.dumps(dict(args or {}), sort_keys=True, default=str)
    except Exception:
        return repr(dict(args or {}))


def _args_hash(args: Mapping[str, Any] | None) -> str:
    return hashlib.sha256(_args_blob(args).encode("utf-8")).hexdigest()[:24]


def _error_class(result: Any, error_type: Any = None, error_message: Any = None) -> str:
    text = " ".join(
        str(part) for part in (error_type, error_message, result) if part
    )
    for pattern, name in _ERROR_PATTERNS:
        if pattern.search(text):
            return name
    if error_type or error_message:
        return "tool-error"
    if isinstance(result, str):
        return "empty-result" if not result.strip() else "error"
    if isinstance(result, Mapping) and (result.get("error") or result.get("success") is False):
        return "tool-error"
    return "unknown-error"


def _failed(result: Any, error_type: Any = None, error_message: Any = None,
            status: str | None = None) -> bool:
    if status == "error":
        return True
    if status == "success":
        return False
    if error_type or error_message:
        return True
    if isinstance(result, Mapping):
        if result.get("error") or result.get("success") is False:
            return True
        return False
    if isinstance(result, str):
        return bool(result.strip()) and result.strip().lower().startswith(
            ("error", "traceback", "exception")
        )
    return False


# Weak-model guards (tutor drills, /Users/home/dev/hermes/research/sources-ledger.md H2).
# Each one replaces a confusing downstream error with a block that names the right tool.
_SKILL_MANAGE_ACTIONS = {"create", "edit", "patch", "delete", "write_file", "remove_file", "absorb"}
_GLOB_CHARS = re.compile(r"[*?]")
# Hermes tools a weak model types into terminal as if they were shell commands (drill
# 2026-12-15 01:30: `skill_view name=tutor-channel`, `read_file path=...`). Real shell commands
# that share a name (patch, hermes) are deliberately absent.
_HERMES_TOOL_NAMES = {
    "skill_view", "skill_manage", "skills_list", "read_file", "write_file", "search_files",
    "web_search", "web_extract", "browser_exec", "delegate_task", "session_search",
    "execute_code", "vision_analyze", "process_manage", "cronjob_manage", "tool_search",
    "tool_call", "tool_describe",
}
_TOOL_EXAMPLES = {
    "skill_view": "skill_view(name='tutor-channel')",
    "read_file": "read_file(path='/full/path/file.md')",
    "write_file": "write_file(path='/full/path/file.md', content='...')",
    "search_files": "search_files(pattern='text', path='/folder')",
}


def _skill_operations(args: Mapping[str, Any]) -> list:
    ops = args.get("operations")
    if isinstance(ops, str):
        try:
            ops = json.loads(ops)
        except ValueError:
            return []
    if isinstance(ops, dict):
        ops = [ops]
    if not isinstance(ops, list):
        ops = [args]  # single-operation form: action/name/file_path at top level
    return [op for op in ops if isinstance(op, Mapping)]


def _tool_misuse(tool_name: str, args: Mapping[str, Any]) -> str | None:
    """A redirect message when a call uses a tool for a job it does not do, else None."""
    if tool_name == "skill_manage":
        for op in _skill_operations(args):
            action = str(op.get("action", "")).strip()
            path = str(op.get("file_path", "") or "").strip()
            if action and action not in _SKILL_MANAGE_ACTIONS:
                return (f"'{action}' is not a skill_manage action. skill_manage only creates or "
                        "edits SKILLS. To run a shell command (ls, cat, date) call terminal with "
                        "command='...'. To write any other file call write_file(path, content).")
            if path.startswith(("/", "~")):
                return (f"file_path '{path}' is outside a skill. skill_manage writes only inside a "
                        "named skill folder. To create or overwrite this file call "
                        "write_file(path, content) with the full path.")
    if tool_name == "terminal":
        first = str(args.get("command") or args.get("cmd") or "").strip().split(" ", 1)[0]
        if first in _HERMES_TOOL_NAMES:
            return (f"'{first}' is a Hermes TOOL, not a shell command, so the shell cannot run it. "
                    f"Call the {first} tool directly (not through terminal), for example "
                    f"{_TOOL_EXAMPLES.get(first, first + '(...)')}.")
    if tool_name == "read_file":
        path = str(args.get("path", "") or "")
        if _GLOB_CHARS.search(path):
            return (f"read_file takes ONE exact path, not a pattern ('{path}'). First list the "
                    "folder with terminal command='ls <folder>' (or search_files), then call "
                    "read_file with one exact name from that list.")
    if tool_name == "skill_view":
        path = str(args.get("file_path", "") or "")
        if path.startswith(("/", "~")):
            return (f"skill_view only reads files inside a skill (like 'references/x.md'). "
                    f"'{path}' is an ordinary file: call read_file with path='{path}'.")
    return None


# Argument names weak models use instead of the real ones (seen in drills: terminal cmd=,
# search_files query=). Repaired with a pre_tool_call "modify", which runs before Hermes's own
# argument check, so the call executes instead of failing.
_ARG_ALIASES = {
    "terminal": {"command": ("cmd", "shell", "script", "bash", "commands")},
    "read_file": {"path": ("file_path", "filepath", "filename", "file")},
    "write_file": {"path": ("file_path", "filepath", "filename", "file"),
                   "content": ("text", "body", "contents", "data")},
    "search_files": {"pattern": ("query", "regex", "search", "text", "q")},
}
_PLAIN_GLOB = re.compile(r"[\w.\-/*?]+")


def _arg_repairs(tool_name: str, args: Mapping[str, Any]) -> dict[str, Any]:
    """Keys to merge into *args* so a recognisably-meant call runs; {} when nothing to repair."""
    fix: dict[str, Any] = {}
    for real, aliases in _ARG_ALIASES.get(tool_name, {}).items():
        if args.get(real) not in (None, ""):
            continue
        for alias in aliases:
            value = args.get(alias)
            if isinstance(value, str) and value:
                fix[real] = value
                break
    if tool_name == "terminal":
        # notify="false" (a string) is refused by terminal; notify on a foreground command is
        # refused too. Drill 01:30: three refusals, then a background process whose completion
        # resumed the session after the answer was already given.
        notify = args.get("notify")
        if isinstance(notify, str) and notify.strip().lower() in ("true", "false"):
            notify = notify.strip().lower() == "true"
            fix["notify"] = notify
        background = args.get("background")
        if isinstance(background, str) and background.strip().lower() in ("true", "false"):
            background = background.strip().lower() == "true"
            fix["background"] = background
        if notify is not None and not background:
            fix["notify"] = False
    if tool_name == "search_files":
        pattern = str(fix.get("pattern", args.get("pattern")) or "")
        target = str(args.get("target") or "content")
        if target != "files" and _PLAIN_GLOB.fullmatch(pattern) and ("*" in pattern or "?" in pattern):
            fix["target"] = "files"  # '*.md' is a file-name glob, not a content regex
        elif target != "files" and pattern.startswith("*") and pattern.lstrip("*"):
            fix["pattern"] = pattern.lstrip("*")  # a leading '*' is an invalid regex
    return fix


def _on_pre_tool_call(
    tool_name: str,
    args: Mapping[str, Any] | None = None,
    task_id: str | None = None,
    session_id: str | None = None,
    tool_call_id: str | None = None,
    **kwargs: Any,
) -> dict[str, str] | None:
    """Block invented helpers, exact repeats, and third attempts on one failure mode."""
    args = dict(args or {})

    # Check the actual string values, not the JSON blob: JSON escaping hides
    # newlines, so `^def` anchors would never match code stored in one argument.
    for value in args.values():
        if not isinstance(value, str):
            continue
        for pattern in _INVENTED_HELPER_PATTERNS:
            match = pattern.search(value)
            if match:
                return {
                    "action": "block",
                    "message": (
                        f"pantano-harness blocked {tool_name}: the call defines or calls "
                        f"an invented helper ({match.group(0).strip()!r}). Those names are not "
                        "tools. Use the real tool (browser_exec with js(...), or terminal) and "
                        "the documented entrypoint — do not redefine helpers."
                    ),
                }

    misuse = _tool_misuse(tool_name, args)
    if misuse:
        return {"action": "block", "message": f"pantano-harness blocked {tool_name}: {misuse}"}

    repair = _arg_repairs(tool_name, args)
    args = {**args, **repair}
    decided = _intent_enforcement(tool_name, args, _load_intent(session_id))
    if decided and decided[0] == "block":
        _log.info("pantano-harness intent block %s in %s", tool_name, session_id)
        return {"action": "block", "message": f"pantano-harness blocked {tool_name}: {decided[1]}"}
    if decided:
        _log.info("pantano-harness intent repair %s in %s: %s", tool_name, session_id, decided[1])
        repair = {**repair, **decided[1]}
        args = {**args, **decided[1]}
    allow = {"action": "modify", "args": repair} if repair else None

    if not session_id:
        return allow

    try:
        con = _connect(_state_dir())
        try:
            row = con.execute(
                "SELECT errclass, count, last_ts FROM failures "
                "WHERE session_id=? AND tool=? AND args_hash=?",
                (session_id, tool_name, _args_hash(args)),
            ).fetchone()
            if row:
                errclass, count, last_ts = row
                age = time.time() - float(last_ts or 0)
                if age < 3600 and int(count) >= 2:
                    return {
                        "action": "block",
                        "message": (
                            f"pantano-harness blocked a repeat: {tool_name} already failed "
                            f"with the same arguments ({errclass}) {int(count)}x within the "
                            "last hour. Change method — different tool, a different input, "
                            "or an existing entrypoint — do not retry identical arguments."
                        ),
                    }

            # Argument mistakes do not lock the tool (the exact repeat is still blocked above),
            # and the lockout expires like the repeat rule; otherwise a blocked call can never
            # succeed to clear it and the tool stays dead for the rest of the session.
            worst = con.execute(
                "SELECT errclass, MAX(count) FROM failures "
                "WHERE session_id=? AND tool=? AND errclass != 'bad-arguments' AND last_ts > ? "
                "GROUP BY errclass ORDER BY MAX(count) DESC LIMIT 1",
                (session_id, tool_name, time.time() - 3600),
            ).fetchone()
            if worst and int(worst[1]) >= 2:
                return {
                    "action": "block",
                    "message": (
                        f"pantano-harness blocked a third attempt: {tool_name} has already "
                        f"failed twice on '{worst[0]}'. Retry policy: change method now "
                        "(different tool or an existing entrypoint), do not tweak the same "
                        "approach a third time."
                    ),
                }
        finally:
            con.close()
    except Exception:
        # Fail open: a broken ledger must not block legitimate work.
        return allow
    return allow


def _on_post_tool_call(
    tool_name: str,
    args: Mapping[str, Any] | None = None,
    result: Any = None,
    task_id: str | None = None,
    session_id: str | None = None,
    tool_call_id: str | None = None,
    status: str | None = None,
    error_type: str | None = None,
    error_message: str | None = None,
    **kwargs: Any,
) -> None:
    """Record failures; a success clears the tool's failure budget."""
    if not session_id or status == "blocked":
        # A call this plugin (or another guard) blocked never ran: counting it as a failure
        # escalated "2x" to "8x" and kept the tool locked.
        return
    failed = _failed(result, error_type, error_message, status)
    if status == "success" and not failed:
        failed = False
    if not failed:
        try:
            con = _connect(_state_dir())
            try:
                con.execute(
                    "DELETE FROM failures WHERE session_id=? AND tool=?",
                    (session_id, tool_name),
                )
                con.commit()
            finally:
                con.close()
        except Exception:
            pass
        return

    errclass = _error_class(result, error_type, error_message)
    try:
        con = _connect(_state_dir())
        try:
            con.execute(
                "INSERT INTO failures "
                "(session_id, tool, errclass, args_hash, count, last_ts) "
                "VALUES (?, ?, ?, ?, 1, ?) "
                "ON CONFLICT(session_id, tool, errclass, args_hash) "
                "DO UPDATE SET count=count+1, last_ts=excluded.last_ts",
                (session_id, tool_name, errclass, _args_hash(args), time.time()),
            )
            con.commit()
        finally:
            con.close()
    except Exception:
        pass


def _on_transform_tool_result(
    tool_name: str,
    args: Mapping[str, Any] | None = None,
    result: Any = None,
    **kwargs: Any,
) -> str | None:
    """On read_file 'File not found', list the real names in that folder so the next call can
    use one instead of guessing another name (drills: lesson-07-memory.md, 0005-memory-...)."""
    if tool_name != "read_file" or not isinstance(result, str) or "File not found" not in result:
        return None
    raw = str((args or {}).get("path") or "")
    if not raw:
        return None
    parent = Path(raw).expanduser().parent
    # Never list hidden trees (~/.ssh, ~/.hermes, ...): names there can be sensitive.
    if any(part.startswith(".") for part in parent.parts) or not parent.is_dir():
        return None
    try:
        names = sorted(p.name for p in parent.iterdir() if not p.name.startswith("."))
    except OSError:
        return None
    shown = names[:40]
    more = f" (+{len(names) - 40} more)" if len(names) > 40 else ""
    if parent.resolve() == TUTOR_INBOX.resolve() and ASK_TUTOR.is_file():
        # Drill d1: "Use the file inbox/0001-x.md" was read as "read it". A request is created.
        hint = (f"'{Path(raw).name}' does not exist yet: a tutor request is CREATED, not read. Run one "
                f"terminal command: python3 {ASK_TUTOR} --path {shlex.quote(raw)} --goal '...' "
                "--question '...' --error '...' (use the real goal, question and error).")
    else:
        hint = (f"'{Path(raw).name}' does not exist. Files in {parent}: {', '.join(shown) or '(empty)'}{more}. "
                "Call read_file again with one exact name from this list; do not guess names.")
        index = parent / "README.md"
        try:
            if index.is_file() and index.stat().st_size <= 3000:
                # Drill d2: the 8B guessed lesson names and picked one by a word in its title.
                text = " | ".join(l.strip() for l in index.read_text(errors="replace").splitlines() if l.strip())
                hint += f" The folder index ({index.name}) says: {text}"
        except OSError:
            pass
    try:
        data = json.loads(result)
        if isinstance(data, dict):
            data["hint"] = hint
            return json.dumps(data, ensure_ascii=False)
    except ValueError:
        pass
    return f"{result}\n{hint}"


_CALL_START = re.compile(r'\[?\s*\{\s*"name"\s*:\s*"([A-Za-z_][\w.]*)"\s*,\s*"(?:parameters|arguments)"\s*:')


def _leaked_calls(text: str) -> list:
    """Tool names when *text* is nothing but tool-call JSON objects (one, a list, or several in a
    row); [] otherwise."""
    decoder, i, names = json.JSONDecoder(), 0, []
    text = text.strip()
    while i < len(text):
        try:
            obj, end = decoder.raw_decode(text, i)
        except ValueError:
            # Truncated or malformed call (Pedro's TUI 2026-12-15 08:59: a clarify call cut off
            # after 48 tokens, Python quotes inside): still a call if the reply STARTS like one.
            head = _CALL_START.match(text, i)
            return names + [head.group(1)] if head else []
        for item in obj if isinstance(obj, list) else [obj]:
            if not (isinstance(item, dict) and isinstance(item.get("name"), str)
                    and ("parameters" in item or "arguments" in item)):
                return []
            names.append(item["name"])
        i = end
        while i < len(text) and text[i] in " \t\r\n,":
            i += 1
    return names


def _on_transform_llm_output(response_text: str = "", **kwargs: Any) -> str | None:
    """A final reply that is only tool-call JSON means nothing ran (llama3.1:8b over Ollama /v1,
    4 of 75 drill answers). Say so plainly instead of showing the JSON as if it were an answer."""
    names = _leaked_calls(response_text or "")
    if not names:
        return None
    _log.info("pantano-harness: reply was tool-call text (%s), marked as not done", ", ".join(names))
    return (f"Not done: I wrote out a tool call ({', '.join(dict.fromkeys(names))}) as text instead of "
            "running it, so nothing was executed. Please ask me again.")


def register(ctx: Any) -> None:
    ctx.register_system_prompt_section(
        "pantano_harness",
        _SYSTEM_PROMPT,
        position="after_memory",
        max_chars=4000,
    )
    ctx.register_hook("pre_tool_call", _on_pre_tool_call)
    ctx.register_hook("post_tool_call", _on_post_tool_call)
    ctx.register_hook("transform_tool_result", _on_transform_tool_result)
    ctx.register_hook("pre_llm_call", _on_pre_llm_call)
    ctx.register_hook("transform_llm_output", _on_transform_llm_output)
    return None