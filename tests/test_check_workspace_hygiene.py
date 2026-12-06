"""Tests for the CI gate that consumes clean_workspace.py --json.

The gate is what decides pass/fail in Actions, so its verdicts are tested here with
fixture payloads instead of a real workspace: the interesting cases (credentials
present, malformed report) must never depend on what happens to be on disk.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GATE = ROOT / 'scripts' / 'check_workspace_hygiene.py'

CLEAN = {
    'root': 'D:/ws',
    'group': 'all',
    'items': [
        {'group': 'safe', 'path': 'build', 'abs': 'D:/ws/build', 'size': 4096,
         'size_text': '4.0 KB', 'kind': 'dir', 'reason': 'PyInstaller 中间产物', 'mtime': 0},
        {'group': 'bulky', 'path': 'dist/Shiying', 'abs': 'D:/ws/dist/Shiying', 'size': 2 * 1024 ** 2,
         'size_text': '2.0 MB', 'kind': 'dir', 'reason': '当前打包产物', 'mtime': 0},
    ],
}
SENSITIVE = {
    'root': 'D:/ws',
    'group': 'all',
    'items': [
        {'group': 'sensitive', 'path': 'downloads/_edge-profile', 'abs': 'D:/ws/downloads/_edge-profile',
         'size': 512, 'size_text': '512 B', 'kind': 'dir', 'reason': '含明文 Cookie', 'mtime': 0},
    ],
}


class GateTests(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.dir = Path(self._temp.name)
        self.summary = self.dir / 'summary.md'

    def run_gate(self, *args):
        env = {k: v for k, v in os.environ.items() if k != 'GITHUB_STEP_SUMMARY'}
        env['GITHUB_STEP_SUMMARY'] = str(self.summary)
        return subprocess.run([sys.executable, str(GATE), *args], cwd=str(ROOT),
                              capture_output=True, text=True, encoding='utf-8', env=env)

    def fixture(self, payload, name='report.json'):
        path = self.dir / name
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding='utf-8')
        return str(path)

    def finished_summary(self):
        return self.summary.read_text(encoding='utf-8') if self.summary.exists() else ''

    def test_recyclable_candidates_pass_and_render_a_table(self):
        result = self.run_gate('--input', self.fixture(CLEAN))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn('::error', result.stdout)
        summary = self.finished_summary()
        self.assertIn('| safe · 可完全再生 | 1 | 4.0 KB |', summary)
        self.assertIn('| bulky · 体积大 / 需重建 | 1 | 2.0 MB |', summary)
        self.assertIn('合计 2 项', summary)

    def test_sensitive_leftovers_fail_the_build(self):
        result = self.run_gate('--input', self.fixture(SENSITIVE))
        self.assertEqual(result.returncode, 1)
        self.assertIn('::error title=凭据残留::', result.stdout)
        self.assertIn('downloads/_edge-profile', result.stdout)
        self.assertIn('构建失败', result.stderr)
        self.assertIn('**含凭据的路径不得留在工作区', self.finished_summary())

    def test_empty_workspace_is_reported_as_clean(self):
        result = self.run_gate('--input', self.fixture({'root': 'D:/ws', 'group': 'all', 'items': []}))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('没有候选，工作区干净。', result.stdout)

    def test_missing_report_is_a_setup_error(self):
        result = self.run_gate('--input', str(self.dir / 'nope.json'))
        self.assertEqual(result.returncode, 2)
        self.assertIn('无法获取清理清单', result.stderr)

    def test_report_without_required_fields_is_rejected(self):
        broken = {'root': 'D:/ws', 'group': 'all', 'items': [{'group': 'safe', 'path': 'build'}]}
        result = self.run_gate('--input', self.fixture(broken))
        self.assertEqual(result.returncode, 2)
        self.assertIn("缺少字段 ['kind', 'size']", result.stderr)

    def test_non_utf8_console_still_prints_the_report(self):
        # GitHub 的 Windows runner 默认 cp1252；中文摘要不能在编码这一步挂掉。
        env = {k: v for k, v in os.environ.items()
               if k not in ('GITHUB_STEP_SUMMARY', 'PYTHONIOENCODING')}
        env['PYTHONIOENCODING'] = 'cp1252'
        result = subprocess.run([sys.executable, str(GATE), '--input', self.fixture(CLEAN)],
                                cwd=str(ROOT), capture_output=True, text=True,
                                encoding='utf-8', errors='replace', env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('| safe · 可完全再生 |', result.stdout)

    def test_unknown_group_is_rejected(self):
        broken = {'root': 'D:/ws', 'group': 'all',
                  'items': [{'group': 'junk', 'path': 'x', 'size': 1, 'kind': 'file'}]}
        result = self.run_gate('--input', self.fixture(broken))
        self.assertEqual(result.returncode, 2)
        self.assertIn('未知分组 junk', result.stderr)


if __name__ == '__main__':
    unittest.main()
