"""Regression tests for the weak-model guards in ~/.hermes/plugins/pantano-harness.

Blocked cases are the exact arguments llama3.1:8b sent in the 2026-12-15 drills.
Allowed cases are ordinary calls that must keep working.
Run: python3 -I -m unittest discover -s /Users/home/dev/hermes/tests
"""
import importlib.util
import os
import tempfile
import unittest
from pathlib import Path

PLUGIN = Path.home() / ".hermes/plugins/pantano-harness/__init__.py"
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
                                             "content": "id: 0001"}))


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


if __name__ == "__main__":
    unittest.main()
