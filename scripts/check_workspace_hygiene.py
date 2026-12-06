"""CI 门禁：消费 clean_workspace.py --json 的输出，生成 Job Summary，并拦截凭据类残留。

为什么单独成脚本：--json 是给机器读的，CI 里除了展示还需要「判定」——
含凭据的路径一旦出现在工作区（误提交、误解压），必须让构建失败，而不是只在日志里列一行。

用法：
  python scripts/check_workspace_hygiene.py                       # 直接调用清理脚本（CI 用法）
  python scripts/check_workspace_hygiene.py --input report.json    # 读现成 JSON，便于本地复现
  python scripts/check_workspace_hygiene.py --summary out.md       # 指定摘要文件

摘要默认写入 $GITHUB_STEP_SUMMARY（本地无该变量则只打印到 stdout）。

退出码：0 通过（允许存在可再生的候选）；1 发现 sensitive 组项；2 拿不到合法 JSON。
"""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLEANER = ROOT / 'scripts' / 'clean_workspace.py'
GROUPS = ('safe', 'bulky', 'sensitive')
LABELS = {'safe': '可完全再生', 'bulky': '体积大 / 需重建', 'sensitive': '含明文凭据'}
REQUIRED = {'group', 'path', 'size', 'kind'}


def _human(size):
    """与 clean_workspace.human 保持一致；不跨脚本导入，避免依赖运行目录。"""
    for unit in ('B', 'KB', 'MB', 'GB'):
        if size < 1024 or unit == 'GB':
            return f'{size:.0f} {unit}' if unit == 'B' else f'{size:.1f} {unit}'
        size /= 1024
    return f'{size:.1f} GB'


def _force_utf8_output():
    """GitHub 的 Windows runner 控制台默认 cp1252，直接打印中文会抛 UnicodeEncodeError。

    这里主动把 stdout/stderr 切成 UTF-8，不依赖 workflow 里设 PYTHONIOENCODING。
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8')
        except (AttributeError, OSError, ValueError):
            pass  # 极少数被替换过的流不支持重配置，此时沿用原编码即可


def load_payload(input_path=None):
    """返回解析后的报告；取不到或结构不符抛 ValueError。"""
    if input_path:
        raw = Path(input_path).read_text(encoding='utf-8')
    else:
        # 子进程同样固定 UTF-8，否则 --json 里的中文在 cp1252 下会编码失败。
        env = {**os.environ, 'PYTHONIOENCODING': 'utf-8'}
        proc = subprocess.run([sys.executable, str(CLEANER), '--json'], env=env,
                              cwd=str(ROOT), capture_output=True, text=True, encoding='utf-8')
        if proc.returncode != 0:
            raise ValueError(f'clean_workspace.py --json 退出码 {proc.returncode}：{proc.stderr.strip()}')
        raw = proc.stdout

    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f'输出不是合法 JSON（{exc}）') from None

    items = payload.get('items') if isinstance(payload, dict) else None
    if not isinstance(items, list):
        raise ValueError('JSON 缺少 items 列表')

    for item in items:
        missing = REQUIRED - set(item)
        if missing:
            raise ValueError(f"条目缺少字段 {sorted(missing)}：{item.get('path', item)}")
        if item['group'] not in GROUPS:
            raise ValueError(f"未知分组 {item['group']}：{item['path']}")
    return payload


def summarise(payload):
    """生成 Markdown 摘要，返回 (markdown, sensitive 条目)。"""
    items = payload['items']
    lines = ['### 工作区清理候选', '', f"根目录：`{payload.get('root', '?')}`", '']
    if not items:
        lines.append('没有候选，工作区干净。')
    else:
        lines += ['| 分组 | 项数 | 体积 | 明细 |', '|---|---:|---:|---|']
        for group in GROUPS:
            bucket = [i for i in items if i['group'] == group]
            if not bucket:
                continue
            detail = '、'.join(f"`{i['path']}`" for i in bucket[:5])
            if len(bucket) > 5:
                detail += f' 等 {len(bucket)} 项'
            lines.append(f"| {group} · {LABELS[group]} | {len(bucket)} | "
                         f"{_human(sum(i['size'] for i in bucket))} | {detail} |")
        lines += ['', f"合计 {len(items)} 项，{_human(sum(i['size'] for i in items))}。"]

    sensitive = [i for i in items if i['group'] == 'sensitive']
    if sensitive:
        lines += ['', '**含凭据的路径不得留在工作区，本次构建已判定失败。**']
    return '\n'.join(lines), sensitive


def main():
    _force_utf8_output()
    parser = argparse.ArgumentParser(description='校验 clean_workspace.py --json 输出并在 CI 中做门禁')
    parser.add_argument('--input', metavar='FILE', help='读取现成的 JSON，而不是调用清理脚本')
    parser.add_argument('--summary', metavar='FILE', help='写入 Markdown 摘要（默认 $GITHUB_STEP_SUMMARY）')
    args = parser.parse_args()

    try:
        payload = load_payload(args.input)
    except (OSError, ValueError) as exc:
        print(f'::error title=hygiene::无法获取清理清单：{exc}', file=sys.stderr)
        return 2

    markdown, sensitive = summarise(payload)
    print(markdown)

    target = args.summary or os.environ.get('GITHUB_STEP_SUMMARY')
    if target:
        with open(target, 'a', encoding='utf-8') as handle:
            handle.write(markdown + '\n')

    if sensitive:
        for item in sensitive:
            print(f"::error title=凭据残留::工作区出现含凭据的路径 {item['path']}")
        print(f'发现 {len(sensitive)} 项含凭据残留，构建失败。', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
