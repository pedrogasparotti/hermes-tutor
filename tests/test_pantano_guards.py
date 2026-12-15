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


class RetryLedgerStillWorks(unittest.TestCase):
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
