"""Tests for ops/home-repo/scan_secrets.py, the secret gate of the repos that version Hermes's own
capabilities. Fake tokens are built at run time so this file itself holds no token-shaped strings.
Run: python3 -I -m unittest discover -s /Users/home/dev/hermes/tests
"""
import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "ops" / "home-repo" / "scan_secrets.py"
spec = importlib.util.spec_from_file_location("scan_secrets", SCRIPT)
scan_secrets = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scan_secrets)

FAKES = {
    "private_key": "-----BEGIN " + "RSA PRIVATE KEY-----",
    "langfuse_secret_key": "sk-" + "lf-" + "1a2b3c4d" * 2,
    "sk_api_key": "sk-" + "proj" + "Ab12Cd34" * 4,
    "github_token": "ghp" + "_" + "A1b2C3d4" * 5,
    "slack_token": "xox" + "b-" + "1234567890-abcdef",
    "aws_access_key": "AK" + "IA" + "ABCDEFGHIJKLMNOP",
    "google_api_key": "AI" + "za" + "B" * 35,
    "discord_bot_token": "M" + "T" * 25 + "." + "G" * 6 + "." + "aB3dE5" * 5,
    "telegram_bot_token": "123456789" + ":AA" + "h" * 33,
    "jwt": "ey" + "J" + "a" * 12 + ".ey" + "J" + "b" * 12 + "." + "c" * 12,
}


def run(args, cwd=None):
    return subprocess.run([sys.executable, "-I", str(SCRIPT), *args], capture_output=True, text=True, cwd=cwd)


class ContentTests(unittest.TestCase):
    def test_each_token_type_is_found_by_name(self):
        for name, token in FAKES.items():
            hits = scan_secrets.content_findings(f"value: {token}\n".encode())
            self.assertEqual(hits, [(1, name)], name)

    def test_generic_assignment_needs_a_random_looking_value(self):
        hit = scan_secrets.content_findings(b"api_key = 'a1B2c3D4e5F6g7H8i9J0kq'\n")
        self.assertEqual(hit, [(1, "secret_assignment")])
        for clean in (b"api_key: YOUR_API_KEY_HERE_1234567", b"token: ${DISCORD_BOT_TOKEN}",
                      b"password_file: /Users/x/.secrets/file2026.txt", b"max_tokens: 4096",
                      b"api_key_env: OPENROUTER_API_KEY_SECONDARY", b"token_url: https://example.org/a1b2c3d4e5f6g7"):
            self.assertEqual(scan_secrets.content_findings(clean + b"\n"), [], clean)

    def test_x_padded_placeholders_pass_but_real_tokens_beside_them_do_not(self):
        placeholder = "sk-" + "x" * 20
        self.assertEqual(scan_secrets.content_findings(f'Authorization: "Bearer {placeholder}"\n'.encode()), [])
        mixed = f"a: {placeholder} b: {FAKES['sk_api_key']}\n".encode()
        self.assertEqual(scan_secrets.content_findings(mixed), [(1, "sk_api_key")])

    def test_binary_content_is_skipped(self):
        self.assertEqual(scan_secrets.content_findings(b"\0\1" + FAKES["sk_api_key"].encode()), [])

    def test_line_numbers(self):
        text = f"a\nb\nkey: {FAKES['github_token']}\n".encode()
        self.assertEqual(scan_secrets.content_findings(text), [(3, "github_token")])


class PathTests(unittest.TestCase):
    def test_secret_paths(self):
        for path in (".env", "sub/.env.bak-20261123T001750Z", "x.env", "auth.json", "shared/nous_auth.json",
                     "vault/item", "platforms/pairing/a", "id_rsa", "certs/server.pem"):
            self.assertTrue(scan_secrets.path_findings(path), path)
        for path in ("SOUL.md", "skills/web/SKILL.md", "cron/jobs.json", "config.yaml", "scripts/env_check.py"):
            self.assertFalse(scan_secrets.path_findings(path), path)


class CliTests(unittest.TestCase):
    def test_files_mode_blocks_and_never_prints_the_token(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d, "notes.md")
            f.write_text(f"ok\nbot: {FAKES['discord_bot_token']}\n")
            r = run([str(f)])
            self.assertEqual(r.returncode, 1)
            self.assertIn("notes.md:2 discord_bot_token", r.stdout)
            self.assertNotIn(FAKES["discord_bot_token"], r.stdout + r.stderr)

    def test_allowlist(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d, "doc.md")
            f.write_text(f"example: {FAKES['jwt']}\n")
            allow = Path(d, "allow.txt")
            allow.write_text(f"{f}\tjwt  # documented example\n")
            self.assertEqual(run([str(f), "--allow", str(allow)]).returncode, 0)
            self.assertEqual(run([str(f), "--allow", str(Path(d, "none.txt"))]).returncode, 1)

    def test_staged_mode_in_a_repo(self):
        with tempfile.TemporaryDirectory() as d:
            env = dict(os.environ, GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_SYSTEM="/dev/null")
            subprocess.run(["git", "init", "-q", d], check=True, env=env)
            Path(d, "clean.md").write_text("nothing secret here\n")
            subprocess.run(["git", "-C", d, "add", "clean.md"], check=True, env=env)
            self.assertEqual(run(["--staged"], cwd=d).returncode, 0)
            Path(d, "leak.yaml").write_text(f"token: {FAKES['sk_api_key']}\n")
            Path(d, ".env").write_text("A=1\n")
            subprocess.run(["git", "-C", d, "add", "-f", "leak.yaml", ".env"], check=True, env=env)
            r = run(["--staged"], cwd=d)
            self.assertEqual(r.returncode, 1)
            self.assertIn("leak.yaml:1 sk_api_key", r.stdout)
            self.assertIn(".env env_file", r.stdout)
            self.assertNotIn(FAKES["sk_api_key"], r.stdout)

    def test_usage_error(self):
        self.assertEqual(run([]).returncode, 2)


if __name__ == "__main__":
    unittest.main()
