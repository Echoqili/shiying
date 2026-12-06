import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from videodesk.browser_login import load_session
from videodesk.netscape import (
    clear_session, export_netscape, export_path, format_netscape,
    import_netscape, parse_netscape, resolve_user_agent, session_status,
)


def netscape_file(path, site='youtube', extra=()):
    lines = ['# Netscape HTTP Cookie File', '# comment']
    now = str(int(time.time()) + 3600)
    domain = {'youtube': '.youtube.com', 'douyin': '.douyin.com'}[site]
    name = {'youtube': 'SAPISID', 'douyin': 'sessionid'}[site]
    lines.append('\t'.join((domain, 'TRUE', '/', 'TRUE', now, name, 'site-secret')))
    for item in extra:
        lines.append('\t'.join(item))
    lines.append('\t'.join(('.youtube.com', 'TRUE', '/', 'TRUE', str(int(time.time()) - 10), 'old', 'expired')))
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return path


class NetscapeTests(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).parent / '.tmp'
        root.mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=root)
        self.root = Path(self.temp.name)
        self.environment = patch.dict(os.environ, {'SHIYING_DATA_DIR': str(self.root / 'state')})
        self.environment.start()

    def tearDown(self):
        self.environment.stop()
        self.temp.cleanup()

    def test_parse_filters_expired_comments_and_keeps_httponly(self):
        now = str(int(time.time()) + 3600)
        text = ('# Netscape HTTP Cookie File\n'
                + '\t'.join(('#HttpOnly_.youtube.com', 'TRUE', '/', 'TRUE', now, 'SID', 'value')) + '\n'
                + '\t'.join(('.youtube.com', 'TRUE', '/', 'FALSE', '0', 'session', 'v')) + '\n'
                + '\t'.join(('.youtube.com', 'TRUE', '/', 'TRUE', str(int(time.time()) - 5), 'old', 'x')) + '\n'
                + 'malformed\n')
        cookies = parse_netscape(text)
        self.assertEqual(len(cookies), 2)
        self.assertTrue(cookies[0]['httpOnly'])
        self.assertEqual(cookies[0]['domain'], '.youtube.com')
        self.assertEqual(cookies[1]['expires'], -1)

    def test_format_roundtrip_preserves_domains_and_flags(self):
        now = int(time.time()) + 3600
        cookies = [dict(domain='.youtube.com', name='SAPISID', value='abc', path='/',
                        expires=now, secure=True, httpOnly=True)]
        restored = parse_netscape(format_netscape(cookies))
        self.assertEqual(restored, cookies)

    def test_import_is_site_scoped_and_encrypted(self):
        path = netscape_file(self.root / 'cookies.txt', extra=[
            ('.google.com', 'TRUE', '/', 'TRUE', str(int(time.time()) + 3600), 'SID', 'must-not-read'),
        ])
        events = []
        self.assertTrue(import_netscape(path, 'youtube', lambda event, **data: events.append(event)))
        self.assertEqual(events, ['done'])
        session = load_session('youtube')
        self.assertEqual([c['name'] for c in session['cookies']], ['SAPISID'])
        raw = (self.root / 'state' / 'youtube-session.json').read_text(encoding='utf-8')
        self.assertNotIn('site-secret', raw)
        self.assertNotIn('must-not-read', raw)
        exported = export_path('youtube').read_text(encoding='utf-8')
        self.assertIn('site-secret', exported)
        self.assertNotIn('must-not-read', exported)

    def test_import_other_site_does_not_cross_contaminate(self):
        path = netscape_file(self.root / 'cookies.txt', site='douyin')
        with self.assertRaisesRegex(ValueError, '没有 YouTube'):
            import_netscape(path, 'youtube')
        self.assertEqual(load_session('youtube'), {})

    def test_session_status_and_clear_remove_both_files(self):
        path = netscape_file(self.root / 'cookies.txt')
        import_netscape(path, 'youtube')
        self.assertIn('已保存 1 条 Cookie', session_status('youtube'))
        self.assertIn('尚未登录', session_status('douyin'))
        clear_session('youtube')
        self.assertEqual(load_session('youtube'), {})
        self.assertFalse(export_path('youtube').exists())
        self.assertIn('尚未登录', session_status('youtube'))

    def test_export_without_session_reports_actionable_error(self):
        with self.assertRaisesRegex(ValueError, '请先登录或导入'):
            export_netscape('youtube')

    def test_user_agent_selection_is_saved_in_session(self):
        self.assertEqual(resolve_user_agent('auto'), '')
        self.assertIn('Chrome/', resolve_user_agent('chrome'))
        self.assertIn('Edg/', resolve_user_agent('edge'))
        self.assertIn('Firefox/', resolve_user_agent('firefox'))
        custom = 'Mozilla/5.0 (Test/1.0)'
        self.assertEqual(resolve_user_agent('custom', f'  {custom}  '), custom)
        path = netscape_file(self.root / 'cookies.txt')
        import_netscape(path, 'youtube', user_agent=custom)
        session = load_session('youtube')
        self.assertEqual(session['user_agent'], custom)

    def test_corrupt_session_reports_readable_status(self):
        (self.root / 'state').mkdir(parents=True, exist_ok=True)
        (self.root / 'state' / 'youtube-session.json').write_text(
            '{"encrypted": "not-valid-base64"}', encoding='utf-8')
        self.assertIn('会话无法读取', session_status('youtube'))
