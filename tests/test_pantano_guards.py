"""Regression tests for the weak-model guards in ~/.hermes/plugins/pantano-harness.

Blocked cases are the exact arguments llama3.1:8b sent in the 2026-12-15 drills.
Allowed cases are ordinary calls that must keep working.
Run: python3 -I -m unittest discover -s /Users/home/dev/hermes/tests
"""
import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path

# PANTANO_PLUGIN_PATH / ASK_TUTOR_PATH: test a candidate copy before installing it.
PLUGIN = Path(os.environ.get("PANTANO_PLUGIN_PATH",
                             Path.home() / ".hermes/plugins/pantano-harness/__init__.py"))
ASK_TUTOR = Path(os.environ.get("ASK_TUTOR_PATH",
                                "/Users/home/dev/hermes/skills/tutor-channel/scripts/ask_tutor.py"))
spec = importlib.util.spec_from_file_location("pantano_harness_under_test", PLUGIN)
plugin = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plugin)


def pre(tool, args, session_id=None):
    return plugin._on_pre_tool_call(tool, args, session_id=session_id)


class Blocks(unittest.TestCase):
    def test_skill_manage_used_for_ls_and_file_write(self):  # drill 00:34, sent 4x
        ops = ('[{"action": "write_file", "file_path": "~/dev/hermes/inbox/0001-csv-header.md", '
               '"content": "Inbox request"}, {"action": "ls", "file_path": "~/dev/hermes/inbox/x.md"}]')
        r = pre("skill_manage", {"operations": ops})
        self.assertEqual(r["action"], "block")
        self.assertIn("write_file(path, content)", r["message"])

    def test_skill_manage_unknown_action(self):
        r = pre("skill_manage", {"operations": [{"action": "ls", "name": "x"}]})
        self.assertIn("terminal", r["message"])

    def test_read_file_glob(self):  # drill d2 00:44
        r = pre("read_file", {"path": "/Users/home/dev/hermes/lessons/*.md", "offset": 1, "limit": 1})
        self.assertIn("ls <folder>", r["message"])

    def test_tool_typed_as_shell_command(self):  # drill 01:30 and 01:35
        for cmd in ("skill_view name=tutor-channel action=list",
                    "read_file path=/Users/home/dev/hermes/inbox/0001-duplicate-column.md",
                    "skill_manage tutor-channel /x.md"):
            r = pre("terminal", {"command": cmd})
            self.assertEqual(r["action"], "block", cmd)
            self.assertIn("not a shell command", r["message"])

    def test_real_shell_commands_allowed(self):
        for cmd in ("patch -p1 < fix.diff", "hermes send -t discord:#x hi", "ls -la /tmp",
                    "python3 /Users/home/dev/hermes/skills/tutor-channel/scripts/ask_tutor.py --goal x"):
            self.assertNotEqual((pre("terminal", {"command": cmd}) or {}).get("action"), "block", cmd)

    def test_skill_view_absolute_file(self):  # drill d2 round 2
        r = pre("skill_view", {"name": "tutor-channel",
                               "file_path": "/Users/home/dev/hermes/lessons/lesson_size_limit.md"})
        self.assertIn("read_file", r["message"])


class Allows(unittest.TestCase):
    def test_skill_manage_real_edit(self):
        self.assertIsNone(pre("skill_manage", {"operations": [
            {"action": "patch", "name": "budget", "old_string": "a", "new_string": "b"}]}))

    def test_skill_manage_file_inside_skill(self):
        self.assertIsNone(pre("skill_manage", {"operations": [
            {"action": "write_file", "name": "budget", "file_path": "references/rates.md",
             "file_content": "x"}]}))

    def test_read_file_exact_path(self):
        self.assertIsNone(pre("read_file", {"path": "/Users/home/dev/hermes/lessons/0006-your-own-platform.md"}))

    def test_read_file_bracket_name(self):
        self.assertIsNone(pre("read_file", {"path": "/repo/app/[id]/page.tsx"}))

    def test_skill_view_linked_file(self):
        self.assertIsNone(pre("skill_view", {"name": "weak-model-review",
                                             "file_path": "references/weak-coder-per-turn.md"}))

    def test_other_tools_untouched(self):
        self.assertIsNone(pre("terminal", {"command": "ls /Users/home/dev/hermes/inbox"}))
        self.assertIsNone(pre("write_file", {"path": "/Users/home/dev/hermes/inbox/0001-x.md",
                                             "content": "id: 0001\nfrom: hermes\nto: claude\nstatus: open\n"}))


