from __future__ import annotations

import hashlib
import os
import re
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from .ai import complete, summarize, transcribe
from .core import (AUDIO_SUFFIXES, VIDEO_SUFFIXES, atomic_json, download_options, find_js_runtime,
                   find_tools, now, redact, subtitle_text, video_identity)


@contextmanager
def solver_environment():
    """Keep third-party NODE_OPTIONS out of yt-dlp's JavaScript challenge solver.

    yt-dlp starts the solver as ``node --permission -``, and Node's permission
    model forbids reading files. Anything injected through NODE_OPTIONS (some IDE
    sandboxes and Node toolchains add ``--require``) therefore kills the solver
    with ERR_ACCESS_DENIED, which silently drops the formats that need an
    n-signature. The variable is removed only for the duration of the call.
    """
    original = os.environ.pop('NODE_OPTIONS', None)
    try:
        yield
    finally:
        if original is not None:
            os.environ['NODE_OPTIONS'] = original


class Logger:
    def __init__(self, emit, settings):
        self.emit, self.settings = emit, settings
    def debug(self, message):
        pass

    def info(self, message):
        pass

    def warning(self, message):
        self.emit('log', detail=redact(str(message), self.settings))

    def error(self, message):
        self.emit('log', detail=redact(str(message), self.settings))


# YouTube applies its SABR-only streaming experiment per account. Affected
# sessions return player responses whose formats carry no download URL, so
# yt-dlp reports these errors instead of a usable stream. They are worth
# retrying without the saved session, which is the only path that yields URLs.
SESSION_FORMAT_ERRORS = (
    'no video formats found',
    'page needs to be reloaded',
    'requested format is not available',
    'sabr',
)

# Verification demands and rotated cookies fail for any request, so retrying
# anonymously only burns another request and can worsen site-side throttling.
SESSION_INVALID_ERRORS = (
    'sign in to confirm',
    'not a bot',
    'cookies are no longer valid',
    'confirm your age',
)


def session_blocked_formats(error: Exception) -> bool:
    """True when a saved-session failure may succeed on an anonymous retry."""
    message = str(error).lower()
    if any(marker in message for marker in SESSION_INVALID_ERRORS):
        return False
    return any(marker in message for marker in SESSION_FORMAT_ERRORS)


def session_needs_attention(error: Exception) -> bool:
    """True when the failure means the saved sign-in is stale or challenged."""
    message = str(error).lower()
    return any(marker in message for marker in SESSION_INVALID_ERRORS)


def build_downloader(options, allow_playlist):
    import yt_dlp

    class DesktopDownloader(yt_dlp.YoutubeDL):
        def save_cookies(self):
            # Imported cookies are read-only. Never export the injected encrypted
            # browser session to a configured plaintext Netscape file on close.
            pass

        def process_ie_result(self, ie_result, download=True, extra_info=None):
            # noplaylist alone only handles URLs referring to both a video and playlist.
            if ie_result.get('_type') in ('playlist', 'multi_video') and not allow_playlist:
                raise ValueError('此链接返回播放列表。需要批量下载时，请勾选“整个播放列表”后重试。')
            return super().process_ie_result(ie_result, download=download, extra_info=extra_info or {})

        def _write_subtitles(self, info_dict, filename):
            # Subtitle failures must never hide media errors or prevent the ASR fallback.
            original = self.params.get('ignoreerrors', False)
            self.params['ignoreerrors'] = True
            try:
                result = super()._write_subtitles(info_dict, filename)
                if result is None:
                    self.report_warning('字幕保存失败，将继续下载视频；AI 可使用语音转写。')
                return result or []
            finally:
                self.params['ignoreerrors'] = original

    return DesktopDownloader(options)


