"""Produce MP4/H.264/AAC files playable in Windows' older media player."""
import json
import os
import subprocess
import uuid
from pathlib import Path

from .core import find_tools


def media_info(path, settings):
    _, probe = find_tools(settings)
    if not probe:
        raise ValueError('视频兼容处理需要 ffprobe。')
    result = subprocess.run([probe, '-v', 'error', '-show_entries',
                             'stream=codec_type,codec_name,pix_fmt,width,height:format=duration', '-of', 'json', str(path)],
                            capture_output=True, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0), timeout=30)
    if result.returncode:
        raise RuntimeError('无法检查视频编码：' + result.stderr.decode('utf-8', 'replace')[-400:])
    return json.loads(result.stdout)


def discard_source(path, emit):
    """Remove the downloaded source once a playable copy exists.

    The converted file is the only artifact the queue, the UI and the AI notes
    consume, so keeping the source merely doubled the disk usage. This runs
    after a verified conversion only; every failure path above leaves the
    source in place on purpose. A file still held open by a player or a virus
    scanner must not fail an otherwise successful download.
    """
    try:
        path.unlink(missing_ok=True)
    except OSError as error:
        emit('log', detail=f'原文件暂时无法删除，已保留：{error}')


def reusable_copy(target: Path, source_info: dict, settings) -> bool:
    """True when an existing compatible file already represents this download.

    Best effort by design: anything unreadable is simply "not reusable", which
    only costs a fresh conversion instead of risking a wrong file being served.
    """
    try:
        checked = media_info(target, settings)
    except Exception:
        return False
    streams = checked.get('streams') or []
    video = next((s for s in streams if s.get('codec_type') == 'video'), {})
    if video.get('codec_name') != 'h264' or video.get('pix_fmt') != 'yuv420p':
        return False
    if any(s.get('codec_name') != 'aac' for s in streams if s.get('codec_type') == 'audio'):
        return False
    source_duration = float(source_info.get('format', {}).get('duration') or 0)
    existing_duration = float(checked.get('format', {}).get('duration') or 0)
    if source_duration and existing_duration and abs(source_duration - existing_duration) > max(1, source_duration * .01):
        return False
    return True


def windows_compatible(path, settings, emit):
    path = Path(path)
    info = media_info(path, settings)
    videos = [s for s in info['streams'] if s['codec_type'] == 'video']
    audios = [s for s in info['streams'] if s['codec_type'] == 'audio']
    good_video = videos and videos[0]['codec_name'] == 'h264' and videos[0].get('pix_fmt') == 'yuv420p'
    good_audio = all(s['codec_name'] == 'aac' for s in audios)
    if path.suffix.lower() == '.mp4' and good_video and good_audio:
        return str(path)
    if not videos:
        raise ValueError('下载文件没有视频轨道。')
    ffmpeg, _ = find_tools(settings)
    if not ffmpeg:
        raise ValueError('转换兼容视频需要 FFmpeg。')
    target = path.with_name(path.stem + ' [兼容].mp4')
    # Reuse a verified copy of the same video, otherwise fall back to a fresh
    # name. A pre-existing output is never overwritten: it may be a user's edit.
    if target.exists():
        if reusable_copy(target, info, settings):
            emit('log', detail='下载目录已有兼容文件，直接复用，不再生成副本。')
            discard_source(path, emit)
            return str(target)
        target = path.with_name(path.stem + ' [兼容-' + uuid.uuid4().hex[:8] + '].mp4')
    temporary = target.with_name(target.stem + '.' + uuid.uuid4().hex[:8] + '.tmp.mp4')
    emit('progress', status='processing', detail='正在生成兼容 Windows 播放器的 MP4（H.264 / AAC）')
    command = [ffmpeg, '-v', 'error', '-nostdin', '-n', '-i', str(path), '-map', '0:v:0', '-map', '0:a:0?',
               '-c:v', 'copy' if good_video else 'libx264']
    if not good_video:
        command += ['-pix_fmt', 'yuv420p', '-preset', 'fast', '-crf', '20', '-vf', 'pad=ceil(iw/2)*2:ceil(ih/2)*2']
    command += ['-c:a', 'copy' if good_audio else 'aac']
    if not good_audio:
        command += ['-b:a', '192k']
    command += ['-movflags', '+faststart', str(temporary)]
    try:
        result = subprocess.run(command, capture_output=True, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        if result.returncode:
            raise RuntimeError('MP4 兼容转换失败，原文件已保留：' + result.stderr.decode('utf-8', 'replace')[-500:])
        checked = media_info(temporary, settings)
        source_duration = float(info.get('format', {}).get('duration') or 0)
        output_duration = float(checked.get('format', {}).get('duration') or 0)
        if source_duration and abs(source_duration - output_duration) > max(1, source_duration * .01):
            raise RuntimeError('兼容文件时长校验失败，原文件已保留。')
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    discard_source(path, emit)
    return str(target)