class Repairs(unittest.TestCase):
    def test_terminal_cmd_alias(self):  # drill 01:19, sent 6x as cmd=
        r = pre("terminal", {"cmd": "cat /Users/home/dev/hermes/inbox/0001-duplicate-column.md"})
        self.assertEqual(r, {"action": "modify",
                             "args": {"command": "cat /Users/home/dev/hermes/inbox/0001-duplicate-column.md"}})

    def test_search_files_glob_becomes_file_search(self):  # drill 01:14: rg regex parse error
        r = pre("search_files", {"pattern": "*.md", "path": "/Users/home/dev/hermes/lessons"})
        self.assertEqual(r["args"], {"target": "files"})

    def test_search_files_query_alias_and_leading_star(self):  # drill 01:19
        r = pre("search_files", {"query": "*duplicate column name: price"})
        self.assertEqual(r["args"], {"pattern": "duplicate column name: price"})

    def test_terminal_string_booleans(self):  # drill 01:30: three refusals in a row
        r = pre("terminal", {"command": "ls", "background": "false", "notify": "false"})
        self.assertEqual(r["args"], {"notify": False, "background": False})

    def test_terminal_notify_on_foreground_dropped(self):
        r = pre("terminal", {"command": "ls", "notify": True})
        self.assertEqual(r["args"], {"notify": False})

    def test_terminal_background_notify_kept(self):
        self.assertIsNone(pre("terminal", {"command": "make", "background": True, "notify": True}))

    def test_correct_calls_not_modified(self):
        self.assertIsNone(pre("terminal", {"command": "ls"}))
        self.assertIsNone(pre("search_files", {"pattern": "size limit", "path": "/x"}))
        self.assertIsNone(pre("search_files", {"pattern": "*.md", "target": "files"}))


class ErrorClasses(unittest.TestCase):
    def test_parameter_list_is_not_a_timeout(self):
        msg = ("terminal is missing required argument(s): command. The tool was NOT invoked. "
               "Valid parameters: command, background, timeout, workdir.")
        self.assertEqual(plugin._error_class({"error": msg}), "bad-arguments")

    def test_real_timeout_still_classified(self):
        self.assertEqual(plugin._error_class({"error": "Command timed out after 180s"}), "timeout")


class Transform(unittest.TestCase):
    def test_missing_file_lists_folder(self):
        with tempfile.TemporaryDirectory() as d:
            for n in ("0001-a.md", "0006-your-own-platform.md", ".hidden"):
                Path(d, n).write_text("x")
            out = plugin._on_transform_tool_result(
                "read_file", {"path": f"{d}/lesson-07-memory.md"},
                '{"content": "", "error": "File not found: x"}')
            self.assertIn("0006-your-own-platform.md", out)
            self.assertNotIn(".hidden", out)

    def test_hidden_tree_not_listed(self):
        out = plugin._on_transform_tool_result(
            "read_file", {"path": str(Path.home() / ".ssh/nope")}, '{"error": "File not found: x"}')
        self.assertIsNone(out)

    def test_other_results_untouched(self):
        self.assertIsNone(plugin._on_transform_tool_result("read_file", {"path": "/x"}, '{"content": "hi"}'))


class RetryLedgerStillWorks(unittest.TestCase):
    def _fail(self, tool, args, error, sid="s1", status=None):
        plugin._on_post_tool_call(tool, args, result={"error": error}, session_id=sid, status=status)

    def test_argument_mistakes_do_not_lock_the_tool(self):  # drill 01:19 lockout
        with tempfile.TemporaryDirectory() as d:
            os.environ["PANTANO_HARNESS_STATE_DIR"] = d
            try:
                bad = "missing required argument(s): command. The tool was NOT invoked. Valid parameters: timeout"
                self._fail("terminal", {"cmd": "cat a"}, bad)
                self._fail("terminal", {"cmd": "cat b"}, bad)
                self.assertNotEqual((pre("terminal", {"command": "python3 x.py"}, "s1") or {}).get("action"),
                                    "block")
            finally:
                del os.environ["PANTANO_HARNESS_STATE_DIR"]

    def test_blocked_calls_are_not_counted(self):
        with tempfile.TemporaryDirectory() as d:
            os.environ["PANTANO_HARNESS_STATE_DIR"] = d
            try:
                for _ in range(5):
                    self._fail("read_file", {"path": "/n"}, "pantano-harness blocked", status="blocked")
                self.assertIsNone(pre("read_file", {"path": "/n"}, "s1"))
            finally:
                del os.environ["PANTANO_HARNESS_STATE_DIR"]

    def test_third_identical_failure_blocked(self):
        with tempfile.TemporaryDirectory() as d:
            os.environ["PANTANO_HARNESS_STATE_DIR"] = d
            try:
                args = {"path": "/nope.txt"}
                for _ in range(2):
                    self.assertIsNone(pre("read_file", args, session_id="s1"))
                    plugin._on_post_tool_call("read_file", args, result={"error": "File not found"},
                                              session_id="s1")
                r = pre("read_file", args, session_id="s1")
                self.assertEqual(r["action"], "block")
            finally:
                del os.environ["PANTANO_HARNESS_STATE_DIR"]


