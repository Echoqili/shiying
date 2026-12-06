"""清理工作区里的可再生构建产物与测试残留；默认只列清单，不加 --apply 绝不删。

分组设计（故意拆开，避免一条命令误伤）：
  safe       可完全再生：字节码缓存、lint/pytest 缓存、PyInstaller 中间目录、历史构建日志、临时压缩包
  bulky      体积大、删掉要重建：发布用虚拟环境、旧打包产物、实测样本视频
  sensitive  含明文登录凭据：Edge profile、会话导出脚本

用法：
  python scripts/clean_workspace.py                          # 列出全部候选，不删
  python scripts/clean_workspace.py --group safe             # 只看某一组
  python scripts/clean_workspace.py --apply                  # 删 safe 组（进回收站）
  python scripts/clean_workspace.py --apply --group bulky    # 删大体积产物
  python scripts/clean_workspace.py --apply --group sensitive --yes   # 删凭据目录
  python scripts/clean_workspace.py --apply --group all --purge --yes # 删除并清空回收站记录
  python scripts/clean_workspace.py --trash-only                     # 只列回收站里本工作区的记录
  python scripts/clean_workspace.py --trash-only --apply             # 只抹这些记录，不动现存文件

关于 --purge：本机（以及多数 Windows 沙箱环境）会把底层删除操作统一重定向到回收站，
所以单纯 rmtree 并不会释放磁盘。--purge 会在删除后接着清掉回收站里对应的 $R/$I 记录，
这才真正腾出空间。不加 --purge 则只移入回收站，可从回收站还原。

关于 --trash-only：有些残留早就从工作区消失了，只剩回收站里的副本，--only 点不到名，
--apply 又会顺带删掉现存的 dist/downloads。--trash-only 只认回收站记录，按工作区前缀匹配，
不进入候选池、不碰任何现存文件。默认只列清单，加 --apply 才抹除。
--limit 用于分轮处理（回收站可能上万条，一次全删既慢又容易被环境的删除限额打断）。

退出码：0 正常；1 有项目删除失败（通常是被进程占用）；2 参数被拒绝。
"""
import argparse
import datetime
import json
import os
import shutil
import string
import struct
import sys
from pathlib import Path

ROOT = Path(os.environ.get('CLEAN_WS_ROOT') or Path(__file__).resolve().parent.parent).resolve()
GROUPS = ('safe', 'bulky', 'sensitive')

# 任何情况下都不碰：源码、运行时依赖、文档、VCS、用户数据与成品
PROTECTED = (
    ROOT / '.git',
    ROOT / '.venv',
    ROOT / 'videodesk',
    ROOT / 'tests',
    ROOT / 'scripts',
    ROOT / 'tools',
    ROOT / 'third_party',
    ROOT / 'assets',
    ROOT / 'licenses',
    ROOT / 'docs',
    Path(os.environ.get('LOCALAPPDATA', Path.home())) / 'Shiying',
    Path.home() / 'Downloads' / '拾影',
)
# 这些目录只用于「别进去找缓存」，不参与删除判定
SKIP_DIRS = {'.git', '.venv', '.cache', 'dist', 'build', 'tools', 'third_party', 'node_modules'}


def du(path):
    """递归统计体积；跳过符号链接与 junction，避免绕进别的盘。"""
    if path.is_file():
        return path.stat().st_size
    total = 0
    for dirpath, dirnames, filenames in os.walk(path, onerror=lambda _: None):
        for name in filenames:
            fp = os.path.join(dirpath, name)
            try:
                if not os.path.islink(fp):
                    total += os.path.getsize(fp)
            except OSError:
                pass
    return total


def human(n):
    for unit in ('B', 'KB', 'MB', 'GB'):
        if n < 1024 or unit == 'GB':
            return f'{n:.0f} {unit}' if unit == 'B' else f'{n:.1f} {unit}'
        n /= 1024
    return f'{n:.1f} GB'


def _positive(raw):
    """argparse 用的正整数校验：--limit 0 会让一轮什么都没做却看起来成功。"""
    value = int(raw)
    if value < 1:
        raise argparse.ArgumentTypeError('必须是 ≥ 1 的整数')
    return value


def rel(path):
    try:
        return str(path.relative_to(ROOT)).replace('\\', '/')
    except ValueError:
        return str(path)


