"""Live two-round verification for the video-id dedup path.

Round 1 downloads the sample video over the network.
Round 2 re-adds the same URL and must short-circuit onto the existing file
without opening a downloader at all.

Exit codes
  0  both rounds verified
  2  YouTube is still rate-limiting this IP (HTTP 429 / bot check); retry later
  1  real failure, see the printed reason

Usage:
  .venv/Scripts/python.exe scripts/verify_dedup_live.py
  .venv/Scripts/python.exe scripts/verify_dedup_live.py --keep
"""

import argparse
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from videodesk import engine  # noqa: E402
from videodesk.core import DEFAULTS, new_task  # noqa: E402

SAMPLE = 'https://www.youtube.com/watch?v=jNQXAC9IVRw'
# Markers that mean "the site is throttling us", not "our code is broken".
THROTTLE_MARKERS = ('429', 'too many requests', 'sign in to confirm', 'not a bot', 'sorry/index')
# Round 2 only reads local files; anything above this means it went online.
ROUND2_BUDGET_SECONDS = 3.0


def is_throttled(message):
    text = (message or '').lower()
    return any(marker in text for marker in THROTTLE_MARKERS)


def collect(out):
    return sorted(p for p in out.iterdir() if p.is_file())


def run_round(round_no, url, settings, out):
    """Run one download() call, optionally forbidding any downloader creation."""
    events = []
    original_builder = engine.build_downloader
    if round_no == 2:
        def forbidden(*args, **kwargs):
            raise AssertionError('第二轮创建了 downloader：说明没走复用路径')
        engine.build_downloader = forbidden
    started = time.monotonic()
    try:
        records = engine.download(
            new_task(url, settings, quality='best'),
            settings,
            lambda kind, **data: events.append((kind, data)),
        )
    except AssertionError:
        raise
    except Exception as error:  # noqa: BLE001 - reported to the caller verbatim
        elapsed = time.monotonic() - started
        return {'ok': False, 'elapsed': elapsed, 'error': f'{type(error).__name__}: {error}'}
    finally:
        engine.build_downloader = original_builder
    elapsed = time.monotonic() - started
    reused = any(kind == 'log' and '复用' in str(data.get('detail', '')) for kind, data in events)
    return {'ok': True, 'elapsed': elapsed, 'records': records, 'reused': reused,
            'files': collect(out)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--keep', action='store_true', help='保留下载目录，便于人工检查')
    parser.add_argument('--output', default=str(ROOT / 'downloads' / 'dedup-live'))
    args = parser.parse_args()

    out = Path(args.output)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    settings = DEFAULTS | {'output': str(out)}

    try:
        print(f'[1/2] 首次下载 {SAMPLE}', flush=True)
        first = run_round(1, SAMPLE, settings, out)
        if not first['ok']:
            if is_throttled(first['error']):
                print(f'THROTTLED: {first["error"][:200]}', flush=True)
                print('结果: YouTube 仍在限流本机 IP，稍后重试。', flush=True)
                return 2
            print(f'FAIL 首轮下载: {first["error"][:400]}', flush=True)
            return 1
        files = first['files']
        print(f'  完成 {first["elapsed"]:.1f}s，记录 {len(first["records"])}，目录 {len(files)} 个文件', flush=True)
        for path in files:
            print(f'    {path.name} ({path.stat().st_size} 字节)', flush=True)
        if not files:
            print('FAIL 首轮没有产出文件。', flush=True)
            return 1

        print('[2/2] 重复添加同一链接（禁止创建 downloader）', flush=True)
        second = run_round(2, SAMPLE, settings, out)
        if not second['ok']:
            print(f'FAIL 第二轮: {second["error"][:400]}', flush=True)
            return 1
        print(f'  完成 {second["elapsed"]:.2f}s，记录 {len(second["records"])}，目录 {len(second["files"])} 个文件', flush=True)

        problems = []
        if second['elapsed'] > ROUND2_BUDGET_SECONDS:
            problems.append(f'第二轮耗时 {second["elapsed"]:.2f}s 超过 {ROUND2_BUDGET_SECONDS}s，疑似走了网络')
        if len(second['files']) != len(files):
            problems.append(f'目录文件数从 {len(files)} 变成 {len(second["files"])}，出现了副本')
        if not second['reused']:
            problems.append('第二轮没有发出"复用"日志，无法确认命中预检')
        if problems:
            for item in problems:
                print(f'FAIL {item}', flush=True)
            return 1

        print('结果: PASS 两轮实测通过（第二轮命中本地文件，未联网、未产生副本）', flush=True)
        return 0
    finally:
        if not args.keep:
            shutil.rmtree(out, ignore_errors=True)


if __name__ == '__main__':
    sys.exit(main())
