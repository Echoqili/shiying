"""Compare a YouTube URL with and without the saved session.

Members-only and private videos can only be resolved with a valid sign-in, so this
script reports whether the saved session actually unlocks the URL, without silently
falling back to the anonymous path used for public videos.

Exit codes: 0 session required and working, 1 both paths failed or both succeeded
(ambiguous), 2 no saved session.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def probe(url, session):
    import yt_dlp

    from videodesk.core import find_js_runtime
    from videodesk.engine import solver_environment

    warnings = []

    class Logger:
        def debug(self, message):
            pass

        def info(self, message):
            pass

        def warning(self, message):
            warnings.append(message)

        def error(self, message):
            warnings.append('ERROR: ' + message)

    options = {'quiet': True, 'no_warnings': False, 'skip_download': True,
               'socket_timeout': 30, 'logger': Logger(), 'retries': 1,
               'js_runtimes': {'node': {'path': find_js_runtime()}, 'deno': {}}}
    if session.get('user_agent'):
        options['http_headers'] = {'User-Agent': session['user_agent']}
    try:
        from videodesk.browser_login import apply_session
        with yt_dlp.YoutubeDL(options) as ydl:
            if session.get('cookies'):
                apply_session(ydl, session, 'youtube')
            with solver_environment():
                info = ydl.extract_info(url, download=False)
        formats = info.get('formats') or []
        usable = [f for f in formats if f.get('url') and f.get('vcodec') not in (None, 'none')]
        heights = [f.get('height') or 0 for f in formats]
        return {'ok': True, 'title': info.get('title'), 'availability': info.get('availability'),
                'video': len(usable), 'max_height': max(heights) if heights else 0,
                'warnings': warnings}
    except Exception as error:  # noqa: BLE001 - report the site's own message
        return {'ok': False, 'error': f'{type(error).__name__}: {error}'[:400], 'warnings': warnings}


def describe(label, result):
    if result['ok']:
        print(f'  {label:8s} OK   {result["video"]} 视频格式 | 最高 {result["max_height"]}p | '
              f'availability={result.get("availability")}', flush=True)
        if result.get('title'):
            print(f'           标题：{result["title"][:60]}', flush=True)
    else:
        print(f'  {label:8s} FAIL {result["error"]}', flush=True)
    blocked = [w for w in result.get('warnings', [])
               if 'sign in' in w.lower() or 'members' in w.lower() or 'private' in w.lower()]
    for warning in blocked[:2]:
        print(f'           警告：{warning[:150]}', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('url')
    args = parser.parse_args()

    from videodesk.browser_login import load_session

    session = load_session('youtube')
    if not session.get('cookies'):
        print('NO_SESSION 没有保存的 YouTube 会话，请先在设置里登录或导入 Cookies', flush=True)
        return 2

    print(f'会话：{len(session["cookies"])} 条 Cookie，UA={(session.get("user_agent") or "")[:60]}', flush=True)
    print('带会话解析：', flush=True)
    signed = probe(args.url, session)
    describe('signed', signed)
    print('匿名解析：', flush=True)
    anonymous = probe(args.url, {})
    describe('anon', anonymous)

    if signed['ok'] and not anonymous['ok']:
        print('\nRESULT PASS 该视频只有登录态能解析，会话确实生效', flush=True)
        return 0
    if signed['ok'] and anonymous['ok']:
        print('\nRESULT INCONCLUSIVE 匿名也能解析，说明这是公开视频，无法证明会员/私享链路', flush=True)
        return 1
    if not signed['ok'] and not anonymous['ok']:
        print('\nRESULT FAIL 两种方式都失败，请看上面的报错（可能是链接本身或站点限制）', flush=True)
        return 1
    print('\nRESULT ODD 只有匿名成功，会话可能反而干扰了请求', flush=True)
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