def existing_record(task: dict, settings: dict) -> dict | None:
    """Reuse a file this machine already has for the same video id.

    The id comes from the URL alone, so this costs no request. Every candidate
    is verified with ffprobe and checked against the requested quality; when in
    doubt the normal download path is used instead, because a wrong match would
    silently hand the user a different video.
    """
    identity = video_identity(task['url'])
    if not identity or task.get('playlist') or task.get('action') == 'notes':
        return None
    _, video_id = identity
    directory = Path(task['output'])
    try:
        entries = list(directory.iterdir())
    except OSError:
        return None
    marker = f'[{video_id}]'
    suffixes = AUDIO_SUFFIXES if task.get('mode') == 'audio' else VIDEO_SUFFIXES
    candidates = []
    for path in entries:
        if not path.is_file() or path.suffix.lower() not in suffixes or marker not in path.stem:
            continue
        try:
            candidates.append((path, path.stat().st_size))
        except OSError:
            continue
    if not candidates:
        return None
    # The converted copy is the one the user actually opens.
    candidates.sort(key=lambda entry: ('[兼容' in entry[0].stem, entry[1]), reverse=True)
    wanted = str(task.get('quality', 'best'))
    subtitles = sorted(str(p) for p in entries
                       if p.is_file() and p.suffix.lower() in ('.vtt', '.srt') and marker in p.stem)
    from .media import media_info
    # With FFmpeg available the deliverable is a Windows-compatible file, so a
    # leftover download in another codec must not be handed over as "done".
    ffmpeg, ffprobe = find_tools(settings)
    require_compatible = bool(ffmpeg and ffprobe) and task.get('mode') != 'audio'
    for path, _ in candidates:
        try:
            info = media_info(path, settings)
        except Exception:
            continue
        streams = info.get('streams') or []
        video = next((s for s in streams if s.get('codec_type') == 'video'), {})
        audio = next((s for s in streams if s.get('codec_type') == 'audio'), {})
        if require_compatible:
            if video.get('codec_name') != 'h264' or video.get('pix_fmt') != 'yuv420p':
                continue
            if any(s.get('codec_name') != 'aac' for s in streams if s.get('codec_type') == 'audio'):
                continue
        height = video.get('height')
        if wanted != 'best' and height and int(height) < int(wanted):
            continue
        title = re.sub(r'\s*\[兼容[^\]]*\]$', '', path.stem.replace(marker, '')).strip()
        return {'file': str(path), 'title': title or path.stem, 'source': task['url'],
                'subtitles': subtitles, 'width': video.get('width'), 'height': height,
                'format_id': None, 'vcodec': video.get('codec_name'), 'acodec': audio.get('codec_name')}
    return None


def fetch_subtitles(task: dict, options: dict, session: dict, session_site: str, emit) -> list[str]:
    """Write the subtitle files for a video whose media is already on disk.

    ``skip_download`` keeps yt-dlp away from the media while the subtitle
    post-processors still run, so this costs one metadata request and writes
    only subtitle files next to the existing download. Format selection is
    dropped along with the postprocessors: nothing is being downloaded, and an
    unavailable format must not keep the subtitles from being fetched.
    """
    from .browser_login import apply_session
    subtitle_options = dict(options, skip_download=True)
    subtitle_options.pop('format', None)
    subtitle_options.pop('postprocessors', None)
    with build_downloader(subtitle_options, allow_playlist=False) as downloader:
        if session:
            apply_session(downloader, session, session_site)
        with solver_environment():
            info = downloader.extract_info(task['url'], download=True)
    return [value.get('filepath') for value in (info.get('requested_subtitles') or {}).values()
            if value.get('filepath')]


