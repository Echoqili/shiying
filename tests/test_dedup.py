"""Tests for reusing an already downloaded video instead of fetching it twice."""
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from videodesk.core import DEFAULTS, find_tools, new_task, video_identity
from videodesk.engine import download, existing_record

VIDEO_ID = 'jNQXAC9IVRw'
YOUTUBE = f'https://www.youtube.com/watch?v={VIDEO_ID}'
TEMP = Path(__file__).parent / '.tmp'
TEMP.mkdir(exist_ok=True)


class DedupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=TEMP)
        self.root = Path(self.temp.name)
        self.ffmpeg, _ = find_tools({})
        self.events = []

    def tearDown(self):
        self.temp.cleanup()

    def emit(self, kind, **data):
        self.events.append((kind, data))

    def make_video(self, name, height=64, duration='0.6', video='libx264'):
        path = self.root / name
        subprocess.run([self.ffmpeg, '-v', 'error', '-nostdin', '-f', 'lavfi',
                        '-i', f'color=c=teal:s=64x{height}:r=5', '-f', 'lavfi', '-i', 'sine=frequency=440',
                        '-t', duration, '-c:v', video, '-pix_fmt', 'yuv420p', '-c:a', 'aac', str(path)],
                       check=True, capture_output=True)
        return path

    def task(self, **options):
        return new_task(YOUTUBE, DEFAULTS | {'output': str(self.root)}, **options)

    def test_video_identity_reads_known_url_shapes(self):
        cases = {
            'https://www.youtube.com/watch?v=jNQXAC9IVRw': ('youtube', 'jNQXAC9IVRw'),
            'https://youtu.be/jNQXAC9IVRw?t=10': ('youtube', 'jNQXAC9IVRw'),
            'https://www.youtube.com/shorts/jNQXAC9IVRw': ('youtube', 'jNQXAC9IVRw'),
            'https://www.youtube.com/embed/jNQXAC9IVRw': ('youtube', 'jNQXAC9IVRw'),
            'https://m.youtube.com/watch?v=jNQXAC9IVRw&list=X': ('youtube', 'jNQXAC9IVRw'),
            'https://www.douyin.com/video/7123456789012345678': ('douyin', '7123456789012345678'),
            'https://www.douyin.com/discover?modal_id=7123456789012345678': ('douyin', '7123456789012345678'),
        }
        for url, expected in cases.items():
            with self.subTest(url=url):
                self.assertEqual(video_identity(url), expected)

    def test_unknown_urls_report_no_identity(self):
        for url in ('https://vimeo.com/12345', 'https://www.youtube.com/feed/subscriptions',
                    'https://www.youtube.com/watch?v=', 'https://www.douyin.com/user/abc', 'not a url'):
            with self.subTest(url=url):
                self.assertIsNone(video_identity(url))

    def test_existing_file_for_same_id_is_reused(self):
        self.make_video(f'Me at the zoo [{VIDEO_ID}] [兼容].mp4')
        record = existing_record(self.task(quality='best'), DEFAULTS | {'output': str(self.root)})
        self.assertIsNotNone(record)
        self.assertTrue(record['file'].endswith(f'[{VIDEO_ID}] [兼容].mp4'))
        self.assertEqual(record['title'], 'Me at the zoo')
        self.assertEqual(record['width'], 64)
        self.assertEqual(record['height'], 64)
        self.assertEqual(record['vcodec'], 'h264')
        self.assertEqual(record['acodec'], 'aac')
        self.assertEqual(record['source'], YOUTUBE)

    def test_files_for_other_ids_are_ignored(self):
        self.make_video('Another video [aaaaaaaaaaa].mp4')
        self.assertIsNone(existing_record(self.task(), DEFAULTS | {'output': str(self.root)}))

    def test_requested_quality_above_existing_file_is_not_reused(self):
        self.make_video(f'Me at the zoo [{VIDEO_ID}] [兼容].mp4')
        self.assertIsNone(existing_record(self.task(quality='1080'), DEFAULTS | {'output': str(self.root)}))

    def test_audio_mode_does_not_accept_a_video_container(self):
        self.make_video(f'Me at the zoo [{VIDEO_ID}] [兼容].mp4')
        self.assertIsNone(existing_record(self.task(mode='audio'), DEFAULTS | {'output': str(self.root)}))

    def test_playlist_task_is_never_short_circuited(self):
        self.make_video(f'Me at the zoo [{VIDEO_ID}] [兼容].mp4')
        self.assertIsNone(existing_record(self.task(playlist=True), DEFAULTS | {'output': str(self.root)}))

    def test_incompatible_leftover_is_not_handed_over_as_done(self):
        # A failed conversion can leave the raw download behind; reusing it would
        # present a file the Windows player cannot open.
        self.make_video(f'Me at the zoo [{VIDEO_ID}] [兼容].mp4', video='mpeg4')
        self.assertIsNone(existing_record(self.task(), DEFAULTS | {'output': str(self.root)}))

    def test_subtitles_next_to_the_file_are_attached(self):
        self.make_video(f'Me at the zoo [{VIDEO_ID}] [兼容].mp4')
        subtitle = self.root / f'Me at the zoo [{VIDEO_ID}].zh-Hans.vtt'
        subtitle.write_text('WEBVTT\n', encoding='utf-8')
        record = existing_record(self.task(), DEFAULTS | {'output': str(self.root)})
        self.assertEqual(record['subtitles'], [str(subtitle)])

    def test_download_reuses_the_file_without_touching_the_network(self):
        self.make_video(f'Me at the zoo [{VIDEO_ID}] [兼容].mp4')
        with patch('videodesk.engine.build_downloader', side_effect=AssertionError('must not download')), \
                patch('videodesk.browser_login.load_session', lambda site: {}):
            records = download(self.task(), DEFAULTS | {'output': str(self.root)}, self.emit)
        self.assertEqual(len(records), 1)
        artefacts = [data['item'] for kind, data in self.events if kind == 'artifact']
        self.assertEqual(artefacts, records)
        logs = [data['detail'] for kind, data in self.events if kind == 'log']
        self.assertTrue(any('不重复下载' in line for line in logs), logs)

    def test_reuse_fetches_missing_subtitles_when_requested(self):
        self.make_video(f'Me at the zoo [{VIDEO_ID}] [兼容].mp4')
        # Kept absent until the fetch runs, so the reuse path really has none.
        subtitle = self.root / f'Me at the zoo [{VIDEO_ID}].zh-Hans.vtt'
        seen = {}

        class SubtitleOnlyDownloader:
            def __init__(self, options, allow_playlist):
                seen['options'] = options

            def __enter__(self):
                return self

            def __exit__(self, *exc_info):
                return False

            def extract_info(self, url, download=True):
                subtitle.write_text('WEBVTT\n', encoding='utf-8')
                return {'requested_subtitles': {'zh-Hans': {'filepath': str(subtitle)}}}

        with patch('videodesk.engine.build_downloader', SubtitleOnlyDownloader), \
                patch('videodesk.browser_login.load_session', lambda site: {}):
            records = download(self.task(subtitles=True), DEFAULTS | {'output': str(self.root)}, self.emit)
        self.assertEqual(records[0]['subtitles'], [str(subtitle)])
        self.assertTrue(seen['options']['skip_download'],
                        'the subtitle fetch must not download the media again')
        self.assertNotIn('format', seen['options'],
                         'format selection must not block a subtitle-only fetch')
        logs = [data['detail'] for kind, data in self.events if kind == 'log']
        self.assertTrue(any('补抓' in line for line in logs), logs)

    def test_existing_subtitles_are_not_fetched_again(self):
        self.make_video(f'Me at the zoo [{VIDEO_ID}] [兼容].mp4')
        (self.root / f'Me at the zoo [{VIDEO_ID}].zh-Hans.vtt').write_text('WEBVTT\n', encoding='utf-8')
        with patch('videodesk.engine.build_downloader', side_effect=AssertionError('must not fetch')), \
                patch('videodesk.browser_login.load_session', lambda site: {}):
            records = download(self.task(subtitles=True), DEFAULTS | {'output': str(self.root)}, self.emit)
        self.assertEqual(len(records), 1)
        self.assertEqual(len(records[0]['subtitles']), 1)

    def test_subtitle_fetch_failure_keeps_the_existing_file(self):
        video = self.make_video(f'Me at the zoo [{VIDEO_ID}] [兼容].mp4')

        def broken(options, allow_playlist):
            raise RuntimeError('subtitle source unavailable')

        with patch('videodesk.engine.build_downloader', broken), \
                patch('videodesk.browser_login.load_session', lambda site: {}):
            records = download(self.task(subtitles=True), DEFAULTS | {'output': str(self.root)}, self.emit)
        self.assertEqual(len(records), 1, 'a subtitle failure must not fail the task')
        self.assertEqual(records[0]['file'], str(video))
        self.assertEqual(records[0]['subtitles'], [])
        logs = [data['detail'] for kind, data in self.events if kind == 'log']
        self.assertTrue(any('补抓字幕失败' in line for line in logs), logs)


if __name__ == '__main__':
    unittest.main()