def add(items, group, path, reason):
    """登记一个候选；不存在的路径直接跳过。"""
    if path.exists() and not any(rel(path) == rel(p) for _, p, _ in items):
        items.append((group, path, reason))


def collect():
    items = []

    # ---- safe ----
    for dirpath, dirnames, _ in os.walk(ROOT):
        base = Path(dirpath)
        if base == ROOT:
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in list(dirnames):
            if name == '__pycache__':
                add(items, 'safe', base / name, 'Python 字节码缓存，导入时自动重建')
                dirnames.remove(name)
    add(items, 'safe', ROOT / '.pytest_cache', 'pytest 缓存')
    add(items, 'safe', ROOT / '.ruff_cache', 'ruff 缓存')
    add(items, 'safe', ROOT / 'tests' / '.tmp', '测试用临时目录')
    add(items, 'safe', ROOT / 'build', 'PyInstaller 中间产物，重新打包即生成')

    cache = ROOT / '.cache'
    if cache.is_dir():
        for entry in sorted(cache.iterdir()):
            name = entry.name
            if entry.is_file() and entry.suffix in {'.log', '.zip'}:
                add(items, 'safe', entry, '历史构建日志' if entry.suffix == '.log' else '已解压过的临时安装包')
            elif entry.is_dir() and name in {'installer-output', 'actionlint', 'release-cloud'}:
                add(items, 'safe', entry, '构建/校验临时输出，可重新生成')
            elif entry.is_file() and name.startswith('diagnostic-') and name.endswith('.dll'):
                add(items, 'safe', entry, '打包诊断用的 DLL 副本')

    # ---- bulky（删了要重建，单独一组）----
    add(items, 'bulky', ROOT / '.cache' / 'release-venv', '发布用虚拟环境，重建约 3-5 分钟')
    add(items, 'bulky', ROOT / '.cache' / 'release312-venv', '发布用虚拟环境，重建约 3-5 分钟')
    add(items, 'bulky', ROOT / 'dist' / 'Shiying', '当前打包产物，删了 verify_packaged.py 无法直接跑')
    add(items, 'bulky', ROOT / 'dist' / 'Shiying-1.0.3-local-unverified', '上一轮未验证的打包副本')
    add(items, 'bulky', ROOT / 'dist' / 'release', '1.0.0 历史发布包（zip + 安装器），删了要重新构建')
    add(items, 'bulky', ROOT / 'downloads' / 'site-tests', '多站点实测样本')
    add(items, 'bulky', ROOT / 'downloads' / 'douyin-test', '抖音实测样本')
    add(items, 'bulky', ROOT / 'downloads' / 'douyin-verified', '抖音高码率验证样本（16MB）')

    # ---- sensitive（含凭据）----
    add(items, 'sensitive', ROOT / 'downloads' / '_edge-profile',
        'Edge 调试 profile，含明文 Google Cookie，务必删')
    add(items, 'sensitive', ROOT / 'downloads' / '_save_edge_session.py',
        '一次性会话导出脚本，含账号相关信息')

    # 父目录被整体删除时，去掉已被覆盖的子项：清单不重复，删除也不会二次命中
    return [(g, p, r) for g, p, r in items
            if not any(p != other and other in p.parents for _, other, _ in items)]


def inside(path):
    """只允许删工作区内部的路径，且不能是工作区根。"""
    try:
        real = path.resolve()
        root = ROOT.resolve()
    except OSError:
        return False
    return real != root and root in real.parents


# 这些目录名是纯缓存，嵌在受保护目录里也允许删除（videodesk/__pycache__ 即属此类）
CACHE_NAMES = {'__pycache__', '.pytest_cache', '.ruff_cache', '.mypy_cache', '.tmp'}


def protected(path):
    if path.name in CACHE_NAMES:
        return False
    try:
        real = path.resolve()
    except OSError:
        return True
    for keep in PROTECTED:
        try:
            kept = keep.resolve()
        except OSError:
            continue
        if real == kept or kept in real.parents:
            return True
    return False


def _trash_key(value):
    """统一成小写正斜杠路径，Windows 路径大小写与分隔符都不敏感。"""
    return str(value).rstrip('\\/').replace('\\', '/').lower()


