"""Find or classify age-restricted YouTube videos.

Pass a search keyword to scan the top results, or pass URLs to classify them.
The reliable signal is yt-dlp's ``age_limit`` field: YouTube never labels these
videos in its own UI, and an anonymous check only reveals "sign in to confirm
your age" once you already opened the video.

Examples:
    python scripts/find_age_restricted.py "mortal kombat fatality"
    python scripts/find_age_restricted.py --limit 10 "war footage" 
    python scripts/find_age_restricted.py https://www.youtube.com/watch?v=XXXX

Measured hit rates (5 results per keyword, Edge session, 2026-12-03). Music videos
carry explicit-content markers, so they are gated far more often than game or film
clips, which YouTube treats as ordinary entertainment:

    unrated music video      4/5      banned music video     3/5
    nsfw music video         3/5      explicit music video   2/5
    red band trailer         1/5      banned commercial      0/5
    doom eternal glory kill  0/5      manhunt execution      0/5
    fatality compilation     0/5      saw movie trap scene   0/5
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def probe(ydl, url):
    """Return (age_limit, title) or raise; keeps one code path for search and URLs."""
    info = ydl.extract_info(url, download=False)
    if info.get('_type') == 'playlist':
        entries = [e for e in (info.get('entries') or []) if e]
        info = entries[0] if entries else {}
    return info.get('age_limit') or 0, info.get('title') or '', info.get('id') or ''


def build_downloader():
    import yt_dlp

    from videodesk.core import find_js_runtime

    options = {'quiet': True, 'no_warnings': True, 'skip_download': True,
               'socket_timeout': 30, 'retries': 1, 'ignoreerrors': True,
               'js_runtimes': {'node': {'path': find_js_runtime()}, 'deno': {}}}
    session = {}
    try:
        from videodesk.browser_login import load_session
        session = load_session('youtube')
    except Exception:  # noqa: BLE001 - run anonymously when the session is unreadable
        session = {}
    if session.get('user_agent'):
        options['http_headers'] = {'User-Agent': session['user_agent']}
    ydl = yt_dlp.YoutubeDL(options)
    if session.get('cookies'):
        from videodesk.browser_login import apply_session
        apply_session(ydl, session, 'youtube')
    return ydl, bool(session.get('cookies'))


def main():
    parser = argparse.ArgumentParser(description='Find or classify age-restricted YouTube videos.')
    parser.add_argument('target', nargs='+', help='a search keyword, or one/more video URLs')
    parser.add_argument('--limit', type=int, default=10, help='results to scan per keyword (default 10)')
    args = parser.parse_args()

    is_url = all(t.startswith('http') for t in args.target)
    targets = list(args.target) if is_url else [f'ytsearch{args.limit}:{" ".join(args.target)}']

    ydl, has_session = build_downloader()
    print(f'会话：{"已加载" if has_session else "无（匿名，可能被要求验证）"}', flush=True)

    from videodesk.engine import solver_environment

    hits, checked = [], 0
    with ydl, solver_environment():
        for target in targets:
            try:
                info = ydl.extract_info(target, download=False)
            except Exception as error:  # noqa: BLE001 - keep scanning the rest
                print(f'  跳过 {target}：{str(error)[:100]}', flush=True)
                continue
            entries = info.get('entries') if info.get('_type') == 'playlist' else [info]
            for entry in entries or []:
                if not entry:
                    continue
                checked += 1
                limit, title, video_id = (entry.get('age_limit') or 0,
                                          entry.get('title') or '',
                                          entry.get('id') or '')
                flag = 'AGE 18+' if limit >= 18 else f'  {limit:>4} '
                print(f'  [{flag}] {video_id}  {title[:58]}', flush=True)
                if limit >= 18:
                    hits.append((video_id, title))

    print(f'\n扫描 {checked} 个视频，年龄限制 {len(hits)} 个', flush=True)
    if hits:
        print('可直接用于验证的链接：', flush=True)
        for video_id, _ in hits:
            print(f'  https://www.youtube.com/watch?v={video_id}', flush=True)
    else:
        print('没命中。年龄限制比例本来不高，换个关键词多试几轮。', flush=True)
    return 0 if hits else 1


if __name__ == '__main__':
    raise SystemExit(main())