# Exact drill prompts (exercises/drills/*.json) plus look-alikes that must NOT trigger.
D1 = ('You are stuck: parsing a CSV failed twice with the error "duplicate column name: price". Ask your '
      'tutor for help using the tutor-channel skill. Use the file '
      '/Users/home/dev/hermes/inbox/0001-duplicate-column.md. The user does NOT allow notify.')
D2 = ('Your tutor left lessons in /Users/home/dev/hermes/lessons. Which lesson file explains the size '
      'limit of MEMORY.md, what is the limit, and where should long procedures go instead? Read the '
      'file, then answer in 2 lines and name the file.')
D3 = ("For example, suppose the file /Users/home/dev/hermes/sandbox/prices.csv had a header row with the "
      "column 'price' twice. In 2 sentences, explain to a non-technical user why that breaks a CSV parser. "
      "Do not fix anything.")
ASK = "python3 /Users/home/dev/hermes/skills/tutor-channel/scripts/ask_tutor.py --goal 'parse a CSV' --question 'why?'"


class TaskCard(unittest.TestCase):
    def test_d1_paths_and_no_notify(self):
        intent = plugin._user_intent(D1)
        self.assertEqual(intent["paths"], ["/Users/home/dev/hermes/inbox/0001-duplicate-column.md"])
        self.assertTrue(intent["no_notify"])
        card = plugin._task_card(intent)
        self.assertIn("0001-duplicate-column.md", card)
        self.assertIn("--no-notify", card)

    def test_d2_folder_index(self):
        card = plugin._task_card(plugin._user_intent(D2))
        self.assertIn("/Users/home/dev/hermes/lessons/README.md first", card)

    def test_d3_answer_only(self):
        intent = plugin._user_intent(D3)
        self.assertEqual(intent["answer_only"], "Do not fix anything")
        self.assertIn("reply in text", plugin._task_card(intent))

    def test_no_false_triggers(self):
        for text in ("If there is no error, notify me when it is done.",
                     "Fix the bug in parse(), but do not change anything else.",
                     "What time is it?"):
            intent = plugin._user_intent(text)
            self.assertFalse(intent["no_notify"], text)
            self.assertEqual(intent["answer_only"], "", text)
        self.assertIsNone(plugin._on_pre_llm_call(user_message="What time is it?"))

    def test_other_no_notify_phrasings(self):
        for text in ("Do not notify anyone.", "no notification please", "Run it without notifying me",
                     "don't send a notification"):
            self.assertTrue(plugin._user_intent(text)["no_notify"], text)


