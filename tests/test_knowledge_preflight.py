"""预先存在的入口/索引冲突必须拒绝，不能写下一半内容。"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/knowledge_tool.py'
BEGIN = '<!-- BEGIN ENGINEERING TASK LOOP MANUAL INDEX -->'
END = '<!-- END ENGINEERING TASK LOOP MANUAL INDEX -->'


class PreflightTests(unittest.TestCase):
    def setUp(self):
        self.project = Path(tempfile.mkdtemp(prefix='knowledge-preflight-'))
        plan = json.loads(self.call('init', '--dry-run').stdout)['计划ID']
        self.assertEqual(self.call('init', '--plan-id', plan).returncode, 0)
        self.kb = self.project / 'Docs/AgentKnowledge'
        body = self.project / 'body.md'
        body.write_text('已核对的项目说明。\n', encoding='utf-8')
        self.args = ['put-page', '--type', 'concept', '--title', '说明',
                     '--slug', 'example', '--body-file', str(body)]
        self.valid_plan = json.loads(self.call(*self.args, '--dry-run').stdout)['计划ID']

    def call(self, *args):
        return subprocess.run([sys.executable, '-B', str(SCRIPT), *args,
                               '--project', str(self.project), '--json'],
                              capture_output=True, encoding='utf-8')

    def tree(self):
        return {str(p.relative_to(self.project)): p.read_bytes()
                for p in self.project.rglob('*') if p.is_file()}

    def assert_rejected_without_writes(self, expected):
        before = self.tree()
        preview = self.call(*self.args, '--dry-run')
        self.assertEqual(self.tree(), before)
        # 旧实现会为冲突状态生成有效计划，再在部分写入后失败。
        plan = json.loads(preview.stdout)['计划ID'] if preview.returncode == 0 else self.valid_plan
        apply = self.call(*self.args, '--plan-id', plan)
        self.assertNotEqual(apply.returncode, 0)
        self.assertEqual(self.tree(), before, '拒绝操作后所有页面、索引及日志必须原样保留')
        self.assertNotEqual(preview.returncode, 0, 'dry-run 必须提前指出冲突')
        self.assertIn(expected, preview.stderr)
        self.assertIn(expected, apply.stderr)

    def test_foreign_hub_rejected_before_any_write(self):
        (self.kb / 'concepts/manual-knowledge-hub.md').write_text('用户自己的入口\n', encoding='utf-8')
        self.assert_rejected_without_writes('人工知识入口')

    def test_managed_hub_cannot_be_a_regular_page(self):
        self.args[self.args.index('--slug') + 1] = 'manual-knowledge-hub'
        self.assert_rejected_without_writes('人工知识入口')

    def test_malformed_index_rejected_before_any_write(self):
        for text in (BEGIN, END, END + '\n' + BEGIN, BEGIN + '\n' + BEGIN + '\n' + END):
            with self.subTest(index=text):
                (self.kb / 'index.md').write_text(text + '\n', encoding='utf-8')
                self.assert_rejected_without_writes('人工索引标记')


if __name__ == '__main__':
    unittest.main(verbosity=2)
