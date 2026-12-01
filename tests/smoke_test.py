#!/usr/bin/env python3
"""在临时测试目录验证脚本的只读、dry-run、精确写入和兼容边界。"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"


def sandbox(name: str) -> Path:
    return Path(tempfile.mkdtemp(prefix=f"engineering-task-loop-{name}-"))


def run(script: str, *args: str, cwd: Path | None = None, check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        [sys.executable, str(SCRIPTS / script), *args],
        cwd=cwd,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    if check and result.returncode != 0:
        raise AssertionError(f"命令失败：{script} {' '.join(args)}\nSTDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}")
    return result


def git(project: Path, *args: str) -> None:
    result = subprocess.run(["git", "-C", str(project), *args], encoding="utf-8", capture_output=True, check=False)
    if result.returncode != 0:
        raise AssertionError(result.stderr or result.stdout)


def file_sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class SmokeTests(unittest.TestCase):
    def test_package_doctor_and_evals(self) -> None:
        payload = json.loads(run("manage_tool.py", "doctor", "--skill-root", str(ROOT), "--json").stdout)
        self.assertTrue(payload["通过"])
        evals = json.loads(run("run_evals.py").stdout)
        self.assertTrue(evals["通过"])
        self.assertGreaterEqual(evals["样本数"], 9)

    def test_repo_diff_and_history_are_read_only(self) -> None:
        project = sandbox("repo")
        git(project, "init")
        git(project, "config", "user.email", "test@example.invalid")
        git(project, "config", "user.name", "Test User")
        source = project / "app.py"
        source.write_text("value = 1\n", encoding="utf-8")
        git(project, "add", "app.py")
        git(project, "commit", "-m", "initial")
        source.write_text("value = 2\n", encoding="utf-8")
        (project / "new.txt").write_text("new\n", encoding="utf-8")

        payload = json.loads(run("repo_inspect.py", "diff", "--project", str(project), "--json").stdout)
        self.assertEqual(payload["文件数"], 1)
        self.assertEqual(payload["改动块数"], 1)
        self.assertIn("new.txt", payload["未跟踪文件"])
        history = json.loads(run("repo_inspect.py", "history", "--project", str(project), "--json").stdout)
        self.assertEqual(history["提交数"], 1)
        self.assertEqual(source.read_text(encoding="utf-8"), "value = 2\n")

    def test_rule_audit_reports_candidates_without_writing(self) -> None:
        project = sandbox("audit")
        rules = project / "AGENTS.md"
        original = "# 规则\n\n当前版本 2026-08-27 暂时这样处理。\n\n[缺失说明](docs/missing.md)\n"
        rules.write_text(original, encoding="utf-8")
        payload = json.loads(run("rule_audit.py", "inspect", "--project", str(project), "--json").stdout)
        findings = payload["文件扫描"][0]["候选问题"]
        kinds = {item["类型"] for item in findings}
        self.assertIn("易过期措辞", kinds)
        self.assertIn("断开的本地链接", kinds)
        self.assertEqual(rules.read_text(encoding="utf-8"), original)

    def test_snapshot_restores_only_one_confirmed_file(self) -> None:
        root = sandbox("snapshot")
        project = root / "project"
        project.mkdir()
        existing = project / "existing.txt"
        existing.write_text("before\n", encoding="utf-8")
        snapshot = root / "snapshot"
        run(
            "snapshot_tool.py",
            "create",
            "--project",
            str(project),
            "--path",
            "existing.txt",
            "--path",
            "created.txt",
            "--output",
            str(snapshot),
            "--json",
        )
        existing.write_text("after\n", encoding="utf-8")
        created = project / "created.txt"
        created.write_text("new\n", encoding="utf-8")

        status = json.loads(run("snapshot_tool.py", "status", "--snapshot", str(snapshot), "--json").stdout)
        states = {item["路径"]: item for item in status["文件"]}
        self.assertEqual(states["existing.txt"]["状态"], "已变化")
        self.assertEqual(states["created.txt"]["状态"], "本次后新建")

        current_sha = file_sha(existing)
        run(
            "snapshot_tool.py",
            "restore-file",
            "--snapshot",
            str(snapshot),
            "--path",
            "existing.txt",
            "--confirm-exact-path",
            "existing.txt",
            "--expected-current-sha",
            current_sha,
            "--json",
        )
        self.assertEqual(existing.read_text(encoding="utf-8"), "before\n")

        run(
            "snapshot_tool.py",
            "remove-created-file",
            "--snapshot",
            str(snapshot),
            "--path",
            "created.txt",
            "--confirm-exact-path",
            "created.txt",
            "--expected-current-sha",
            file_sha(created),
            "--dry-run",
            "--json",
        )
        self.assertTrue(created.exists())
        run(
            "snapshot_tool.py",
            "remove-created-file",
            "--snapshot",
            str(snapshot),
            "--path",
            "created.txt",
            "--confirm-exact-path",
            "created.txt",
            "--expected-current-sha",
            file_sha(created),
            "--json",
        )
        self.assertFalse(created.exists())

    def test_knowledge_init_write_and_unity_interop(self) -> None:
        root = sandbox("knowledge")
        project = root / "project"
        project.mkdir()

        init_plan = json.loads(run("knowledge_tool.py", "init", "--project", str(project), "--dry-run", "--json").stdout)
        self.assertFalse((project / "Docs" / "AgentKnowledge").exists())
        rejected = run("knowledge_tool.py", "init", "--project", str(project), "--json", check=False)
        self.assertNotEqual(rejected.returncode, 0)
        self.assertIn("--plan-id", rejected.stderr)
        run("knowledge_tool.py", "init", "--project", str(project), "--plan-id", init_plan["计划ID"], "--json")
        knowledge = project / "Docs" / "AgentKnowledge"
        self.assertTrue((knowledge / "SCHEMA.md").is_file())

        source = project / "src" / "save.py"
        source.parent.mkdir()
        source.write_text("def save():\n    return True\n", encoding="utf-8")
        body = root / "body.md"
        body.write_text("保存入口位于 `src/save.py`，当前只返回成功状态。\n", encoding="utf-8")
        put_args = [
            "put-page",
            "--project",
            str(project),
            "--type",
            "concept",
            "--title",
            "保存流程",
            "--slug",
            "save-flow",
            "--source",
            "src/save.py",
            "--tag",
            "save",
            "--confidence",
            "high",
            "--body-file",
            str(body),
        ]
        page_plan = json.loads(run("knowledge_tool.py", *put_args, "--dry-run", "--json").stdout)
        rejected = run("knowledge_tool.py", *put_args, "--json", check=False)
        self.assertNotEqual(rejected.returncode, 0)
        self.assertIn("--plan-id", rejected.stderr)
        source.write_text("def save():\n    return 'changed'\n", encoding="utf-8")
        stale = run("knowledge_tool.py", *put_args, "--plan-id", page_plan["计划ID"], "--json", check=False)
        self.assertNotEqual(stale.returncode, 0)
        self.assertIn("计划 ID 不匹配", stale.stderr)
        page_plan = json.loads(run("knowledge_tool.py", *put_args, "--dry-run", "--json").stdout)
        run(
            "knowledge_tool.py",
            *put_args,
            "--plan-id",
            page_plan["计划ID"],
            "--json",
        )
        doctor = json.loads(run("knowledge_tool.py", "doctor", "--project", str(project), "--json").stdout)
        self.assertTrue(doctor["通过"])

        body.write_text("保存入口位于 `src/save.py`，已补充更新验证。\n", encoding="utf-8")
        update_plan = json.loads(run("knowledge_tool.py", *put_args, "--dry-run", "--json").stdout)
        self.assertTrue(update_plan["expectedSha"])
        missing_expected = run(
            "knowledge_tool.py",
            *put_args,
            "--plan-id",
            update_plan["计划ID"],
            "--json",
            check=False,
        )
        self.assertNotEqual(missing_expected.returncode, 0)
        self.assertIn("--expected-sha", missing_expected.stderr)
        run(
            "knowledge_tool.py",
            *put_args,
            "--expected-sha",
            update_plan["expectedSha"],
            "--plan-id",
            update_plan["计划ID"],
            "--json",
        )

        (project / "Assets").mkdir()
        (project / "Packages").mkdir()
        (project / "Packages" / "manifest.json").write_text("{}\n", encoding="utf-8")
        (project / "ProjectSettings").mkdir()
        managed = knowledge / "project-map.md"
        managed.write_text("EXTERNAL MANAGED CONTENT\n", encoding="utf-8")
        index = knowledge / "index.md"
        index.write_text(
            index.read_text(encoding="utf-8")
            + "\n<!-- BEGIN GENERATED UNITY AGENT KNOWLEDGE INDEX -->\n- managed\n<!-- END GENERATED UNITY AGENT KNOWLEDGE INDEX -->\n",
            encoding="utf-8",
        )
        before_managed = managed.read_text(encoding="utf-8")
        before_foreign_block = "<!-- BEGIN GENERATED UNITY AGENT KNOWLEDGE INDEX -->\n- managed\n<!-- END GENERATED UNITY AGENT KNOWLEDGE INDEX -->"
        state = json.loads(run("knowledge_tool.py", "status", "--project", str(project), "--json").stdout)
        self.assertTrue(state["协作模式"])
        self.assertTrue(state["发现外部托管生成页"])
        self.assertEqual(managed.read_text(encoding="utf-8"), before_managed)
        self.assertIn(before_foreign_block, index.read_text(encoding="utf-8"))

    def test_removed_config_commands_preserve_existing_files(self) -> None:
        project = sandbox("legacy-config")
        config = project / ".engineering-task-loop.json"
        original = '{"review":{"defaultScope":"staged"},"userNote":"keep"}\n'
        config.write_text(original, encoding="utf-8")
        for command in ("config-show", "config-set"):
            with self.subTest(command=command):
                result = run("manage_tool.py", command, "--project", str(project), check=False)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(config.read_text(encoding="utf-8"), original)
                self.assertEqual(set(project.iterdir()), {config})
        doctor = json.loads(run("manage_tool.py", "doctor", "--skill-root", str(ROOT),
                                "--json", cwd=project).stdout)
        self.assertTrue(doctor["通过"])
        self.assertEqual(config.read_text(encoding="utf-8"), original)

    def test_compare_version_is_read_only_and_checks_completeness(self) -> None:
        project = sandbox("compare")
        candidate = project / "candidate"
        shutil.copytree(ROOT, candidate, ignore=shutil.ignore_patterns("*.zip", ".DS_Store", "__pycache__"))
        (candidate / "VERSION").write_text("1.0.0\n", encoding="utf-8")
        before = {str(p): file_sha(p) for p in candidate.rglob("*") if p.is_file()}
        result = json.loads(run("manage_tool.py", "compare-version", "--skill-root", str(ROOT),
                                "--candidate-root", str(candidate), "--json").stdout)
        self.assertEqual(result["关系"], "候选更新")
        self.assertTrue(result["可建议替换"])
        self.assertIn("VERSION", result["内容不同的文件"])
        self.assertEqual(before, {str(p): file_sha(p) for p in candidate.rglob("*") if p.is_file()})
        incomplete = project / "incomplete"
        incomplete.mkdir()
        (incomplete / "VERSION").write_text("2.0.0\n", encoding="utf-8")
        rejected = run("manage_tool.py", "compare-version", "--skill-root", str(ROOT),
                       "--candidate-root", str(incomplete), "--json", check=False)
        self.assertNotEqual(rejected.returncode, 0)
        payload = json.loads(rejected.stdout)
        self.assertFalse(payload["可建议替换"])
        self.assertIn("SKILL.md", payload["候选缺少文件"])
        self.assertEqual(set(incomplete.iterdir()), {incomplete / "VERSION"})

    def test_custom_knowledge_directory_ignores_legacy_preferences(self) -> None:
        project = sandbox("custom-knowledge")
        config = project / ".engineering-task-loop.json"
        original = '{"knowledge":{"directory":"wrong-path","allowInit":false}}\n'
        config.write_text(original, encoding="utf-8")
        common = ["--project", str(project), "--knowledge-dir", "docs/handbook", "--json"]
        plan = json.loads(run("knowledge_tool.py", "init", *common, "--dry-run").stdout)
        self.assertEqual(set(project.iterdir()), {config})
        run("knowledge_tool.py", "init", *common, "--plan-id", plan["计划ID"])
        self.assertTrue((project / "docs/handbook/SCHEMA.md").is_file())
        self.assertFalse((project / "Docs/AgentKnowledge").exists())
        self.assertFalse((project / "wrong-path").exists())
        self.assertEqual(config.read_text(encoding="utf-8"), original)
        doctor = json.loads(run("knowledge_tool.py", "doctor", *common).stdout)
        self.assertTrue(doctor["通过"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
