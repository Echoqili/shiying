"""扫描工作区里疑似泄漏的登录凭据；只报告，绝不修改或删除任何文件。

与 clean_workspace.py 的分工：
  clean_workspace.py  按固定白名单找「该被清理的路径」（Edge profile、会话导出脚本）
  scan_secrets.py     按内容结构找「无论叫什么名字都不该进仓库的数据」

判定刻意只看结构、不看关键字出现在哪。源码里写着 '# Netscape HTTP Cookie File\\n'
不会命中，只有整行就是该头、后面还跟着 7 列制表符数据行时才判定为 cookie jar；
否则 scripts/verify_packaged.py、tests/test_netscape.py 这类「自己造测试 cookie」的
文件会被误杀，门禁也就没法用了。

扫描范围优先用 git 回答（已跟踪 + 未忽略的未跟踪文件），这样既不会重复扫已忽略的
dist/build/.venv，也不会漏掉「还没 git add 但迟早会被提交」的新文件；非 git 目录
退回遍历。

用法：
  python scripts/scan_secrets.py                # 扫描仓库
  python scripts/scan_secrets.py --root .       # 指定目录
  python scripts/scan_secrets.py --json         # 机器可读

退出码：0 未发现；1 发现疑似泄漏；2 参数或目录不合法。
"""
import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAX_BYTES = 2 * 1024 * 1024  # cookie jar / 会话转储都远小于此，超出的当二进制跳过
SKIP_DIRS = {'.git', '.venv', '.cache', 'dist', 'build', 'tools', 'third_party',
             'node_modules', '__pycache__', '.pytest_cache', '.ruff_cache', '.mypy_cache',
             '.tmp'}  # .tmp 是测试临时目录，夹具在那里生成属正常
COOKIE_HEADER = '# Netscape HTTP Cookie File'
KEY_SUFFIXES = {'.pem', '.key', '.p12', '.pfx', '.jks', '.keystore'}
KEY_NAMES = {'id_rsa', 'id_dsa', 'id_ecdsa', 'id_ed25519', '.netrc', '_netrc'}
PLACEHOLDERS = ('your', 'xxx', 'changeme', 'change-me', 'placeholder', '<', '${', 'example', 'dummy')
SECRET_WORDS = re.compile(r'SECRET|TOKEN|PASSWORD|PASSWD|API_?KEY|COOKIE|SESSION', re.I)
RULES = {
    'cookie-jar': 'Netscape Cookie 文件（头 + 制表符数据行）',
    'private-key': '私钥内容',
    'session-dump': '会话转储 JSON（cookies 带 name/value）',
    'env-secret': '.env 中的密钥赋值',
    'key-file': '私钥/证书文件名',
}


