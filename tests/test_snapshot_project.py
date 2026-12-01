"""快照状态、恢复及单文件移除必须绑定创建快照的项目。"""
import hashlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / 'scripts/snapshot_tool.py'


class SnapshotProjectTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix='snapshot-project-binding-'))
        self.a, self.b = self.root / 'a', self.root / 'b'
        self.a.mkdir()
        self.b.mkdir()
        (self.a / 'entry.txt').write_text('A original\n')
        (self.b / 'entry.txt').write_text('B original\n')
        self.snapshot = self.root / 'snapshot'
        result = self.run_tool('create', '--project', str(self.a), '--path', 'entry.txt',
                               '--path', 'new.txt', '--output', str(self.snapshot))
        self.assertEqual(result.returncode, 0, result.stderr)
        (self.a / 'new.txt').write_text('A new\n')
        (self.b / 'new.txt').write_text('B independent\n')

    def run_tool(self, *args):
        return subprocess.run([sys.executable, '-B', str(TOOL), *args, '--json'],
                              capture_output=True, encoding='utf-8')

    def file_state(self):
        return {str(p.relative_to(self.root)): p.read_bytes()
                for p in self.root.rglob('*') if p.is_file()}

    def assert_wrong_project_refused(self, operation, name):
        for dry in (True, False):
            with self.subTest(dry_run=dry):
                before = self.file_state()
                digest = hashlib.sha256((self.b / name).read_bytes()).hexdigest()
                result = self.run_tool(operation, '--snapshot', str(self.snapshot),
                                       '--project', str(self.b), '--path', name,
                                       '--confirm-exact-path', name, '--expected-current-sha', digest,
                                       *(['--dry-run'] if dry else []))
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('项目路径与快照记录不一致', result.stderr)
                self.assertEqual(self.file_state(), before)

    def test_restore_rejects_another_project_in_preview_and_apply(self):
        self.assert_wrong_project_refused('restore-file', 'entry.txt')

    def test_remove_rejects_another_project_in_preview_and_apply(self):
        self.assert_wrong_project_refused('remove-created-file', 'new.txt')

    def test_explicit_original_project_normalizes_path_and_restores(self):
        (self.a / 'entry.txt').write_text('A edited\n')
        digest = hashlib.sha256((self.a / 'entry.txt').read_bytes()).hexdigest()
        result = self.run_tool('restore-file', '--snapshot', str(self.snapshot),
                               '--project', str(self.a) + '/.', '--path', 'entry.txt',
                               '--confirm-exact-path', 'entry.txt', '--expected-current-sha', digest)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.a / 'entry.txt').read_text(), 'A original\n')
        self.assertEqual((self.b / 'entry.txt').read_text(), 'B original\n')
        status = self.run_tool('status', '--snapshot', str(self.snapshot), '--project', str(self.b))
        self.assertNotEqual(status.returncode, 0)


if __name__ == '__main__':
    unittest.main(verbosity=2)