def _parse_index(raw):
    """解析 $I 索引内容，返回原始路径；格式不符返回 None。

    $I 文件（Win10/11 v2）布局：0-8 版本号(=2)、8-16 原大小、16-24 删除时间(FILETIME)、
    24-28 文件名字符数、28 起 UTF-16LE 原始路径。注意开头不是字面 '$I'。
    """
    if len(raw) < 28 or struct.unpack('<Q', raw[0:8])[0] != 2:
        return None
    chars = struct.unpack('<I', raw[24:28])[0]
    if len(raw) != 28 + chars * 2:
        return None
    try:
        return raw[28:].decode('utf-16-le').rstrip('\x00')
    except UnicodeDecodeError:
        return None


def _trash_entries():
    """产出回收站里的 (原始路径, $I 索引, $R 数据)。"""
    for letter in string.ascii_uppercase:
        root = Path(f'{letter}:/$Recycle.Bin')
        try:
            if not root.is_dir():
                continue
            sids = list(root.iterdir())
        except OSError:
            continue
        for sid in sids:
            if not sid.is_dir():
                continue
            for index in sid.glob('$I*'):
                try:
                    original = _parse_index(index.read_bytes())
                except OSError:
                    continue
                if original is None:
                    continue
                yield original, index, sid / ('$R' + index.name[2:])


FILETIME_EPOCH = 11644473600  # 1601-01-01 到 1970-01-01 的秒数，$I 里存的是 FILETIME


def _index_deleted(raw):
    """从 $I 里取出删除时间；为 0、越界或长度不足返回 None。"""
    if len(raw) < 24:
        return None
    stamp = struct.unpack('<Q', raw[16:24])[0]
    if not stamp:
        return None
    try:
        return datetime.datetime.fromtimestamp(stamp / 10 ** 7 - FILETIME_EPOCH)
    except (OverflowError, OSError, ValueError):
        return None


def _trash_victims(paths):
    """产出回收站中落在这些路径之下的记录：(原始路径, $I 索引, $R 数据)。"""
    wanted = [_trash_key(Path(p).resolve()) for p in paths]  # 回收站记的是绝对路径
    for original, index, payload in _trash_entries():
        key = _trash_key(original)
        if any(key == w or key.startswith(w + '/') for w in wanted):
            yield original, index, payload


def trash_records(paths=None):
    """列出这些路径（默认工作区根）在回收站中的记录，含体积与删除时间。

    $R 已不在的孤儿记录 size 为 0、alive 为假：只剩一条 $I 索引可收。
    """
    records = []
    for original, index, payload in _trash_victims(paths or [ROOT]):
        try:
            raw = index.read_bytes()
        except OSError:
            raw = b''
        alive = payload.exists()
        records.append({'path': original, 'size': du(payload) if alive else 0,
                        'deleted': _index_deleted(raw), 'alive': alive,
                        'payload': payload, 'index': index})
    return records


def empty_trash_for(paths, limit=None):
    """抹掉这些路径（含其子项）在回收站中的记录，返回 (条数, 释放字节)。

    只处理点名的路径，绝不整站清空；孤儿记录（$R 已不在）也顺手收掉索引。
    limit 限制本轮处理的记录条数——注意一条记录可能是个大目录，
    所以限制的是记录数，不是目录内部的文件数。给了 limit 时优先挑体积最大的，
    因为每轮的操作数有限，先吃大的才划算。
    """
    rows = []
    for original, index, payload in _trash_victims(paths):
        alive = payload.exists()
        rows.append({'path': str(original), 'index': index, 'payload': payload,
                     'size': du(payload) if alive else 0})
    if not rows:
        return 0, 0

    rows.sort(key=lambda r: (len(r['path']), r['path']))  # 先删父目录，避免留下孤儿
    if limit is not None:
        rows = sorted(rows, key=lambda r: -r['size'])[:max(limit, 0)]
        rows.sort(key=lambda r: (len(r['path']), r['path']))

    dirs = [r['payload'] for r in rows if r['payload'].is_dir()]
    freed = 0
    for r in rows:
        if not r['payload'].exists():
            continue
        if any(other != r['payload'] and other in r['payload'].parents for other in dirs):
            continue  # 已被上层目录统计过
        freed += r['size']

    count = 0
    for r in rows:
        payload, index = r['payload'], r['index']
        try:
            if payload.exists():
                if payload.is_dir():
                    shutil.rmtree(payload)
                else:
                    payload.unlink()
            if index.exists():
                index.unlink()
            count += 1
        except OSError:
            continue
    return count, freed


