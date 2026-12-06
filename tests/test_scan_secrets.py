"""Tests for scripts/scan_secrets.py.

The scanner is a CI gate, so two things matter most: it must catch real jars/keys,
and it must not fire on this repo's own source — `verify_packaged.py` and
`test_netscape.py` both build cookie files at runtime and mention the magic header.
"""
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
SCANNER = ROOT / 'scripts' / 'scan_secrets.py'

JAR = '\n'.join([
    '# Netscape HTTP Cookie File',
    '\t'.join(('.youtube.com', 'TRUE', '/', 'TRUE', '1700000000', 'SID', 'secret-value')),
    '\t'.join(('#HttpOnly_.youtube.com', 'TRUE', '/', 'TRUE', '1700000000', 'HSID', 'other')),
]) + '\n'

SOURCE_MENTIONING_HEADER = "\n".join([
    "COOKIE_TEXT = ('# Netscape HTTP Cookie File\\n'",
    "               + '\\t'.join(('.youtube.com', 'TRUE', '/', 'TRUE', '0', 'SID', 'v')))",
]) + "\n"

PRIVATE_KEY = '\n'.join([
    '-----BEGIN RSA PRIVATE KEY-----',
    'MIIEowIBAAKCAQEA0000000000000000000000000000000000000000000000',
    '-----END RSA PRIVATE KEY-----',
]) + '\n'


def load_module():
    spec = importlib.util.spec_from_file_location('scan_secrets_under_test', SCANNER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Fixture(unittest.TestCase):
    """共用夹具：一个临时目录 + 一份独立导入的扫描器模块。"""

    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.root = Path(self._temp.name).resolve()
        self.mod = load_module()

    def write(self, name, text, encoding='utf-8'):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(text, bytes):
            path.write_bytes(text)
        else:
            path.write_text(text, encoding=encoding)
        return path

    def findings(self):
        _, found = self.mod.scan(self.root)
        return found

    def rules(self):
        return [item['rule'] for item in self.findings()]


class ScannerTests(Fixture):
    # ---- 命中项 ----

    def test_cookie_jar_is_flagged_at_the_header_line(self):
        self.write('downloads/youtube-cookies.txt', JAR)
        self.assertEqual(self.findings(),
                         [{'path': 'downloads/youtube-cookies.txt', 'line': 1, 'rule': 'cookie-jar'}])

    def test_private_key_is_flagged(self):
        self.write('keys/deploy.pem', PRIVATE_KEY)
        found = self.findings()
        self.assertEqual({item['rule'] for item in found}, {'key-file', 'private-key'})
        self.assertEqual([item['line'] for item in found if item['rule'] == 'private-key'], [1])

    def test_session_dump_is_flagged(self):
        payload = {'user_agent': 'UA', 'cookies': [{'name': 'SID', 'value': 'x', 'domain': '.youtube.com'}]}
        self.write('downloads/youtube-session.json', json.dumps(payload))
        self.assertEqual(self.rules(), ['session-dump'])

    def test_env_with_a_real_secret_is_flagged(self):
        self.write('.env', 'DEBUG=1\nAPI_TOKEN = "abcdef1234567890"\n')
        found = self.findings()
        self.assertEqual([(item['rule'], item['line']) for item in found], [('env-secret', 2)])

    # ---- 不该命中的情况 ----

    def test_source_quoting_the_header_is_not_flagged(self):
        # 与 scripts/verify_packaged.py、tests/test_netscape.py 的真实写法一致。
        self.write('scripts/verify_packaged.py', SOURCE_MENTIONING_HEADER)
        self.assertEqual(self.findings(), [])

    def test_plain_json_is_not_flagged(self):
        self.write('config/app.json', json.dumps({'cookies': True, 'count': 3}))
        self.assertEqual(self.findings(), [])

    def test_env_example_is_skipped(self):
        self.write('.env.example', 'API_TOKEN=your_token_here\n')
        self.assertEqual(self.findings(), [])

    def test_placeholder_values_are_not_treated_as_secrets(self):
        self.write('.env', 'API_TOKEN=changeme\nexport SECRET=<YOUR_SECRET>\n')
        self.assertEqual(self.findings(), [])

    def test_binary_files_skip_content_rules(self):
        self.write('downloads/blob.bin', b'\x00' * 32 + JAR.encode())
        self.assertEqual(self.findings(), [])

    def test_files_over_the_size_cap_are_only_checked_by_name(self):
        with patch.object(self.mod, 'MAX_BYTES', 64):
            self.write('downloads/big.txt', JAR * 10)
            self.assertEqual(self.findings(), [])

    def test_scan_root_decides_what_is_in_scope(self):
        # 仓库根不用管 tests/.tmp（git 模式按 .gitignore 排除）；直接指到子目录时才看得见。
        self.write('tests/.tmp/probe/cookies.txt', JAR)
        self.assertEqual(self.findings(), [], 'git 模式不应扫到被忽略的目录')
        _, found = self.mod.scan(self.root / 'tests' / '.tmp')
        self.assertEqual([item['path'] for item in found], ['probe/cookies.txt'])


class CliTests(Fixture):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, str(SCANNER), *args], cwd=str(ROOT),
                              capture_output=True, text=True, encoding='utf-8')

    def test_clean_directory_exits_zero(self):
        self.write('docs/readme.md', '# hello\n')
        result = self.run_cli('--root', str(self.root))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('未发现疑似凭据泄漏', result.stdout)

    def test_findings_exit_one_and_annotate_the_path(self):
        self.write('downloads/x-cookies.txt', JAR)
        result = self.run_cli('--root', str(self.root))
        self.assertEqual(result.returncode, 1)
        self.assertIn('downloads/x-cookies.txt', result.stdout)
        self.assertIn('::error title=凭据泄漏,file=downloads/x-cookies.txt,line=1::', result.stdout)
        self.assertNotIn('secret-value', result.stdout, '命中内容不得回显到日志')

    def test_json_output_is_machine_readable(self):
        self.write('downloads/x-cookies.txt', JAR)
        result = self.run_cli('--root', str(self.root), '--json')
        self.assertEqual(result.returncode, 1)
        payload = json.loads(result.stdout)
        self.assertEqual(payload['scanned'], 1)
        self.assertEqual(payload['findings'][0]['rule'], 'cookie-jar')

    def test_missing_root_is_a_usage_error(self):
        result = self.run_cli('--root', str(self.root / 'nope'))
        self.assertEqual(result.returncode, 2)
        self.assertIn('扫描目录不存在', result.stderr)


if __name__ == '__main__':
    unittest.main()
