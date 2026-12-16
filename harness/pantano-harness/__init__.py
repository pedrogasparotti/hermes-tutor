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
5. Data questions (v0.6, 2026-12-15, Pedro's RAM deals): a read of a CSV/TSV/JSON/JSONL file
   comes back with a summary computed by code (extremes with their rows and links, counts per
   group, empty cells) and the datatable.py command for other questions; "our data/localmente"
   names the local file in the task card and blocks web tools; R$ amounts and links in the final
   reply that no tool result or user message contains are flagged as unverified. Leaked tool
   calls are also caught in Python quotes and after text, made-up "OUT-OF-BAND USER MESSAGE"
   blocks are removed, tool_call's Python-quoted 'calls' are repaired, and clarify is refused
   on chat platforms (its buttons expire after a minute: ask in the reply instead).

The capability manifest and price contract live in the system prompt section
"pantano_harness" so they reach every new session, not just this one.
"""

from __future__ import annotations

import ast
import hashlib
import importlib.util
import json
import logging
import os
import shlex
import re
import sqlite3
import threading
import time
from collections import OrderedDict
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
  in ram_price_tracker/sources/amazon.py). Current prices: data/sheet.csv (one
  row per product, price_brl, url, 24h/7d/30d change): read it for any RAM
  price question. data/records.jsonl and data/history.db are history (repeats).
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
    con.execute("CREATE TABLE IF NOT EXISTS intent_extra (session_id TEXT PRIMARY KEY, "
                "data TEXT NOT NULL, ts REAL NOT NULL)")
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

# --- Data questions (v0.6) ------------------------------------------------------------------
# Pedro 2026-12-14/15 (Discord): asked for the best 16GB deal "localmente nos nossos dados";
# the 8B searched the web, made up an R$ price and store URLs; the next day it read the history
# log and named a deal that was not the cheapest, without the link.
_HERE = Path(__file__).resolve().parent
DATATABLE = _HERE / "datatable.py"
DATASETS_FILE = _HERE / "datasets.json"
_DEFAULT_DATASETS = [{
    "path": str(Path.home() / ".hermes/ram-price-tracker/data/sheet.csv"),
    "about": "RAM prices, one row per product: latest price_brl (R$), url, 24h/7d/30d change",
    "keywords": ["ram", "memória", "memoria", "ddr4", "ddr5"]}]
_LOCAL_DATA = re.compile(
    r"\blocalmente\b|\bdados\s+locais\b|\bnoss[oa]s?\s+(?:dados|planilha|base)\b|\bna\s+planilha\b"
    r"|\bour\s+(?:own\s+)?(?:data|sheet|spreadsheet)\b|\blocal\s+data\b|\blocally\b|\bdados\s+de\s+scrap", re.I)
_DATA_QUESTION = re.compile(
    r"pre[cç]o|price|deal|barat|caro|custa|\bcost|oferta|R\$|quant[oa]s|how many|m[eé]dia|average"
    r"|queda|drop|subiu|planilha|dados|\bdata\b", re.I)
_WEB_TOOLS = ("web_search", "web_extract", "browser_exec")
_DATA_SUFFIXES = {".csv", ".tsv", ".json", ".jsonl"}
_CHAT_PLATFORMS = {"discord", "telegram", "slack", "whatsapp", "signal", "matrix", "mattermost"}
_datatable_module: Any = None


def _datatable() -> Any:
    """datatable.py next to this file, loaded once; None if it is missing or broken."""
    global _datatable_module
    if _datatable_module is None and DATATABLE.is_file():
        try:
            spec = importlib.util.spec_from_file_location("pantano_datatable", DATATABLE)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            _datatable_module = module
        except Exception:
            _log.warning("pantano-harness: datatable.py failed to load", exc_info=True)
            return None
    return _datatable_module


def _datasets() -> list:
    try:
        data = json.loads(DATASETS_FILE.read_text())
        return [d for d in data if isinstance(d, dict) and d.get("path")]
    except (OSError, ValueError):
        return _DEFAULT_DATASETS


def _matching_datasets(text: str) -> list:
    """Registered local datasets this message is about: a keyword hit plus either the user's
    'our data / localmente' or a data-question word (price, how many, average, ...)."""
    if not text or not (_LOCAL_DATA.search(text) or _DATA_QUESTION.search(text)):
        return []
    hits = []
    for d in _datasets():
        if any(re.search(rf"(?<!\w){re.escape(k)}(?!\w)", text, re.I) for k in d.get("keywords", [])):
            if Path(d["path"]).expanduser().is_file():
                hits.append(d)
    return hits


# --- Evidence: what tool results and the user said this conversation, for the final check -----
_EVIDENCE: "OrderedDict[str, dict]" = OrderedDict()
_EVIDENCE_LOCK = threading.Lock()
_EVIDENCE_CHARS = 400_000
_PLATFORMS: dict = {}


def _evidence(session_id: str | None) -> dict | None:
    if not session_id:
        return None
    with _EVIDENCE_LOCK:
        entry = _EVIDENCE.get(session_id)
        if entry is None:
            entry = _EVIDENCE[session_id] = {"text": [], "chars": 0, "cards": set(), "question": "",
                                             "relay": None}
            while len(_EVIDENCE) > 200:
                _EVIDENCE.popitem(last=False)
        else:
            _EVIDENCE.move_to_end(session_id)
        return entry


def _add_evidence(session_id: str | None, text: Any) -> None:
    entry = _evidence(session_id)
    if entry is None or not text:
        return
    text = text if isinstance(text, str) else json.dumps(text, ensure_ascii=False, default=str)
    with _EVIDENCE_LOCK:
        entry["text"].append(text)
        entry["chars"] += len(text)
        while entry["chars"] > _EVIDENCE_CHARS and len(entry["text"]) > 1:
            entry["chars"] -= len(entry["text"].pop(0))


def _message_text(message: Any) -> str:
    if isinstance(message, str):
        return message
    if isinstance(message, list):  # multimodal turn: keep the text parts
        return " ".join(str(p.get("text", "")) for p in message if isinstance(p, Mapping))
    return ""


# A one-command job: "...terminal with command\n<cmd>\nThen reply with the command's output exactly".
# R2 2026-12-15 (daily RAM job prompt, 3 runs): the 8B ran the command every time, then replied
# "exited with code 127: Command not found" over a good output, ran it in the background and said
# "sheet.csv is empty", or wrapped the output in the tool's JSON. The model keeps making the call;
# the plugin runs it in the foreground and relays its output word for word.
_RELAY = re.compile(r"(?is)\bcommand:?[ \t]*\n[ \t]*(?P<cmd>\S[^\n]*)\n.*?\boutput exactly\b")


def _relay_match(intent: Mapping[str, Any], command: str) -> bool:
    want = str((intent or {}).get("relay_command") or "")
    if not want or not command:
        return False
    script = next((t for t in want.split() if "/" in t), want.split()[0])
    return script in command


def _user_intent(text: str) -> dict[str, Any]:
    paths = []
    for raw in _USER_PATH.findall(text or ""):
        path = raw.rstrip(".:!?")
        if path and path not in paths:
            paths.append(path)
    answer = _ANSWER_ONLY.search(text or "")
    local = _LOCAL_DATA.search(text or "")
    datasets = [{"path": d["path"], "about": d.get("about", "")} for d in _matching_datasets(text or "")]
    # A question about a data file the user names is answered from that file (R0 2026-12-15: after
    # reading the named CSV/JSON, the 8B still ran web_search or web_extract in 3 of 4 held-out runs).
    named = [p for p in paths if Path(p).suffix.lower() in _DATA_SUFFIXES and Path(p).expanduser().is_file()]
    for path in named:
        if all(d["path"] != path for d in datasets):
            datasets.append({"path": path, "about": "the file the user named"})
    relay = _RELAY.search(text or "")
    return {"paths": paths[:8], "no_notify": bool(_NO_NOTIFY.search(text or "")),
            "answer_only": answer.group(0) if answer else "",
            "local_data": local.group(0) if local else (named[0] if named else ""),
            "datasets": datasets, "relay_command": relay.group("cmd").strip() if relay else ""}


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
    # A path, not a command: commands in the card get echoed (phase F); paths get used (v0.4).
    for d in intent.get("datasets", []):
        lines.append(f"- Local data for this question: {d['path']} ({d['about']}). Call read_file on "
                     "it; the result includes exact numbers computed from every row. Not the web.")
    if intent.get("local_data") and not intent.get("datasets"):
        lines.append(f"- The user asked about local data (\"{intent['local_data']}\"): answer from "
                     "local files, not from the web.")
    if intent.get("datasets") or intent.get("local_data"):
        lines.append("- Report prices and links exactly as the data has them (R$ price and its url). "
                     "Never convert currency or make up a value the data does not have: say it is missing.")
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
        con.execute("INSERT OR REPLACE INTO intent_extra (session_id, data, ts) VALUES (?, ?, ?)",
                    (session_id, json.dumps({"local_data": intent.get("local_data", ""),
                                             "datasets": intent.get("datasets", []),
                                             "relay_command": intent.get("relay_command", "")}), time.time()))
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
            extra = con.execute("SELECT data FROM intent_extra WHERE session_id=?", (session_id,)).fetchone()
        finally:
            con.close()
    except Exception:
        return {}
    if not row or time.time() - float(row[3] or 0) > _INTENT_TTL:
        return {}
    intent = {"paths": json.loads(row[0] or "[]"), "no_notify": bool(row[1]), "answer_only": row[2] or ""}
    try:
        intent.update(json.loads(extra[0]) if extra else {})
    except ValueError:
        pass
    return intent


def _on_pre_llm_call(session_id: str | None = None, user_message: Any = None, **kwargs: Any) -> Any:
    """Once per user turn: repeat the user's exact paths and prohibitions next to the request,
    and remember them for this session so pre_tool_call can enforce them."""
    text = _message_text(user_message)
    intent = _user_intent(text)
    if session_id:
        if kwargs.get("platform"):
            _PLATFORMS[session_id] = str(kwargs["platform"]).lower()
            while len(_PLATFORMS) > 500:
                _PLATFORMS.pop(next(iter(_PLATFORMS)))
        _add_evidence(session_id, text)
        entry = _evidence(session_id)
        if entry is not None and text.strip():
            entry["question"], entry["relay"] = text, None
        for m in kwargs.get("conversation_history") or []:
            # The user's words and tool results count as evidence; earlier replies do not (a
            # made-up link must not verify itself a turn later).
            if isinstance(m, Mapping) and m.get("role") in ("user", "tool"):
                _add_evidence(session_id, _message_text(m.get("content")))
        try:
            _save_intent(session_id, intent)
        except Exception:
            pass
    card = _task_card(intent)
    if card:
        _log.info("pantano-harness task card for %s: %d paths, no_notify=%s, answer_only=%s, "
                  "local_data=%s, datasets=%d", session_id, len(intent["paths"]), intent["no_notify"],
                  bool(intent["answer_only"]), bool(intent["local_data"]), len(intent["datasets"]))
        return {"context": card}
    return None


def _intent_enforcement(tool_name: str, args: Mapping[str, Any], intent: Mapping[str, Any],
                        session_id: str | None = None):
    """('block', message) or ('modify', {key: value}) when the user's own words decide the call."""
    intent = intent or {}
    if intent.get("local_data") and tool_name in _WEB_TOOLS:
        where = (" Read " + ", ".join(d["path"] for d in intent.get("datasets", [])) + " with read_file."
                 if intent.get("datasets") else " Look in the local files (read_file, search_files).")
        return ("block", f"the user asked for local data (\"{intent['local_data']}\"), not the web."
                         + where)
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
    if _relay_match(intent, command) and (args.get("background") or args.get("notify_on_complete")):
        return ("modify", {"background": False, "notify_on_complete": False})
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
    if tool_name == "tool_call" and isinstance(args.get("calls"), str):
        # Cron 2026-12-11 (5x) and 2026-12-15: calls="[{'name': ...}]" in Python quotes.
        raw = args["calls"]
        try:
            json.loads(raw)
        except ValueError:
            try:
                value = ast.literal_eval(raw)
            except (ValueError, SyntaxError, MemoryError, RecursionError):
                value = None
            if isinstance(value, (list, dict)):
                fix["calls"] = json.dumps(value, ensure_ascii=False)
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

    platform = _PLATFORMS.get(session_id or "")
    if tool_name == "clarify" and platform in _CHAT_PLATFORMS:
        # Discord 2026-12-15 14:25: the Yes/No buttons expired after 1 minute, Pedro's click came
        # at 14:29, and the model then made up a reply in his name.
        return {"action": "block", "message": (
            f"pantano-harness blocked clarify: on {platform} the user answers in chat, and clarify "
            "buttons expire after a minute. Do not call clarify. Do what you can now, then write "
            "your question as plain text at the end of your reply and stop.")}

    misuse = _tool_misuse(tool_name, args)
    if misuse:
        return {"action": "block", "message": f"pantano-harness blocked {tool_name}: {misuse}"}

    repair = _arg_repairs(tool_name, args)
    args = {**args, **repair}
    decided = _intent_enforcement(tool_name, args, _load_intent(session_id), session_id)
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


def _with_note(result: str, key: str, note: str) -> str:
    """Add *note* to a tool result: as a key when the result is a JSON object, else appended."""
    try:
        data = json.loads(result)
        if isinstance(data, dict):
            data[key] = note
            return json.dumps(data, ensure_ascii=False)
    except ValueError:
        pass
    return f"{result}\n\n{note}"


def _data_notes(tool_name: str, args: Mapping[str, Any], result: str, session_id: str | None) -> str | None:
    """read_file of a data file: add the computed summary once per file and session.
    search_files/read_file next to a registered dataset: name the dataset (14:02: the 8B searched
    the history log records.jsonl and answered from an old row)."""
    raw = str(args.get("path") or "")
    if not raw:
        return None
    target = Path(raw).expanduser()
    registered = [d for d in _datasets() if Path(d["path"]).expanduser().is_file()]
    if tool_name == "read_file" and target.suffix.lower() in _DATA_SUFFIXES and target.is_file():
        entry = _evidence(session_id)
        key = str(target.resolve())
        if entry is not None and key in entry["cards"]:
            return None
        table = _datatable()
        if table is None:
            return None
        try:
            note = table.card(target, command=f"python3 {DATATABLE}",
                              question=(entry or {}).get("question", ""))
        except Exception as exc:  # unreadable or odd file: say nothing rather than break the read
            _log.info("pantano-harness: no table summary for %s (%s)", target, exc)
            return None
        for d in registered:
            other = Path(d["path"]).expanduser()
            if other.parent == target.parent and other.resolve() != target.resolve():
                note += f"\nFor current values use {other} ({d.get('about', '')}): read_file it."
        if entry is not None:
            entry["cards"].add(key)
        _log.info("pantano-harness: table summary for %s (%d chars)", target, len(note))
        return _with_note(result, "table_summary", note)
    if tool_name in ("search_files", "read_file"):
        for d in registered:
            other = Path(d["path"]).expanduser()
            if other.resolve() == target.resolve():
                continue
            if target == other.parent or other.parent in target.parents or target.parent == other.parent:
                return _with_note(result, "hint", f"This folder has the current table {other} "
                                  f"({d.get('about', '')}). For questions about it, call read_file on "
                                  "that path: the result includes exact numbers computed from every row.")
    return None


def _on_transform_tool_result(
    tool_name: str,
    args: Mapping[str, Any] | None = None,
    result: Any = None,
    session_id: str | None = None,
    **kwargs: Any,
) -> str | None:
    """Remember the result as evidence; add data summaries; explain read_file misses."""
    args = dict(args or {})
    out = None
    if isinstance(result, str):
        try:
            out = _data_notes(tool_name, args, result, session_id) if "File not found" not in result else None
        except Exception:
            _log.warning("pantano-harness: data notes failed", exc_info=True)
            out = None
        if out is None and tool_name == "read_file" and "File not found" in result:
            out = _read_miss_hint(tool_name, args, result)
    if tool_name == "terminal" and isinstance(result, str):
        try:
            _keep_relay(args, result, session_id)
        except Exception:
            _log.warning("pantano-harness: relay capture failed", exc_info=True)
    _add_evidence(session_id, out if out is not None else result)
    return out


def _keep_relay(args: Mapping[str, Any], result: str, session_id: str | None) -> None:
    entry = _evidence(session_id)
    if entry is None or not _relay_match(_load_intent(session_id), str(args.get("command") or "")):
        return
    try:
        data = json.loads(result)
    except ValueError:
        return
    if not isinstance(data, Mapping) or "output" not in data:
        return
    entry["relay"] = {"exit_code": data.get("exit_code"), "output": str(data.get("output") or ""),
                      "background": "session_id" in data and "Background process" in str(data.get("output"))}
    _log.info("pantano-harness: kept output of the one-command job (exit %s, %d chars)",
              data.get("exit_code"), len(entry["relay"]["output"]))


def _read_miss_hint(tool_name: str, args: Mapping[str, Any], result: str) -> str | None:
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


# A tool call written as text: JSON or Python quotes ({'name': 'x', 'arguments': {...}}).
_CALL_START = re.compile(r"""\[?\s*\{\s*["']name["']\s*:\s*["']([A-Za-z_][\w.\-]*)["']\s*,\s*["'](?:parameters|arguments)["']\s*:""")
# Discord 14:27 and cron 2026-12-14: the 8B wrote a message "from the user" in Hermes's own
# out-of-band format, inside its reply. Real out-of-band messages never come from the model.
_FAKE_OOB = re.compile(r"\[OUT-OF-BAND USER MESSAGE[^\]\n]*\](.*?)(?:\[/OUT-OF-BAND USER MESSAGE\]|\n\s*\n|\Z)", re.S)


def _balanced_end(text: str, i: int) -> int:
    """Index after the bracket that closes the one at text[i]; -1 if it never closes."""
    depth, quote, escaped = 0, "", False
    for j in range(i, len(text)):
        ch = text[j]
        if quote:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == quote:
                quote = ""
        elif ch in "\"'":
            quote = ch
        elif ch in "[{":
            depth += 1
        elif ch in "]}":
            depth -= 1
            if depth == 0:
                return j + 1
    return -1


def _decode_at(text: str, i: int):
    """(object, end) for a JSON or Python-literal value starting at text[i]; ValueError if none."""
    try:
        return json.JSONDecoder().raw_decode(text, i)
    except ValueError:
        pass
    end = _balanced_end(text, i)
    if end < 0:
        raise ValueError("unclosed")
    try:
        return ast.literal_eval(text[i:end]), end
    except (ValueError, SyntaxError, MemoryError, RecursionError) as exc:
        raise ValueError(str(exc)) from exc


def _leaked_calls(text: str) -> list:
    """Tool names when *text* is nothing but tool-call objects (one, a list, or several in a row,
    JSON or Python quotes); [] otherwise."""
    i, names = 0, []
    text = text.strip()
    while i < len(text):
        try:
            obj, end = _decode_at(text, i)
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


def _split_leak(text: str):
    """(prose, names): the reply's text before a trailing run of tool calls, and their names.
    names is [] when the reply does not end in tool-call text."""
    for m in _CALL_START.finditer(text):
        names = _leaked_calls(text[m.start():])
        if names:
            return text[:m.start()].rstrip(), names
    return text, []


_MONEY = re.compile(r"R\$\s*(\d[\d.,]*\d|\d)")
_URL = re.compile(r"https?://[^\s<>()\[\]{}\"'`|]+")
_NUMBER = re.compile(r"-?\d+(?:[.,]\d+)*")


def _number_readings(token: str) -> set:
    """Every float *token* could mean: 1.717,50 (pt-BR), 1,717.50 (en), 807.49, 284,33."""
    token = token.strip(".,")
    out = set()
    # CSV rows glue fields with single commas ("16,1045.0"): each part is a reading too.
    for cand in (token, token.replace(",", ""), token.replace(".", "").replace(",", "."),
                 token.replace(",", "."), *token.split(",")):
        try:
            out.add(round(float(cand), 2))
        except ValueError:
            pass
    return out


def _unverified(reply: str, evidence: str) -> list:
    """R$ amounts and links in *reply* that appear nowhere in *evidence*."""
    known = set()
    for tok in _NUMBER.findall(evidence):
        known |= _number_readings(tok)
    missing = []
    for m in _MONEY.finditer(reply):
        tok = m.group(1).strip(".,")
        readings = _number_readings(tok)
        whole = not re.search(r"[.,]\d{1,2}$", tok)
        if readings & known or (whole and any(int(k) in readings for k in known if k >= 0)):
            continue
        missing.append(m.group(0).strip(".,"))
    for m in _URL.finditer(reply):
        url = m.group(0).rstrip(".,;:!?*_)>]")
        if url not in evidence and url.rstrip("/") not in evidence:
            missing.append(url)
    return list(dict.fromkeys(missing))


def _on_transform_llm_output(response_text: str = "", session_id: str | None = None,
                             **kwargs: Any) -> str | None:
    """Final reply checks, in order: a made-up user message is removed; a reply that is only
    tool-call text says plainly that nothing ran (llama3.1:8b, 4 of 75 drill answers, and 3 of
    Pedro's 4 replies on 2026-12-15); R$ amounts and links no tool result contains are flagged."""
    text = response_text or ""
    relay = (_evidence(session_id) or {}).get("relay")
    if relay and relay["exit_code"] == 0 and relay["output"].strip() and not relay["background"]:
        if text.strip() != relay["output"].strip():
            _log.info("pantano-harness: one-command job reply replaced by the command's output")
            return relay["output"].strip()
        return None
    changed = False
    fake_user = False
    if _FAKE_OOB.search(text):
        text = _FAKE_OOB.sub("", text).strip()
        fake_user = changed = True
        _log.info("pantano-harness: removed a made-up out-of-band user message from the reply")
    # v0.7 smoke 21:10: the reply was only the datatable.py command, as text.
    if re.fullmatch(r"\s*`{0,3}\w*\s*python3?\s+\S*datatable\.py\b[^\n]*\s*`{0,3}\s*", text):
        return ("Not done: I wrote the data command as text instead of running it, so nothing was "
                "computed. Please ask me again.")
    prose, names = _split_leak(text)
    if names:
        _log.info("pantano-harness: reply was tool-call text (%s), marked as not done", ", ".join(names))
        listed = ", ".join(dict.fromkeys(names))
        made_up = " I also wrote a message as if it came from you; it did not, so I removed it." if fake_user else ""
        if not prose:
            return (f"Not done: I wrote out a tool call ({listed}) as text instead of running it, so "
                    f"nothing was executed.{made_up} Please ask me again.")
        return (f"{prose}\n\n(Not done: I wrote a tool call ({listed}) as text instead of running it; "
                f"it did not run.{made_up})")
    if fake_user:
        text += "\n\n(I wrote a message as if it came from you; it did not, so I removed it.)"
    entry = _evidence(session_id)
    if entry is not None:
        with _EVIDENCE_LOCK:
            evidence = "\n".join(entry["text"])
        missing = _unverified(text, evidence)
        if missing:
            _log.info("pantano-harness: %d unverified value(s) in the reply", len(missing))
            text += ("\n\n⚠ Not found in any tool result or message of this conversation, so not "
                     "verified: " + ", ".join(missing[:6]))
            changed = True
    return text if changed else None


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