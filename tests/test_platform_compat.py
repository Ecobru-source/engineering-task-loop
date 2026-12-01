"""Exercise real CLI output and Git paths under a legacy Windows code page."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class PlatformCompatibilityTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="task-loop-platform-"))
        self.project = self.root / "中文项目 🔎"
        self.project.mkdir()
        self.git("init", "-q")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        self.git("config", "core.autocrlf", "false")
        self.source = self.project / "src" / "配置 中文.txt"
        self.source.parent.mkdir()
        self.source.write_text("before\n", encoding="utf-8")
        self.git("add", ".")
        self.git("commit", "-qm", "baseline")
        self.source.write_text("after\n", encoding="utf-8")
        self.untracked = self.project / "src" / "新增 文件.txt"
        self.untracked.write_text("new\n", encoding="utf-8")

    def git(self, *args):
        return subprocess.check_output(
            ["git", "-C", str(self.project), *args], encoding="utf-8"
        )

    def call(self, script, *args):
        # Force legacy stdio even on hosts whose default is already UTF-8.
        env = dict(os.environ, PYTHONUTF8="0", PYTHONIOENCODING="cp936")
        return subprocess.run(
            [sys.executable, "-B", "-X", "utf8=0", str(ROOT / "scripts" / script), *args],
            env=env,
            capture_output=True,
            check=False,
        )

    def payload(self, script, *args):
        result = self.call(script, *args)
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", errors="replace"))
        return json.loads(result.stdout.decode("utf-8"))

    def test_all_helpers_emit_utf8_json_in_legacy_environment(self):
        commands = [
            ("manage_tool.py", "doctor", "--skill-root", str(ROOT), "--json"),
            ("run_evals.py",),
            ("rule_audit.py", "inspect", "--project", str(self.project), "--json"),
            ("knowledge_tool.py", "status", "--project", str(self.project), "--json"),
            ("snapshot_tool.py", "create", "--project", str(self.project), "--path",
             "src/配置 中文.txt", "--output", str(self.root / "snapshot"), "--json"),
            ("repo_inspect.py", "diff", "--project", str(self.project), "--json"),
        ]
        for command in commands:
            with self.subTest(script=command[0]):
                payload = self.payload(*command)
                if command[0] == "repo_inspect.py":
                    self.assertEqual(payload["文件"][0]["路径"], "src/配置 中文.txt")
                    self.assertEqual(payload["未跟踪文件"], ["src/新增 文件.txt"])

    def test_help_and_errors_emit_utf8_in_legacy_environment(self):
        help_result = self.call("knowledge_tool.py", "--help")
        self.assertEqual(help_result.returncode, 0)
        self.assertIn("维护项目知识层", help_result.stdout.decode("utf-8"))
        missing = self.project / "不存在 🔎"
        result = self.call("rule_audit.py", "inspect", "--project", str(missing), "--json")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(str(missing), result.stderr.decode("utf-8"))
        self.assertIn("项目目录不存在", result.stderr.decode("utf-8"))

    def test_affected_matches_tracked_and_untracked_chinese_sources(self):
        common = ("--project", str(self.project), "--json")
        plan = self.payload("knowledge_tool.py", "init", *common, "--dry-run")
        self.payload("knowledge_tool.py", "init", *common, "--plan-id", plan["计划ID"])
        body = self.root / "正文.md"
        body.write_text("已核对配置文件及其新增消费者。\n", encoding="utf-8")
        put = ("put-page", *common, "--type", "concept", "--title", "中文配置",
               "--slug", "chinese-config", "--source", "src/配置 中文.txt",
               "--source", "src/新增 文件.txt", "--body-file", str(body))
        plan = self.payload("knowledge_tool.py", *put, "--dry-run")
        self.payload("knowledge_tool.py", *put, "--plan-id", plan["计划ID"])
        outcome = self.payload("knowledge_tool.py", "affected", *common)
        expected = {"src/配置 中文.txt", "src/新增 文件.txt"}
        self.assertTrue(expected.issubset(outcome["变化文件"]))
        page = next(p for p in outcome["可能受影响页面"]
                    if p["页面"].endswith("/chinese-config.md"))
        self.assertEqual(set(page["变化来源"]), expected)

    def test_non_utf8_file_content_does_not_break_diff_summary(self):
        self.source.write_bytes("旧内容\n".encode("gbk"))
        self.git("add", "src/配置 中文.txt")
        self.git("commit", "-qm", "legacy text")
        self.source.write_bytes("新内容\n".encode("gbk"))
        outcome = self.payload("repo_inspect.py", "diff", "--project", str(self.project), "--json")
        self.assertEqual(outcome["文件"][0]["路径"], "src/配置 中文.txt")
        self.assertEqual(outcome["新增行"], 1)
        self.assertEqual(outcome["删除行"], 1)

    def test_history_preserves_chinese_paths_and_fix_subjects(self):
        self.git("add", "src/配置 中文.txt")
        self.git("commit", "-qm", "修复中文配置")
        outcome = self.payload("repo_inspect.py", "history", "--project", str(self.project), "--json")
        self.assertIn({"路径": "src/配置 中文.txt", "次数": 2}, outcome["文件变更频次"])
        self.assertIn({"路径": "src/配置 中文.txt", "次数": 1}, outcome["修复类提交线索"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
