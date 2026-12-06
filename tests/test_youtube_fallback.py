"""Tests for the YouTube SABR-only fallback in engine.download.

A saved YouTube session can be enrolled in YouTube's SABR-only streaming
experiment, which returns player responses without download URLs. These tests
drive the retry logic with a stub downloader so no network access is needed.
"""
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from videodesk.core import DEFAULTS, new_task
from videodesk.engine import download, session_blocked_formats, session_needs_attention

TEMP = Path(__file__).resolve().parent / '.tmp'
TEMP.mkdir(exist_ok=True)

YOUTUBE_URL = 'https://www.youtube.com/watch?v=jNQXAC9IVRw'
DOUYIN_URL = 'https://www.douyin.com/video/1234567890'


class FakeDownloader:
    """Minimal stand-in for yt_dlp.YoutubeDL used by engine.download."""

    instances = []

    def __init__(self, options, fail_with=None, filename=None, capture_before_fail=False):
        self.options = options
        self.fail_with = fail_with
        self.filename = filename
        self.capture_before_fail = capture_before_fail
        self.capture = None
        self.session_applied = False
        self.extracted = False
        FakeDownloader.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False

    def add_post_processor(self, processor, when=None):
        self.capture = processor

    def extract_info(self, url, download=True):
        self.extracted = True
        if self.fail_with and not self.capture_before_fail:
            raise RuntimeError(self.fail_with)
        info = {'filepath': str(self.filename), 'title': 'sample', 'webpage_url': url,
                'width': 192, 'height': 144, 'format_id': '269', 'vcodec': 'h264', 'acodec': 'none'}
        if self.capture:
            self.capture.run(info)
        if self.capture_before_fail:
            # Post-processing failures happen after the capture post-processor has
            # already recorded the file, so the download really is on disk.
            raise RuntimeError(self.fail_with or 'failed after capture')
        return info


