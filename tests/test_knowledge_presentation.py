"""实际写入检查标题、索引摘要和外部托管内容。"""
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/knowledge_tool.py'


class PresentationTests(unittest.TestCase):
    def setUp(self):
        self.project = Path(tempfile.mkdtemp(prefix='knowledge-presentation-'))
        plan = json.loads(self.call('init', '--dry-run').stdout)['计划ID']
        self.assertEqual(self.call('init', '--plan-id', plan).returncode, 0)
        self.kb = self.project / 'Docs/AgentKnowledge'
        self.body = self.project / 'body.md'

    def call(self, *args):
        return subprocess.run([sys.executable, '-B', str(SCRIPT), *args,
                               '--project', str(self.project), '--json'],
                              capture_output=True, encoding='utf-8')

    def write_page(self, text, slug='energy'):
        self.body.write_text(text, encoding='utf-8')
        args = ['put-page', '--type', 'concept', '--title', '能量入口',
                '--slug', slug, '--body-file', str(self.body)]
        before = {str(p): p.read_bytes() for p in self.project.rglob('*') if p.is_file()}
        preview = self.call(*args, '--dry-run')
        self.assertEqual(preview.returncode, 0, preview.stderr)
        self.assertEqual(before, {str(p): p.read_bytes() for p in self.project.rglob('*') if p.is_file()})
        result = self.call(*args, '--plan-id', json.loads(preview.stdout)['计划ID'])
        self.assertEqual(result.returncode, 0, result.stderr)
        return (self.kb / 'concepts' / (slug + '.md')).read_text(encoding='utf-8')

    def test_matching_leading_title_is_not_duplicated(self):
        for number, heading in enumerate(('', '# 能量入口\n\n', '  # 能量入口 ##\n\n')):
            with self.subTest(heading=heading):
                page = self.write_page(heading + '每次消耗3点。\n\n## 边界\n余额不足时不扣减。\n', f'energy-{number}')
                self.assertEqual([line for line in page.splitlines() if line.startswith('# ')], ['# 能量入口'])
                self.assertIn('每次消耗3点。\n\n## 边界\n余额不足时不扣减。', page)

    def test_different_heading_and_later_body_are_preserved(self):
        body = '# 旧系统入口\n\n迁移对照说明。\n\n```markdown\n# 能量入口\n```\n'
        page = self.write_page(body)
        self.assertIn(body.strip(), page)
        self.assertTrue(page.split('---', 2)[2].lstrip().startswith('# 能量入口\n\n# 旧系统入口'))

    def test_matching_title_preserves_following_code_indentation(self):
        page = self.write_page('# 能量入口\n\n    Spend(3)\n    return false\n')
        self.assertIn('# 能量入口\n\n    Spend(3)\n    return false', page)

    def test_index_ignores_comments_and_preserves_foreign_content(self):
        index = self.kb / 'index.md'
        original = index.read_text(encoding='utf-8') + '\n<!-- BEGIN OTHER TOOL -->\n- generated route\n<!-- END OTHER TOOL -->\n'
        index.write_text(original, encoding='utf-8')
        body = '<!-- 内部标记\n内部内容不可成为摘要\n-->\n\n## 入口\n\n每次<!-- 内部注释 -->消耗3点。\n'
        self.write_page(body)
        updated = index.read_text(encoding='utf-8')
        own_block = r'<!-- BEGIN ENGINEERING TASK LOOP MANUAL INDEX -->.*?<!-- END ENGINEERING TASK LOOP MANUAL INDEX -->'
        self.assertEqual(re.sub(own_block, '', updated, flags=re.S),
                         re.sub(own_block, '', original, flags=re.S))
        self.assertIn('[[energy]] - 能量入口：每次消耗3点。', updated)
        self.assertIn('[[manual-knowledge-hub]] - 人工知识入口：本页只汇总人工维护的项目知识', updated)
        self.assertNotIn('：<!--', updated)
        self.assertNotIn('内部内容不可成为摘要', updated)


if __name__ == '__main__':
    unittest.main(verbosity=2)