def download(task: dict, settings: dict, emit) -> list[dict]:
    from yt_dlp.postprocessor.common import PostProcessor

    Path(task['output']).mkdir(parents=True, exist_ok=True)
    ffmpeg, ffprobe = find_tools(settings)
    options = download_options(task, bool(ffmpeg and ffprobe))
    from urllib.parse import urlsplit
    from .browser_login import load_session, apply_session
    hostname = urlsplit(task['url']).hostname or ''
    douyin = hostname == 'douyin.com' or hostname.endswith('.douyin.com')
    youtube = hostname in ('youtube.com', 'youtu.be') or hostname.endswith('.youtube.com')
    session_site = 'douyin' if douyin else 'youtube'
    session = load_session(session_site) if douyin or youtube else {}
    if session.get('user_agent'):
        options['http_headers'] = {'User-Agent': session['user_agent']}
    options['logger'] = Logger(emit, settings)
    if ffmpeg:
        options['ffmpeg_location'] = str(Path(ffmpeg).parent)
    if settings.get('proxy'):
        options['proxy'] = settings['proxy']
    if settings.get('cookie_file'):
        options['cookiefile'] = settings['cookie_file']
    # Explicitly enable Node when available; yt-dlp only enables Deno by default.
    node = find_js_runtime()
    if node:
        options['js_runtimes'] = {'node': {'path': node}, 'deno': {}}
    ready = existing_record(task, settings)
    if ready:
        emit('log', detail='该视频已在下载目录中，直接复用现有文件，不重复下载。')
        if task.get('subtitles') and not ready['subtitles']:
            try:
                ready['subtitles'] = fetch_subtitles(task, options, session, session_site, emit)
                emit('log', detail=(f'已为现有文件补抓 {len(ready["subtitles"])} 个字幕。'
                                    if ready['subtitles'] else '该视频没有可用字幕。'))
            except Exception as error:
                # The media is already on disk; a subtitle failure must neither
                # discard the file nor fail the task.
                emit('log', detail=f'补抓字幕失败，已保留现有文件：{redact(str(error), settings)}')
        emit('artifact', item=ready)
        emit('progress', status='processing', progress=95, detail='已复用下载目录中的现有文件')
        return [ready]
    last = [0.0]

    def progress(data):
        if data.get('status') == 'downloading':
            clock = time.monotonic()
            if clock - last[0] < .18:
                return
            last[0] = clock
            total = data.get('total_bytes') or data.get('total_bytes_estimate') or 0
            downloaded = data.get('downloaded_bytes', 0)
            fraction = downloaded / total if total else 0
            speed = data.get('speed') or 0
            eta = data.get('eta')
            detail = f'{downloaded / 1048576:.1f}' + (f' / {total / 1048576:.1f}' if total else '') + ' MB'
            if speed:
                detail += f' · {speed / 1048576:.1f} MB/s'
            if eta is not None:
                detail += f' · 剩余 {int(eta)} 秒'
            emit('progress', status='downloading', progress=int(min(fraction, 1) * (53 if task.get('ai') else 94)),
                 title=data.get('info_dict', {}).get('title') or task['title'], detail=detail)
        elif data.get('status') == 'finished':
            emit('progress', status='processing', progress=54 if task.get('ai') else 96, detail='下载完成，正在合并或整理文件')

    def postprocess(data):
        if data.get('status') == 'started':
            emit('progress', status='processing', detail='正在处理音视频文件')

    options['progress_hooks'] = [progress]
    options['postprocessor_hooks'] = [postprocess]
    records = []

    class Capture(PostProcessor):
        def run(self, info):
            filename = info.get('filepath') or self._downloader.prepare_filename(info)
            if task.get('mode') != 'audio' and ffmpeg and ffprobe:
                from .media import windows_compatible
                filename = windows_compatible(filename, settings, emit)
            subtitles = [value.get('filepath') for value in (info.get('requested_subtitles') or {}).values() if value.get('filepath')]
            item = {'file': filename, 'title': info.get('title', Path(filename).stem),
                    'source': info.get('webpage_url') or task['url'], 'subtitles': subtitles,
                    'width': info.get('width'), 'height': info.get('height'),
                    'format_id': info.get('format_id'), 'vcodec': info.get('vcodec'),
                    'acodec': info.get('acodec')}
            records.append(item)
            emit('artifact', item=item)
            return [], info

    emit('progress', status='analyzing', progress=2, detail='正在解析视频链接')
    # A retry without the saved session must not reuse the session's User-Agent,
    # otherwise the anonymous request still looks like the blocked account.
    anonymous_options = {key: value for key, value in options.items() if key != 'http_headers'}

    def attempt(use_session: bool, preloaded: dict | None = None):
        with build_downloader(options if use_session else anonymous_options,
                              allow_playlist=task.get('playlist', False)) as downloader:
            if use_session and session:
                apply_session(downloader, session, session_site)
            downloader.add_post_processor(Capture(), when='after_move')
            with solver_environment():
                if preloaded is not None:
                    return downloader.process_ie_result(preloaded, download=True)
                return downloader.extract_info(task['url'], download=True)

    try:
        result = attempt(True)
    except Exception as error:
        if douyin and session and not records:
            import asyncio
            from .browser_login import resolve_video
            emit('log', detail='抖音常规解析失败，改用已登录浏览器获取播放地址。')
            info = asyncio.run(resolve_video(task['url'], session, emit))
            result = attempt(True, info)
        elif youtube and session and not records and session_needs_attention(error):
            raise RuntimeError(
                'YouTube 要求登录验证，保存的会话可能已失效或被站点风控拦截（例如 Cookie 被轮换、'
                '需要人机验证）。请在“设置 → 下载与网络”的 Cookie 向导中重新登录后重试；'
                '匿名重试无法解决这类验证要求。'
            ) from error
        elif youtube and session and not records and session_blocked_formats(error):
            # Members-only and private videos still need the session, so it is
            # tried first; the anonymous retry only rescues public videos.
            emit('log', detail='登录态取不到可下载格式（YouTube SABR-only 实验限制），正在改用匿名方式重试。')
            try:
                result = attempt(False)
            except Exception as anonymous_error:
                raise RuntimeError(
                    'YouTube 未返回可下载格式：已分别尝试登录态与匿名解析。常见原因是账号被纳入 SABR-only 实验、'
                    '该视频需要有效登录态（会员、私享或年龄限制），或站点风控要求验证。'
                    '可在“设置 → 下载与网络”的 Cookie 向导中重新登录后重试；只下公开视频时也可清除 YouTube 会话。'
                ) from anonymous_error
            emit('log', detail='匿名解析成功。若长期只用公开视频，可清除 YouTube 会话以减少一次失败重试。')
        else:
            raise
    if not result or not records:
        raise RuntimeError('没有得到可下载的视频，请检查链接、站点支持情况或登录要求。')
    return records