class SabrFallbackTests(unittest.TestCase):
    def setUp(self):
        FakeDownloader.instances = []
        self.output = tempfile.mkdtemp(dir=TEMP)
        self.media = Path(self.output) / 'sample.mp4'
        self.media.write_bytes(b'fake media')
        self.events = []
        self.session = {'cookies': [{'name': 'SAPISID', 'value': 'x', 'domain': '.youtube.com'}],
                        'user_agent': 'Mozilla/5.0 (Windows NT 10.0; rv:159.0) Gecko/20100101 Firefox/159.0'}

    def tearDown(self):
        shutil.rmtree(self.output, ignore_errors=True)

    def run_download(self, url, failures, session='default', capture_before_fail=False):
        """failures: message for attempt N (list); None means that attempt succeeds."""
        import videodesk.engine as engine

        state = {'index': 0}

        def fake_build(options, allow_playlist):
            index = state['index']
            state['index'] += 1
            failure = failures[index] if index < len(failures) else None
            return FakeDownloader(options, fail_with=failure, filename=self.media,
                                  capture_before_fail=capture_before_fail)

        resolved = self.session if session == 'default' else session
        with patch.object(engine, 'build_downloader', fake_build), \
                patch.object(engine, 'find_tools', lambda settings: (None, None)), \
                patch.object(engine, 'find_js_runtime', lambda: None), \
                patch('videodesk.browser_login.load_session', lambda site: resolved), \
                patch('videodesk.browser_login.apply_session',
                      lambda downloader, session, site: setattr(downloader, 'session_applied', True)):
            task = new_task(url, DEFAULTS | {'output': self.output}, quality='best')
            return download(task, DEFAULTS | {'output': self.output}, self.collect())

    def collect(self):
        def emit(kind, **data):
            self.events.append((kind, data))
        return emit

    def test_sabr_error_retries_anonymously_and_succeeds(self):
        records = self.run_download(
            YOUTUBE_URL, ["ERROR: [youtube] jNQXAC9IVRw: No video formats found!"])
        self.assertEqual(len(FakeDownloader.instances), 2, 'expected a session attempt plus one retry')
        session_attempt, anonymous_attempt = FakeDownloader.instances
        self.assertTrue(session_attempt.session_applied)
        self.assertFalse(anonymous_attempt.session_applied, 'retry must not reuse the saved session')
        self.assertNotIn('http_headers', anonymous_attempt.options,
                         'retry must not send the session User-Agent')
        self.assertIn('http_headers', session_attempt.options)
        self.assertTrue(anonymous_attempt.extracted)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]['file'], str(self.media))
        logs = [data['detail'] for kind, data in self.events if kind == 'log']
        self.assertTrue(any('匿名' in line for line in logs), logs)

    def test_both_attempts_failing_reports_actionable_error(self):
        with self.assertRaisesRegex(RuntimeError, 'SABR-only'):
            self.run_download(YOUTUBE_URL, [
                'ERROR: [youtube] x: No video formats found!',
                'ERROR: [youtube] x: No video formats found!'])
        self.assertEqual(len(FakeDownloader.instances), 2)

    def test_unrelated_error_is_not_retried(self):
        with self.assertRaisesRegex(RuntimeError, 'Video unavailable'):
            self.run_download(YOUTUBE_URL, ['ERROR: [youtube] x: Video unavailable'])
        self.assertEqual(len(FakeDownloader.instances), 1, 'unrelated errors must fail fast')

    def test_no_retry_without_a_saved_session(self):
        with self.assertRaisesRegex(RuntimeError, 'No video formats found'):
            self.run_download(
                YOUTUBE_URL, ['ERROR: [youtube] x: No video formats found!'], session={})
        self.assertEqual(len(FakeDownloader.instances), 1)

    def test_non_youtube_site_is_not_retried_anonymously(self):
        with self.assertRaisesRegex(RuntimeError, 'No video formats found'):
            self.run_download(
                'https://vimeo.com/123456789', ['ERROR: [vimeo] x: No video formats found!'])
        self.assertEqual(len(FakeDownloader.instances), 1)

    def test_douyin_does_not_fall_back_after_a_record_exists(self):
        """A failure after capture means the file is already on disk, so the
        browser resolver must not run and download a second copy."""

        async def no_resolve(*args, **kwargs):
            raise AssertionError('browser fallback must not run when a record exists')

        with patch('videodesk.browser_login.resolve_video', no_resolve):
            with self.assertRaisesRegex(RuntimeError, 'post-processing failed'):
                self.run_download(DOUYIN_URL, ['post-processing failed'],
                                  capture_before_fail=True)
        self.assertEqual(len(FakeDownloader.instances), 1,
                         'an existing record must skip the Douyin browser fallback')

    def test_session_blocked_formats_matches_known_markers(self):
        cases = {
            'ERROR: [youtube] x: No video formats found!': True,
            'ERROR: [youtube] x: The page needs to be reloaded.': True,
            'ERROR: Requested format is not available': True,
            'ERROR: YouTube may have enabled the SABR-only streaming experiment': True,
            # Verification demands fail for anonymous requests too, so they must not
            # be treated as "an anonymous retry may help".
            'Sign in to confirm you are not a bot': False,
            'ERROR: The provided YouTube account cookies are no longer valid': False,
            'ERROR: [youtube] x: Video unavailable': False,
            'ERROR: Private video. Sign in if you have been granted access': False,
            'ERROR: HTTP Error 429: Too Many Requests': False,
        }
        for message, expected in cases.items():
            with self.subTest(message=message):
                self.assertIs(session_blocked_formats(RuntimeError(message)), expected)

    def test_session_needs_attention_flags_stale_or_challenged_sign_in(self):
        for message in ('Sign in to confirm you are not a bot',
                        'ERROR: The provided YouTube account cookies are no longer valid',
                        'ERROR: Sign in to confirm your age'):
            with self.subTest(message=message):
                self.assertTrue(session_needs_attention(RuntimeError(message)))
        for message in ('ERROR: [youtube] x: No video formats found!',
                        'ERROR: [youtube] x: Video unavailable'):
            with self.subTest(message=message):
                self.assertFalse(session_needs_attention(RuntimeError(message)))

    def test_challenged_session_is_not_retried_anonymously(self):
        with self.assertRaisesRegex(RuntimeError, '登录验证'):
            self.run_download(
                YOUTUBE_URL, ['ERROR: [youtube] x: Sign in to confirm you are not a bot'])
        self.assertEqual(len(FakeDownloader.instances), 1,
                         'a verification demand must not trigger the anonymous retry')


if __name__ == '__main__':
    unittest.main()