def remove(path, purge):
    if purge:
        # 底层删除在本环境会落到回收站，真正的释放由调用方的 empty_trash_for 完成
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()
        return 'deleted'
    try:
        from send2trash import send2trash
    except ImportError:
        raise RuntimeError('未安装 send2trash，改用 --purge 并清空回收站') from None
    send2trash(str(path))
    return 'recycle bin'


def trash_only(args):
    """--trash-only 的实现：只处理本工作区在回收站里的记录，不碰现存文件。"""
    records = trash_records()
    total = sum(r['size'] for r in records)

    if args.json:
        payload = {
            'root': str(ROOT), 'trash_only': True, 'total_size': total,
            'records': [{'path': r['path'], 'size': r['size'], 'alive': r['alive'],
                         'deleted': r['deleted'].isoformat() if r['deleted'] else None}
                        for r in records],
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    mode = '抹除回收站记录（不可恢复）' if args.apply else '只列清单（未抹除任何记录）'
    print(f'工作区: {ROOT}')
    print(f'模式: {mode} | 回收站记录: {len(records)} 条 · {human(total)}\n')
    if not records:
        print('回收站里没有本工作区的记录，已经干净。')
        return 0

    shown = sorted(records, key=lambda r: -r['size'])[:15]
    print(f'{"删除时间":<18}{"体积":>10}  原始路径')
    for r in shown:
        when = r['deleted'].strftime('%Y-%m-%d %H:%M') if r['deleted'] else '未知'
        note = '' if r['alive'] else '  [仅索引，数据已不在]'
        print(f'{when:<18}{human(r["size"]):>10}  {r["path"]}{note}')
    if len(records) > len(shown):
        print(f'  …… 其余 {len(records) - len(shown)} 条略')

    if not args.apply:
        print('\n以上仅为回收站记录清单，现存文件与回收站都没有被改动；加 --apply 才会抹除。')
        return 0

    count, freed = empty_trash_for([ROOT], limit=args.limit)
    print(f'\n抹除回收站记录 {count} 条，释放 {human(freed)}')
    left = len(records) - count
    if left > 0 and args.limit is not None:
        print(f'仍有约 {left} 条未处理：--limit 每轮只处理 {args.limit} 条，再跑一次接着删。')
    elif left > 0:
        print(f'仍有 {left} 条未能抹除，多半被进程占用或权限不足。', file=sys.stderr)
        return 1
    return 0


def main():
    parser = argparse.ArgumentParser(description='列出或清理工作区构建产物（默认只列不删）')
    parser.add_argument('--group', default=None, choices=(*GROUPS, 'all'),
                        help='只处理某一组；列表中默认 all，删除时默认 safe')
    parser.add_argument('--apply', action='store_true', help='真正执行删除，默认走回收站')
    parser.add_argument('--purge', action='store_true',
                        help='配合 --apply：删完再抹掉回收站记录，真正释放磁盘')
    parser.add_argument('--trash-only', action='store_true',
                        help='只处理回收站里本工作区的残留记录，不碰现存文件；默认只列清单')
    parser.add_argument('--limit', type=_positive, default=None, metavar='N',
                        help='配合 --trash-only --apply：本轮最多抹除 N 条记录')
    parser.add_argument('--yes', action='store_true', help='删除 sensitive 组时必须显式确认')
    parser.add_argument('--min-size', type=int, default=0, metavar='BYTES', help='忽略小于该体积的项目')
    parser.add_argument('--only', action='append', metavar='PATH',
                        help='只处理指定路径（相对工作区，可重复），仍受保护校验与 --yes 约束')
    parser.add_argument('--json', action='store_true', help='输出 JSON，便于接入 CI')
    args = parser.parse_args()

    if args.trash_only:
        # 这条支路不读候选池，混进分组/点名参数只会让人以为它也在管现存文件
        clashes = [flag for flag, given in (('--group', args.group is not None),
                                           ('--only', bool(args.only)),
                                           ('--purge', args.purge),
                                           ('--min-size', args.min_size),
                                           ('--yes', args.yes)) if given]
        if clashes:
            print(f'--trash-only 不接受 {", ".join(clashes)}：'
                  '它只处理回收站记录，与现存文件的分组/点名无关。', file=sys.stderr)
            return 2
        return trash_only(args)

    if args.purge and not args.apply:
        print('--purge 只配合 --apply 使用；当前什么也没做。', file=sys.stderr)
        return 2

    group = args.group or ('safe' if args.apply else 'all')
    if args.only and not args.group:
        group = 'all'  # 显式点名路径时，不再套用「--apply 默认 safe」的限制

    items = [(g, p, r) for g, p, r in collect() if group == 'all' or g == group]
    rows = []
    for g, p, reason in items:
        size = du(p)
        if size < args.min_size:
            continue
        rows.append({'group': g, 'path': rel(p), 'abs': str(p), 'size': size,
                     'size_text': human(size), 'kind': 'dir' if p.is_dir() else 'file',
                     'reason': reason, 'mtime': p.stat().st_mtime})
    rows.sort(key=lambda r: (GROUPS.index(r['group']), -r['size']))

    if args.only:
        def norm(raw):
            path = Path(os.path.normpath(raw))
            if path.is_absolute():
                return rel(path.resolve())
            text = path.as_posix()
            while text.startswith('./'):  # 只剥前导 ./，不能碰 .cache 这类隐藏目录名
                text = text[2:]
            return text

        available = {r['path']: r for r in rows}
        picked, unknown = [], []
        for raw in args.only:
            item = available.get(norm(raw))
            if item is None:
                unknown.append(raw)
            elif item not in picked:
                picked.append(item)
        if unknown:
            print(f'忽略：不在候选池中的路径 {unknown}', file=sys.stderr)
        rows = sorted(picked, key=lambda r: -r['size'])
        if not rows:
            print('点名的路径一个都没匹配上，什么也没做。', file=sys.stderr)
            return 2

    if args.json and not args.apply:
        print(json.dumps({'root': str(ROOT), 'group': group, 'items': rows}, ensure_ascii=False, indent=2))
        return 0

    totals = {g: sum(r['size'] for r in rows if r['group'] == g) for g in GROUPS}
    print(f'工作区: {ROOT}')
    mode = '只列清单（未删除任何文件）' if not args.apply else ('删除 + 抹回收站' if args.purge else '删除（进回收站）')
    print(f'模式: {mode} | 分组: {group}\n')
    for g in GROUPS:
        bucket = [r for r in rows if r['group'] == g]
        if not bucket:
            continue
        label = {'safe': '可完全再生', 'bulky': '体积大 / 需重建', 'sensitive': '含明文凭据'}[g]
        print(f'== {g} · {label} · {len(bucket)} 项 · {human(totals[g])} ==')
        for r in bucket:
            print(f"  {r['size_text']:>9}  {r['kind']:<4}  {r['path']:<48}  {r['reason']}")
        print()
    if rows:
        print(f'合计 {len(rows)} 项，{human(sum(totals.values()))}')
    else:
        print('没有匹配的候选，工作区已经是干净的。')
        return 0

    if not args.apply:
        print('\n以上仅为清单。确认无误后再加 --apply 执行；加 --purge 才会连回收站记录一并抹掉。')
        return 0

    # 凭据类项目无论用哪个分组都要求显式 --yes，否则整批剔除而不是部分误删
    if not args.yes:
        held = [r for r in rows if r['group'] == 'sensitive']
        if held:
            rows = [r for r in rows if r['group'] != 'sensitive']
            print(f'已跳过 sensitive 组 {len(held)} 项：含登录凭据，需加 --yes 才删。\n', file=sys.stderr)
            if not rows:
                return 2

    failed = 0
    deleted = []
    for r in rows:
        path = Path(r['abs'])
        if not inside(path) or protected(path):
            print(f"  SKIP  {r['path']}  (受保护路径)", file=sys.stderr)
            failed += 1
            continue
        try:
            how = remove(path, args.purge)
            deleted.append(path)
            print(f'  OK    {r["path"]}  -> {how}')
        except Exception as exc:  # 多半是文件被占用，比如 Edge 还开着
            print(f'  FAIL  {r["path"]}  {exc}', file=sys.stderr)
            failed += 1

    if args.purge and deleted:
        count, freed = empty_trash_for(deleted)
        print(f'\n回收站同步清理：抹掉 {count} 条记录，释放 {human(freed)}')
        if count == 0:
            print('  提示：回收站里没找到对应记录，可能已被系统或其它工具提前清理。', file=sys.stderr)

    print(f'\n完成：成功 {len(rows) - failed}，失败 {failed}')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