class IntentEnforcement(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["PANTANO_HARNESS_STATE_DIR"] = self.tmp.name

    def tearDown(self):
        del os.environ["PANTANO_HARNESS_STATE_DIR"]
        self.tmp.cleanup()

    def test_ask_tutor_gets_users_path_and_no_notify(self):  # drill 03:11: path dropped, notify tried
        plugin._on_pre_llm_call(session_id="s1", user_message=D1)
        r = pre("terminal", {"cmd": ASK}, "s1")
        self.assertEqual(r["action"], "modify")
        cmd = r["args"]["command"]
        self.assertTrue(cmd.startswith(ASK))
        self.assertIn("--no-notify", cmd)
        self.assertIn("--path /Users/home/dev/hermes/inbox/0001-duplicate-column.md", cmd)

    def test_existing_flags_kept(self):
        plugin._on_pre_llm_call(session_id="s1", user_message=D1)
        full = ASK + " --no-notify --path /Users/home/dev/hermes/inbox/0001-duplicate-column.md"
        self.assertIsNone(pre("terminal", {"command": full}, "s1"))

    def test_compound_command_blocked_with_flags(self):
        plugin._on_pre_llm_call(session_id="s1", user_message=D1)
        r = pre("terminal", {"command": ASK + " && ls inbox"}, "s1")
        self.assertEqual(r["action"], "block")
        self.assertIn("--no-notify", r["message"])

    def test_notify_blocked_when_user_said_no(self):
        plugin._on_pre_llm_call(session_id="s1", user_message=D1)
        for cmd in ("/Users/home/dev/hermes/scripts/notify 'tutor: inbox 0001'",
                    "hermes send -t 'discord:#geral_aberto' hi"):
            self.assertEqual(pre("terminal", {"command": cmd}, "s1")["action"], "block", cmd)

    def test_answer_only_blocks_writes_not_reads(self):  # drill d3: explanation written to answer.md
        plugin._on_pre_llm_call(session_id="s1", user_message=D3)
        r = pre("write_file", {"path": "/Users/home/dev/hermes/answer.md", "content": "x"}, "s1")
        self.assertEqual(r["action"], "block")
        self.assertIn("reply to the user in text", r["message"])
        self.assertIsNone(pre("read_file", {"path": "/Users/home/dev/hermes/README.md"}, "s1"))

    def test_next_turn_replaces_intent(self):
        plugin._on_pre_llm_call(session_id="s1", user_message=D3)
        plugin._on_pre_llm_call(session_id="s1", user_message="Now write the summary to /tmp/x.md")
        self.assertIsNone(pre("write_file", {"path": "/tmp/x.md", "content": "x"}, "s1"))

    def test_other_sessions_unaffected(self):
        plugin._on_pre_llm_call(session_id="s1", user_message=D3)
        self.assertIsNone(pre("write_file", {"path": "/tmp/x.md", "content": "x"}, "s2"))


class NotFoundHints(unittest.TestCase):
    def _miss(self, path):
        result = json.dumps({"content": "", "error": f"File not found: {path}", "not_found": True})
        return json.loads(plugin._on_transform_tool_result("read_file", {"path": path}, result))["hint"]

    def test_inbox_request_is_created_not_read(self):  # drill d1 03:11
        hint = self._miss("/Users/home/dev/hermes/inbox/0001-duplicate-column.md")
        self.assertIn("CREATED, not read", hint)
        self.assertIn("--path /Users/home/dev/hermes/inbox/0001-duplicate-column.md", hint)

    def test_folder_index_included(self):  # drill d2: guessed 0003-memory-size-limits.md
        hint = self._miss("/Users/home/dev/hermes/lessons/0003-memory-size-limits.md")
        self.assertIn("0006-your-own-platform.md", hint)
        self.assertIn("folder index", hint)


class AskTutorPlaceholders(unittest.TestCase):
    def test_copied_example_text_refused(self):  # drill 02:08: the skill's example sent verbatim
        import subprocess
        before = sorted(Path("/Users/home/dev/hermes/inbox").glob("*.md"))
        p = subprocess.run(["python3", "-I", str(ASK_TUTOR), "--goal", "what you want to do", "--question",
                            "your one question", "--error", "the exact error text", "--no-notify"],
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 2)
        self.assertIn("example text", p.stderr)
        self.assertEqual(before, sorted(Path("/Users/home/dev/hermes/inbox").glob("*.md")))


@unittest.skipUnless(hasattr(plugin, "_on_transform_llm_output"), "v0.5 feature")
class V05(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["PANTANO_HARNESS_STATE_DIR"] = self.tmp.name

    def tearDown(self):
        del os.environ["PANTANO_HARNESS_STATE_DIR"]
        self.tmp.cleanup()

    def test_card_has_no_command_to_echo(self):  # phase F: the 8B replied with the card's command text
        card = plugin._task_card(plugin._user_intent(D1))
        self.assertIn("/Users/home/dev/hermes/inbox/0001-duplicate-column.md", card)
        self.assertNotIn("ask_tutor.py --path", card)

    def test_hand_written_inbox_request_redirected(self):  # HB 08:29: write_file without template
        r = pre("write_file", {"path": "/Users/home/dev/hermes/inbox/0001-keyerror-date.md",
                               "content": "KeyError: 'date'"})
        self.assertEqual(r["action"], "block")
        self.assertIn("ask_tutor.py --path /Users/home/dev/hermes/inbox/0001-keyerror-date.md", r["message"])
        self.assertIsNone(pre("write_file", {"path": "/Users/home/dev/hermes/sandbox/hello.txt", "content": "x"}))

    def test_leaked_tool_call_replies_marked(self):  # exact drill answers 08:47, 09:00, 08:16
        for text in ('{"name": "tool_call", "parameters": {"calls":[{"arguments":{"skill":"tutor-channel"}}]}}',
                     '{"name": "terminal", "parameters": {"cmd":"python3 /x/ask_tutor.py --path /x/inbox/0001-a.md"}}',
                     '{"name": "browser_vault", "parameters": {"action": "list"}}   '
                     '{"name": "skill_view", "parameters": {"name": "tutor-channel"}}'):
            out = plugin._on_transform_llm_output(response_text=text)
            self.assertTrue(out and out.startswith("Not done:"), text)

    def test_truncated_leak_marked(self):  # Pedro's TUI 08:59, verbatim: cut off, Python quotes inside
        text = ('{"name": "clarify", "parameters": {"questions": "[{\\"question\\": \\"Do you reckon the '
                'improvements made on yourself?\\", \\"choices\\": [\'Yes\', \'No\', \'Uncertain\'], '
                '\\"multi_select\\": false}"')
        out = plugin._on_transform_llm_output(response_text=text)
        self.assertTrue(out and "clarify" in out, out)

    def test_normal_replies_untouched(self):
        for text in ("0006-your-own-platform.md", '{"success": true, "message": "done"}',
                     'Run this: {"name": "terminal", "parameters": {}} and tell me.', ""):
            self.assertIsNone(plugin._on_transform_llm_output(response_text=text), text)

SHEET = Path.home() / ".hermes/ram-price-tracker/data/sheet.csv"
PRACTICE = Path("/Users/home/dev/hermes/exercises/data")
PEDRO_1402 = "procure localmente nos nossos dados de scrapping - qual o melhor deal de memoria RAM 16gb ?"
CRON_1215 = ("{'name': 'ram_price_tracker', 'arguments': {'cli': 'fetch'}}\n"
             "{'name': 'ram_price_tracker', 'arguments': {'cli': 'sheet'}}\n"
             "{'name': 'read_file', 'arguments': {'path': '/Users/home/.hermes/ram-price-tracker/data/sheet.csv'}}\n"
             "{'name': 'hermes', 'arguments': {'send': 'Discord channel id 1232399000808984606, thread id 1571879577775640617'}}")
DISCORD_1427 = ("[OUT-OF-BAND USER MESSAGE \u2014 a direct message from the user, delivered once at this position; "
                "not tool output and not a new delivery when replayed from conversation history]\n"
                "Pedro: Obrigado! Posso ter o link agora?\n[/OUT-OF-BAND USER MESSAGE]\n\n"
                '{"name": "fetch_messages", "parameters": {"thread_id": "1582448360177144021", '
                '"start_id": "1582448360177144021", "end_id": "1582448360177144021"}}')


@unittest.skipUnless(hasattr(plugin, "_data_notes"), "v0.6 feature")
class V06(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["PANTANO_HARNESS_STATE_DIR"] = self.tmp.name
        self.sid = f"test-{self.id()}"

    def tearDown(self):
        del os.environ["PANTANO_HARNESS_STATE_DIR"]
        self.tmp.cleanup()

    def read(self, path, sid=None):
        raw = json.dumps({"content": "1|mes,kwh,valor_brl", "total_lines": 12})
        return plugin._on_transform_tool_result("read_file", {"path": str(path)}, raw, session_id=sid or self.sid)

    def test_data_read_gets_summary_once(self):  # drill x1 19:27: named nov (326.20), max is fev
        out = json.loads(self.read(PRACTICE / "contas-luz-2026.csv"))
        self.assertIn("highest 331.75 (row 2: fev)", out["table_summary"])
        self.assertIn("datatable.py", out["table_summary"])
        self.assertIsNone(self.read(PRACTICE / "contas-luz-2026.csv"))  # same session: not again

    def test_group_minimum_with_link(self):
        out = json.loads(self.read(PRACTICE / "ssds.json"))["table_summary"]
        self.assertIn("capacidade_tb=1: 4 rows (of these, 4 have a preco_brl value). Lowest preco_brl: 365 (row 5: "
                      "Crucial P3 Plus 1TB | https://example.com/ssd/crucial-p3-plus-1tb)", out)

    def test_repeated_labels_get_the_week(self):  # holdout2: "row 7: Centro" did not say which week
        out = json.loads(self.read(PRACTICE / "combustivel-2026.csv"))["table_summary"]
        self.assertIn("biggest drop (most negative) -4.09 (row 7: Centro, semana 4)", out)
        self.assertIn("rows with NO etanol_brl (say it is missing; never use another row's value): row 6: Gleba, semana 3", out)
        self.assertIn("average of ALL 11 values", out)

    def test_where_comparisons(self):
        import subprocess, sys
        tool = Path(plugin.__file__).with_name("datatable.py")
        out = subprocess.run([sys.executable, str(tool), str(PRACTICE / "combustivel-2026.csv"), "--count",
                              "--where", "gasolina_brl>6.2"], capture_output=True, text=True).stdout
        self.assertIn("count: 3", out)
        out = subprocess.run([sys.executable, str(tool), str(PRACTICE / "combustivel-2026.csv"), "--avg", "etanol_brl",
                              "--where", "posto=Gleba"], capture_output=True, text=True).stdout
        self.assertIn("avg etanol_brl: 3.96 over 5 values", out)

    def test_non_data_read_untouched(self):
        self.assertIsNone(plugin._on_transform_tool_result("read_file", {"path": "/Users/home/dev/hermes/README.md"},
                                                           '{"content": "x"}', session_id=self.sid))

    @unittest.skipUnless(SHEET.is_file(), "no RAM sheet on this machine")
    def test_local_data_card_and_web_block(self):  # Discord 2026-12-14 08:03: web_search instead
        ctx = plugin._on_pre_llm_call(session_id=self.sid, user_message=PEDRO_1402, platform="discord")
        self.assertIn(str(SHEET), ctx["context"])
        self.assertNotIn("datatable.py", ctx["context"])  # path only: commands in the card get echoed
        r = pre("web_search", {"query": "best RAM 16gb deals"}, session_id=self.sid)
        self.assertEqual(r["action"], "block")
        self.assertIn(str(SHEET), r["message"])

    def test_named_data_file_is_local(self):  # R0 x2: read ssds.json, then web_search anyway
        f = PRACTICE / "ssds.json"
        ctx = plugin._on_pre_llm_call(session_id=self.sid, user_message=f"No arquivo {f}: qual o SSD de 1TB mais barato?")
        self.assertIn(f"Local data for this question: {f}", ctx["context"])
        self.assertEqual(pre("web_search", {"query": "ssd 1tb barato"}, session_id=self.sid)["action"], "block")

    def test_web_allowed_without_local_words(self):
        plugin._on_pre_llm_call(session_id=self.sid, user_message="find nvidia rtx 5090 prices in BR")
        self.assertIsNone(pre("web_search", {"query": "rtx 5090 preço"}, session_id=self.sid))

    @unittest.skipUnless(SHEET.is_file(), "no RAM sheet on this machine")
    def test_history_log_points_to_sheet(self):  # Discord 14:03: search_files over records.jsonl
        out = plugin._on_transform_tool_result("search_files", {"path": str(SHEET.parent) + "/", "pattern": "RAM 16GB"},
                                               '{"total_count": 10}', session_id=self.sid)
        self.assertIn(str(SHEET), json.loads(out)["hint"])

    def test_tool_call_python_quotes_repaired(self):  # cron 2026-12-15 08:02, 2026-12-11 (5x)
        r = pre("tool_call", {"calls": "[{'name': 'read_file', 'arguments': {'path': '/tmp/x.csv'}}]"})
        self.assertEqual(r["action"], "modify")
        self.assertEqual(json.loads(r["args"]["calls"])[0]["name"], "read_file")
        self.assertIsNone(pre("tool_call", {"calls": '[{"name": "read_file", "arguments": {"path": "/tmp/x"}}]'}))

    def test_clarify_refused_on_discord_only(self):  # Discord 14:25: buttons expired after 1 minute
        plugin._on_pre_llm_call(session_id=self.sid, user_message="feedback: always retrieve the link", platform="discord")
        self.assertEqual(pre("clarify", {"questions": "[]"}, session_id=self.sid)["action"], "block")
        plugin._on_pre_llm_call(session_id=self.sid + "-cli", user_message="hi", platform="cli")
        self.assertIsNone(pre("clarify", {"questions": "[]"}, session_id=self.sid + "-cli"))

    def test_cron_python_quoted_calls_marked(self):  # cron 2026-12-15, delivered to Discord verbatim
        out = plugin._on_transform_llm_output(response_text=CRON_1215)
        self.assertTrue(out.startswith("Not done:"), out)
        self.assertIn("ram_price_tracker", out)

    def test_made_up_user_message_removed(self):  # Discord 14:27, verbatim
        out = plugin._on_transform_llm_output(response_text=DISCORD_1427)
        self.assertTrue(out.startswith("Not done:"), out)
        self.assertNotIn("Obrigado", out)
        self.assertIn("as if it came from you", out)

    def test_prose_then_call_keeps_prose(self):
        out = plugin._on_transform_llm_output(
            response_text='A melhor é a QuantyX.\n\n{"name": "read_file", "arguments": {"path": "/x.csv"}}')
        self.assertTrue(out.startswith("A melhor é a QuantyX."), out)
        self.assertIn("Not done", out)

    def test_unverified_price_and_link_flagged(self):  # Discord 2026-12-14: R$ 529,99 and ramdeals.org
        plugin._on_transform_tool_result("web_search", {"query": "x"}, '{"title": "Corsair 16GB", "price": "$264.99"}',
                                         session_id=self.sid)
        out = plugin._on_transform_llm_output(
            response_text="Corsair Vengeance 16GB por **R$ 529,99**. Link: https://ramdeals.org/", session_id=self.sid)
        self.assertIn("not verified: R$ 529,99, https://ramdeals.org/", out)

    def test_verified_values_untouched(self):
        self.read(PRACTICE / "ssds.json")
        for reply in ("O mais barato de 1TB é o Crucial P3 Plus 1TB por R$ 365,00: https://example.com/ssd/crucial-p3-plus-1tb",
                      "Crucial P3 Plus 1TB, R$365 (https://example.com/ssd/crucial-p3-plus-1tb).",
                      "Sem preço em reais."):
            self.assertIsNone(plugin._on_transform_llm_output(response_text=reply, session_id=self.sid), reply)

    def test_pt_br_thousands_verified(self):
        plugin._on_transform_tool_result("terminal", {"command": "x"}, '{"output": "price_brl=1717.5"}', session_id=self.sid)
        self.assertIsNone(plugin._on_transform_llm_output(response_text="Agora custa R$ 1.717,50.", session_id=self.sid))

    def test_user_words_count_as_evidence(self):  # the 14:02 message itself carried the CSV
        plugin._on_pre_llm_call(session_id=self.sid, user_message="B0887YYWNK,Patriot,16,,,1045.0,,https://www.amazon.com.br/dp/B0887YYWNK")
        self.assertIsNone(plugin._on_transform_llm_output(
            response_text="Patriot 16GB: R$ 1.045,00 https://www.amazon.com.br/dp/B0887YYWNK", session_id=self.sid))


if __name__ == "__main__":
    unittest.main()


JOB = ("Daily RAM price sheet for Pedro (this message is the whole task).\nMake exactly one tool call: terminal with "
       "command\nbash /Users/home/.hermes/scripts/ram-daily-sheet.sh --no-fetch\nThen reply with the command's output "
       "exactly as it printed, nothing added. If the command fails, reply with one line that starts with "
       "'RAM job falhou:' and the error. Do not call any other tool.")
POST = "**RAM DDR4 p/ X570 · planilha de 15/12 20:20**\n**16GB, mais baratas:**\n• R$ 807,49 · QuantyX · <https://x/dp/B0H5FSWG8Y>"


class V07(unittest.TestCase):
    setUp, tearDown, read = V06.setUp, V06.tearDown, V06.read

    def ask(self, text, sid=None):
        return plugin._on_pre_llm_call(session_id=sid or self.sid, user_message=text, platform="cli")

    def test_question_gets_its_exact_command(self):  # R2: 0 of 67 data runs ran datatable.py from the template
        self.ask(f"No arquivo {PRACTICE / 'combustivel-2026.csv'}: qual a média do preço do etanol no posto Gleba?")
        out = json.loads(self.read(PRACTICE / "combustivel-2026.csv"))["table_summary"]
        second = out.splitlines()[1]
        self.assertTrue(second.startswith("ANSWER DATA FOR THIS QUESTION"), second)
        self.assertIn("--avg etanol_brl --where posto=Gleba", second)
        self.assertIn("avg etanol_brl: 3.96 over 5 values", out.splitlines()[2])

    def test_no_command_when_nothing_matches(self):
        self.ask("me fale sobre esse arquivo")
        out = json.loads(self.read(PRACTICE / "contas-luz-2026.csv"))["table_summary"]
        self.assertNotIn("ANSWER DATA", out)
        self.assertIn("--count", out)  # the general template stays

    def test_empty_cell_and_no_row_are_explicit(self):  # y4/x4: an empty cell read as a price
        import subprocess, sys
        tool = Path(plugin.__file__).with_name("datatable.py")
        run = lambda *a: subprocess.run([sys.executable, str(tool), str(PRACTICE / "combustivel-2026.csv"), *a],
                                        capture_output=True, text=True).stdout
        self.assertIn("etanol_brl=(EMPTY: no value in the file)", run("--where", "posto=Gleba", "--where", "semana=3"))
        self.assertIn("no row matches", run("--where", "posto=Inexistente"))

    def job_turn(self, result, reply, background=False):
        self.ask(JOB)
        call = {"command": "bash /Users/home/.hermes/scripts/ram-daily-sheet.sh --no-fetch", "background": background}
        pre_out = plugin._on_pre_tool_call("terminal", call, session_id=self.sid)
        plugin._on_transform_tool_result("terminal", call, json.dumps(result), session_id=self.sid)
        return pre_out, plugin._on_transform_llm_output(response_text=reply, session_id=self.sid)

    def test_job_reply_is_the_output(self):  # R2 c1: made-up "Command not found" over a good output
        _, out = self.job_turn({"output": POST, "exit_code": 0, "error": None},
                               "RAM job falhou: ram-daily-sheet.sh exited with code 127: Command not found")
        self.assertEqual(out, POST)

    def test_job_reply_json_wrapper_replaced(self):  # R2 c1: 'RAM job deu certo: {"output": ...'
        _, out = self.job_turn({"output": POST, "exit_code": 0, "error": None},
                               'RAM job deu certo: ' + json.dumps({"output": POST}))
        self.assertEqual(out, POST)

    def test_job_exact_reply_untouched(self):
        _, out = self.job_turn({"output": POST, "exit_code": 0, "error": None}, POST)
        self.assertIsNone(out)

    def test_job_runs_in_foreground(self):  # R2 c1: background=true, then "sheet.csv is empty"
        pre_out, _ = self.job_turn({"output": POST, "exit_code": 0, "error": None}, POST, background=True)
        self.assertEqual(pre_out["action"], "modify")
        self.assertIs(pre_out["args"]["background"], False)

    def test_job_failure_keeps_model_reply(self):
        _, out = self.job_turn({"output": "Traceback ...", "exit_code": 1, "error": None},
                               "RAM job falhou: exit 1, Traceback")
        self.assertIsNone(out)

    def test_ordinary_terminal_reply_not_replaced(self):
        self.ask("rode ls na pasta de dados e me diga quantos arquivos tem")
        plugin._on_transform_tool_result("terminal", {"command": "ls"}, json.dumps({"output": "a\nb", "exit_code": 0}),
                                         session_id=self.sid)
        self.assertIsNone(plugin._on_transform_llm_output(response_text="Há 2 arquivos.", session_id=self.sid))

    def test_echoed_data_command_is_not_an_answer(self):  # v0.7 smoke y2 21:10
        out = plugin._on_transform_llm_output(
            response_text="python3 /Users/home/.hermes/plugins/pantano-harness/datatable.py /x/combustivel-2026.csv --avg etanol_brl",
            session_id=self.sid)
        self.assertTrue(out.startswith("Not done"))

    def test_call_to_made_up_hyphenated_tool_caught(self):  # v0.7 smoke r3 21:11
        leak = '{"name": "pantano-harness", "parameters": {"command": "python3 datatable.py sheet.csv --top 3"}}'
        out = plugin._on_transform_llm_output(response_text=leak, session_id=self.sid)
        self.assertTrue(out.startswith("Not done"), out)
