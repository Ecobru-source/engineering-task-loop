"""验证真实 Git 暂存、未暂存、未跟踪与路径边界，不依赖命令文本断言。"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/repo_inspect.py'

class DiffScopeTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix='task-loop-diff-'))
        self.git('init', '-q')
        self.git('config', 'user.name', 'Fixture')
        self.git('config', 'user.email', 'fixture@example.invalid')

    def git(self, *args):
        return subprocess.check_output(['git', '-C', str(self.root), *args], encoding='utf-8')

    def write(self, name, value):
        target = self.root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(value, encoding='utf-8')

    def inspect(self, *args):
        return json.loads(subprocess.check_output([sys.executable, str(SCRIPT), 'diff', '--project', str(self.root), '--json', *args], encoding='utf-8'))

    def test_unborn_and_staged_only(self):
        self.write('首次.txt', 'first\n')
        self.git('add', '.')
        self.write('outside.txt', 'untracked\n')
        result = self.inspect('--staged')
        self.assertEqual(result['文件'][0]['路径'], '首次.txt')
        self.assertFalse(result['无改动'])
        self.assertEqual(result['未跟踪文件'], [])

    def test_partitions_path_filter_and_opposing_changes(self):
        self.write('src/中文 名.txt', 'before\n')
        self.git('add', '.')
        self.git('commit', '-qm', 'base')
        self.write('src/中文 名.txt', 'staged\n')
        self.git('add', '.')
        self.write('src/中文 名.txt', 'before\n')
        self.write('src/新 文件.txt', 'inside\n')
        self.write('outside.txt', 'outside\n')
        result = self.inspect('--path', 'src')
        self.assertEqual(result['文件数'], 1)
        self.assertEqual(result['未跟踪文件'], ['src/新 文件.txt'])
        self.assertEqual(result['改动块数'], 2)
        self.assertTrue(result['分区']['暂存区']['文件'])
        self.assertTrue(result['分区']['未暂存']['文件'])
        self.assertEqual(self.git('diff', 'HEAD', '--', 'src/中文 名.txt'), '')
        self.assertFalse(result['无改动'])

    @unittest.skipIf(os.name == 'nt', 'Windows 文件名不允许制表符；空格与中文路径在通用用例中验证')
    def test_tab_in_untracked_filename(self):
        self.write('src/新\t文件.txt', 'inside\n')
        result = self.inspect('--path', 'src')
        self.assertEqual(result['未跟踪文件'], ['src/新\t文件.txt'])

    def test_branch_scope_excludes_local_and_handles_rename(self):
        self.write('original.txt', 'unchanged\n')
        self.git('add', '.')
        self.git('commit', '-qm', 'base')
        base = self.git('rev-parse', 'HEAD').strip()
        self.git('mv', 'original.txt', '更名.txt')
        self.git('commit', '-qm', 'rename')
        self.write('更名.txt', 'local edit\n')
        self.write('untracked.txt', 'new\n')
        result = self.inspect('--base', base)
        self.assertEqual(result['未跟踪文件'], [])
        self.assertEqual(result['文件'][0]['路径'], '更名.txt')
        self.assertEqual(result['文件'][0]['原路径'], 'original.txt')
        self.assertEqual(result['新增行'], 0)

if __name__ == '__main__':
    unittest.main(verbosity=2)