def make_notes(item: dict, task: dict, settings: dict, emit) -> dict:
    emit('progress', status='transcribing', progress=56, detail='正在读取字幕或准备语音转写')
    path = Path(item['file'])
    directory = Path(task['output']) / 'AI 笔记' / task['id'][:8]
    directory.mkdir(parents=True, exist_ok=True)
    identity = hashlib.sha256(str(path.resolve()).encode('utf-8')).hexdigest()[:12]
    stem = path.stem[:64] + '-' + identity
    transcript_file = directory / (stem + '.transcript.txt')
    subtitle_file = directory / (stem + '.srt')
    text = ''
    # Preserve completed transcription across failed summaries and restarts.
    if transcript_file.is_file():
        text = transcript_file.read_text(encoding='utf-8')
    elif path.suffix.lower() in ('.txt', '.srt', '.vtt'):
        raw = path.read_text(encoding='utf-8-sig')
        text = subtitle_text(raw) if path.suffix.lower() in ('.srt', '.vtt') else raw
    else:
        for candidate in item.get('subtitles', []):
            subpath = Path(candidate)
            if subpath.is_file():
                text = subtitle_text(subpath.read_text(encoding='utf-8-sig'))
                if text:
                    break
    if text:
        emit('progress', status='transcribing', progress=69, detail='已读取文字稿，准备生成笔记')
    else:
        with tempfile.TemporaryDirectory(dir=directory, prefix='audio-') as work:
            text, srt = transcribe(path, settings, emit, Path(work), directory / (stem + '.asr.json'))
            if srt:
                subtitle_file.write_text(srt, encoding='utf-8')
    if not text.strip():
        raise RuntimeError('文字稿为空，无法生成笔记。')
    transcript_file.write_text(text, encoding='utf-8')
    emit('transcript', path=str(transcript_file))
    summary = summarize(text, item['title'], settings, emit)
    notes_file = directory / (stem + '.md')
    title = item['title'].replace('\n', ' ')
    header = f'# {title}\n\n> 生成于 {now()} · {"Qoder" if settings["provider"] == "qoder" else settings["api_model"]}\n\n'
    if item.get('source'):
        header += f'来源：{item["source"]}\n\n'
    notes_file.write_text(header + summary + '\n', encoding='utf-8')
    result = {'title': title, 'markdown': str(notes_file), 'transcript': str(transcript_file),
              'srt': str(subtitle_file) if subtitle_file.is_file() else '', 'source': item.get('source', ''), 'created': now()}
    atomic_json(directory / (stem + '.note.json'), result)
    emit('note', note=result)
    return result


def run_task(task, settings, emit):
    if task.get('action') == 'notes':
        records = task.get('files', [])
        if not records:
            raise ValueError('此任务没有可处理的本地文件。')
    else:
        records = download(task, settings, emit)
    if task.get('ai') or task.get('action') == 'notes':
        failures = []
        for index, item in enumerate(records):
            emit('log', detail=f'生成笔记 {index + 1}/{len(records)}：{item["title"]}')
            try:
                make_notes(item, task, settings, emit)
            except Exception as exc:
                failures.append(redact(f'{item["title"]}：{exc}', settings))
        if failures:
            raise RuntimeError('文件已保留，AI 处理未全部完成。' + '\n'.join(failures))
    emit('done', detail='下载与笔记已完成' if task.get('ai') else '下载完成', progress=100)


def test_connection(settings, emit):
    answer = complete('这是连接测试。请只回复：连接成功。', settings)
    emit('done', detail=answer[:300], progress=100)
