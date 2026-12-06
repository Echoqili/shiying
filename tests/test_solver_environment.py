"""Tests for keeping third-party NODE_OPTIONS away from yt-dlp's JS solver.

yt-dlp runs the challenge solver as `node --permission -`. Node's permission
model forbids reading files, so any `--require` injected via NODE_OPTIONS (IDE
sandboxes and some Node toolchains do this) makes the solver exit with
ERR_ACCESS_DENIED and the n-signed formats disappear. engine.solver_environment
removes the variable for the duration of the download and restores it after.
"""
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from videodesk.core import DEFAULTS, new_task
from videodesk.engine import download, solver_environment

TEMP = Path(__file__).resolve().parent / '.tmp'
TEMP.mkdir(exist_ok=True)

YOUTUBE_URL = 'https://www.youtube.com/watch?v=jNQXAC9IVRw'
SHIM_VALUE = '--require="C:/somewhere/node-shim.cjs"'


class SolverEnvironmentTests(unittest.TestCase):
    def test_variable_is_hidden_inside_and_restored_after(self):
        with patch.dict(os.environ, {'NODE_OPTIONS': SHIM_VALUE}):
            with solver_environment():
                self.assertNotIn('NODE_OPTIONS', os.environ)
            self.assertEqual(os.environ['NODE_OPTIONS'], SHIM_VALUE)

    def test_absent_variable_is_not_created(self):
        os.environ.pop('NODE_OPTIONS', None)
        with solver_environment():
            self.assertNotIn('NODE_OPTIONS', os.environ)
        self.assertNotIn('NODE_OPTIONS', os.environ, 'must not inject an empty value')

    def test_variable_is_restored_when_the_download_raises(self):
        with patch.dict(os.environ, {'NODE_OPTIONS': SHIM_VALUE}):
            with self.assertRaises(RuntimeError):
                with solver_environment():
                    raise RuntimeError('boom')
            self.assertEqual(os.environ['NODE_OPTIONS'], SHIM_VALUE)


class RecordingDownloader:
    """Stub downloader that records the environment seen by extract_info."""

    seen = []

    def __init__(self, options, filename):
        self.options = options
        self.filename = filename
        self.capture = None

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False

    def add_post_processor(self, processor, when=None):
        self.capture = processor

    def extract_info(self, url, download=True):
        RecordingDownloader.seen.append(os.environ.get('NODE_OPTIONS'))
        info = {'filepath': str(self.filename), 'title': 'sample', 'webpage_url': url,
                'width': 192, 'height': 144, 'format_id': '269', 'vcodec': 'h264', 'acodec': 'none'}
        if self.capture:
            self.capture.run(info)
        return info


class DownloadEnvironmentTests(unittest.TestCase):
    def setUp(self):
        RecordingDownloader.seen = []
        self.output = tempfile.mkdtemp(dir=TEMP)
        self.media = Path(self.output) / 'sample.mp4'
        self.media.write_bytes(b'fake media')

    def tearDown(self):
        shutil.rmtree(self.output, ignore_errors=True)

    def test_extract_info_never_sees_node_options(self):
        import videodesk.engine as engine

        settings = DEFAULTS | {'output': self.output}
        with patch.dict(os.environ, {'NODE_OPTIONS': SHIM_VALUE}), \
                patch.object(engine, 'build_downloader',
                             lambda options, allow_playlist: RecordingDownloader(options, self.media)), \
                patch.object(engine, 'find_tools', lambda settings: (None, None)), \
                patch.object(engine, 'find_js_runtime', lambda: None), \
                patch('videodesk.browser_login.load_session', lambda site: {}):
            download(new_task(YOUTUBE_URL, settings, quality='best'), settings, lambda *a, **k: None)
            self.assertEqual(os.environ.get('NODE_OPTIONS'), SHIM_VALUE,
                             'the caller environment must be restored')
        self.assertEqual(RecordingDownloader.seen, [None],
                         'the solver must run without third-party NODE_OPTIONS')


if __name__ == '__main__':
    unittest.main()