def _force_utf8():
    """GitHub 的 Windows runner 控制台默认 cp1252，中文告警会抛 UnicodeEncodeError。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8')
        except (AttributeError, OSError, ValueError):
            pass


def _git_files(root):
    """git 可用时只返回「会进仓库的文件」，否则返回 None 让调用方退回遍历。"""
    try:
        proc = subprocess.run(['git', 'ls-files', '-z', '--cached', '--others', '--exclude-standard'],
                              cwd=str(root), capture_output=True)
    except OSError:
        return None
    if proc.returncode != 0:
        return None
    names = [os.fsdecode(chunk) for chunk in proc.stdout.split(b'\0') if chunk]
    return [root / name for name in names]


def _walk_files(root):
    for dirpath, dirnames, filenames in os.walk(root, onerror=lambda _: None):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            yield Path(dirpath) / name


def iter_files(root):
    listed = _git_files(root)
    source = listed if listed is not None else _walk_files(root)
    seen = set()
    for path in source:
        try:
            if path.is_symlink() or not path.is_file() or path in seen:
                continue
            seen.add(path)
        except OSError:
            continue
        yield path


def _is_cookie_row(text):
    """域名 标记 路径 是否加密 过期时间 名字 值 —— 七列齐备才算数据行。"""
    if text.startswith('#') and not text.startswith('#HttpOnly_'):
        return False
    fields = text.split('\t')
    if len(fields) < 7:
        return False
    domain, flag, _path, _secure, expiry, name, _value = fields[:7]
    if not domain.strip() or not name.strip():
        return False
    if not expiry.strip().lstrip('-').isdigit():
        return False
    return flag.strip().upper() in {'TRUE', 'FALSE'}


def _line_of_cookie_jar(lines):
    for index, line in enumerate(lines):
        if line.strip() != COOKIE_HEADER:
            continue
        for follow in lines[index + 1:]:
            if _is_cookie_row(follow.strip()):
                return index + 1
        return None
    return None


def _line_of_private_key(lines):
    for index, line in enumerate(lines, 1):
        text = line.strip()
        if text.startswith('-----BEGIN') and 'PRIVATE KEY-----' in text:
            return index
    return None


def _is_session_dump(text):
    """JSON 会话转储：cookies 是带 name/value 的对象数组。普通配置 JSON 不会命中。"""
    try:
        data = json.loads(text)
    except ValueError:
        return False
    if not isinstance(data, dict):
        return False
    for key in ('cookies', 'cookie'):
        value = data.get(key)
        if isinstance(value, list) and any(
                isinstance(item, dict) and 'name' in item and 'value' in item for item in value):
            return True
    return False


def _line_of_env_secret(path, lines):
    name = path.name.lower()
    if name != '.env' and not name.startswith('.env.'):
        return None
    if name.endswith(('.example', '.sample', '.template', '.dist')):
        return None
    for index, line in enumerate(lines, 1):
        text = line.strip()
        if not text or text.startswith('#') or '=' not in text:
            continue
        key, _, value = text.partition('=')
        if not SECRET_WORDS.search(key):
            continue
        value = value.strip().strip('"\'')
        if len(value) < 8 or any(token in value.lower() for token in PLACEHOLDERS):
            continue
        return index
    return None


def _rel(path, root):
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


def inspect(path, root):
    findings = []
    rel = _rel(path, root)
    name = path.name.lower()
    if name in KEY_NAMES or path.suffix.lower() in KEY_SUFFIXES:
        findings.append({'path': rel, 'line': None, 'rule': 'key-file'})

    try:
        if path.stat().st_size > MAX_BYTES:
            return findings
        raw = path.read_bytes()
    except OSError:
        return findings
    if b'\x00' in raw[:4096]:  # 二进制只看文件名规则
        return findings

    text = raw.decode('utf-8', 'replace')
    lines = text.splitlines()

    line = _line_of_cookie_jar(lines)
    if line:
        findings.append({'path': rel, 'line': line, 'rule': 'cookie-jar'})
    line = _line_of_private_key(lines)
    if line:
        findings.append({'path': rel, 'line': line, 'rule': 'private-key'})
    if path.suffix.lower() == '.json' and _is_session_dump(text):
        findings.append({'path': rel, 'line': None, 'rule': 'session-dump'})
    line = _line_of_env_secret(path, lines)
    if line:
        findings.append({'path': rel, 'line': line, 'rule': 'env-secret'})
    return findings


def scan(root):
    """返回 (扫描文件数, 发现项)。"""
    root = Path(root).resolve()
    files = list(iter_files(root))
    findings = []
    for path in files:
        findings.extend(inspect(path, root))
    findings.sort(key=lambda item: (item['path'], item['line'] or 0))
    return len(files), findings


def main(argv=None):
    _force_utf8()
    parser = argparse.ArgumentParser(description='扫描疑似泄漏的登录凭据（只报告，不改文件）')
    parser.add_argument('--root', default=str(ROOT), help='扫描目录，默认仓库根')
    parser.add_argument('--json', action='store_true', help='输出 JSON')
    args = parser.parse_args(argv)

    root = Path(args.root).resolve()
    if not root.is_dir():
        print(f'::error title=secret-scan::扫描目录不存在：{root}', file=sys.stderr)
        return 2

    scanned, findings = scan(root)
    if args.json:
        print(json.dumps({'root': str(root), 'scanned': scanned, 'findings': findings},
                         ensure_ascii=False, indent=2))
        return 1 if findings else 0

    print(f'扫描 {scanned} 个文件。')
    if not findings:
        print('未发现疑似凭据泄漏。')
        return 0

    print(f'发现 {len(findings)} 处疑似凭据泄漏（只报位置，不打印命中内容）：\n')
    for item in findings:
        where = item['path'] if item['line'] is None else f"{item['path']}:{item['line']}"
        print(f"  {where}  {RULES[item['rule']]}")

    print()
    for item in findings:
        loc = f"file={item['path']}" + (f",line={item['line']}" if item['line'] else '')
        print(f"::error title=凭据泄漏,{loc}::{RULES[item['rule']]}")
    print('命中项不得提交；若确是测试数据，请改成运行时在临时目录生成。', file=sys.stderr)
    return 1


if __name__ == '__main__':
    sys.exit(main())
