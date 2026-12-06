"""Tests for scripts/clean_workspace.py: what it collects, what it refuses, and how it empties the bin.

The script binds its workspace root at import time (so it doubles as a CLI and a library),
hence every test imports a fresh copy pointed at a throwaway directory. Nothing here ever
touches the real working tree, and the recycle bin is faked rather than scanned - the real
one holds tens of thousands of unrelated records.
"""
import datetime
import importlib.util
import io
import json
import os
import struct
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

SCRIPT = Path(__file__).resolve().parent.parent / 'scripts' / 'clean_workspace.py'


def filetime(moment):
    """把 aware/naive datetime 换成 $I 里的 FILETIME 计数。"""
    return int((moment.timestamp() + 11644473600) * 10 ** 7)


def load_module(root):
    """Import a fresh copy of the cleaning script bound to `root`."""
    spec = importlib.util.spec_from_file_location(f'clean_workspace_{uuid4().hex[:8]}', SCRIPT)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(os.environ, {'CLEAN_WS_ROOT': str(root)}):
        spec.loader.exec_module(module)
    return module


def index_bytes(original, size=0, deleted=0, version=2):
    """Build a v2 $I record the way Explorer lays it out."""
    text = str(original)
    return (struct.pack('<QQQ', version, size, deleted)
            + struct.pack('<I', len(text))
            + text.encode('utf-16-le'))


class HelperTests(unittest.TestCase):
    """Pure helpers that do not need a workspace on disk."""

    def setUp(self):
        self.cw = load_module(Path(tempfile.gettempdir()) / 'clean-workspace-helpers')

    def test_human_switches_units_at_the_right_thresholds(self):
        cases = {0: '0 B', 1023: '1023 B', 1024: '1.0 KB', 1536: '1.5 KB',
                 1024 ** 2: '1.0 MB', 2 * 1024 ** 3: '2.0 GB'}
        for size, expected in cases.items():
            with self.subTest(size=size):
                self.assertEqual(self.cw.human(size), expected)

    def test_trash_key_normalises_separators_and_case(self):
        self.assertEqual(self.cw._trash_key('D:\\PyWork\\Video\\'), 'd:/pywork/video')
        self.assertEqual(self.cw._trash_key('D:/pywork/video'), 'd:/pywork/video')

    def test_parse_index_reads_a_v2_record(self):
        raw = index_bytes('D:\\pywork\\video\\build')
        self.assertEqual(self.cw._parse_index(raw), 'D:\\pywork\\video\\build')

    def test_parse_index_strips_a_trailing_nul(self):
        text = 'D:\\pywork\\video\\build'
        raw = (struct.pack('<QQQ', 2, 0, 0) + struct.pack('<I', len(text) + 1)
               + (text + '\x00').encode('utf-16-le'))
        self.assertEqual(self.cw._parse_index(raw), text)

    def test_parse_index_rejects_malformed_records(self):
        good = index_bytes('D:\\a')
        cases = {
            'version 1': struct.pack('<QQQ', 1, 0, 0) + good[24:],
            'truncated': good[:20],
            'trailing garbage': good + b'\x00\x00',
            'lone surrogate': struct.pack('<QQQ', 2, 0, 0) + struct.pack('<I', 1) + b'\x00\xd8',
        }
        for name, raw in cases.items():
            with self.subTest(name=name):
                self.assertIsNone(self.cw._parse_index(raw))

    def test_index_deleted_decodes_the_filetime(self):
        moment = datetime.datetime(2026, 12, 2, 10, 11, 12)
        raw = index_bytes('D:\\pywork\\video\\build', deleted=filetime(moment))
        self.assertEqual(self.cw._index_deleted(raw), moment)

    def test_index_deleted_gives_up_on_unusable_records(self):
        cases = {
            'zero stamp': index_bytes('D:\\a', deleted=0),
            'too short': index_bytes('D:\\a')[:16],
            'absurd stamp': index_bytes('D:\\a', deleted=2 ** 63),
        }
        for name, raw in cases.items():
            with self.subTest(name=name):
                self.assertIsNone(self.cw._index_deleted(raw))


class WorkspaceCase(unittest.TestCase):
    """Shared fixture: a throwaway workspace plus a fresh module bound to it."""

    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.root = Path(self._temp.name).resolve()
        self.addCleanup(self._temp.cleanup)
        self.cw = load_module(self.root)

    def make(self, name, data=b'x' * 16):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def mkdir(self, name):
        path = self.root / name
        path.mkdir(parents=True, exist_ok=True)
        return path

    def paths(self, group=None):
        return [self.cw.rel(p) for g, p, _ in self.cw.collect() if group in (None, g)]

    def run_cli(self, *argv, entries=()):
        """Call main() with argv; `entries` stands in for the recycle bin contents."""
        out, err = io.StringIO(), io.StringIO()
        with patch.object(sys, 'argv', ['clean_workspace.py', *argv]), \
                patch.object(self.cw, '_trash_entries', lambda: iter(entries)), \
                redirect_stdout(out), redirect_stderr(err):
            code = self.cw.main()
        return code, out.getvalue(), err.getvalue()


class CollectTests(WorkspaceCase):
    def test_safe_group_covers_caches_logs_and_archives(self):
        self.make('videodesk/__pycache__/engine.cpython-314.pyc')
        self.make('.pytest_cache/v/cache/lastfailed')
        self.make('.ruff_cache/0.1/x')
        self.make('tests/.tmp/probe.bin')
        self.make('build/Shiying/COLLECT.toc')
        self.make('.cache/build-1.log')
        self.make('.cache/ffmpeg.zip')
        self.make('.cache/installer-output/setup.exe')
        self.make('.cache/actionlint/actionlint.exe')
        self.make('.cache/release-cloud/app.zip')
        self.make('.cache/diagnostic-icuuc.dll')
        self.make('.cache/keep-me.json')  # neither log/zip nor a known temp dir

        expected = {
            'videodesk/__pycache__', '.pytest_cache', '.ruff_cache', 'tests/.tmp', 'build',
            '.cache/build-1.log', '.cache/ffmpeg.zip', '.cache/installer-output',
            '.cache/actionlint', '.cache/release-cloud', '.cache/diagnostic-icuuc.dll',
        }
        self.assertEqual(set(self.paths('safe')), expected)

    def test_bulky_and_sensitive_groups_are_kept_apart(self):
        self.make('dist/Shiying/Shiying.exe')
        self.make('dist/Shiying-1.0.3-local-unverified/Shiying.exe')
        self.make('dist/release/Shiying-1.0.0.zip')
        self.make('downloads/site-tests/a.mp4')
        self.make('downloads/douyin-test/b.mp4')
        self.make('downloads/douyin-verified/c.mp4')
        self.make('downloads/_edge-profile/Cookies')
        self.make('downloads/_save_edge_session.py')

        self.assertEqual(set(self.paths('bulky')), {
            'dist/Shiying', 'dist/Shiying-1.0.3-local-unverified', 'dist/release',
            'downloads/site-tests', 'downloads/douyin-test', 'downloads/douyin-verified',
        })
        self.assertEqual(set(self.paths('sensitive')),
                         {'downloads/_edge-profile', 'downloads/_save_edge_session.py'})

    def test_source_and_runtime_dirs_are_never_walked(self):
        self.make('videodesk/engine.py')
        self.make('.venv/Lib/site-packages/x/__pycache__/m.pyc')
        self.make('tools/ffmpeg.exe')
        self.make('docs/CLEANUP.md')
        self.make('third_party/lib/__pycache__/p.pyc')
        self.make('dist/Shiying/_internal/__pycache__/q.pyc')

        found = self.paths()
        for prefix in ('.venv', 'tools', 'docs', 'third_party'):
            self.assertFalse([p for p in found if p.startswith(prefix)], prefix)
        self.assertNotIn('dist/Shiying/_internal/__pycache__', found)

    def test_caches_under_a_removed_parent_are_collapsed(self):
        self.make('build/__pycache__/spec.pyc')
        self.make('build/Shiying/x.toc')
        self.make('tests/.tmp/probe/__pycache__/x.pyc')

        found = self.paths('safe')
        self.assertIn('build', found)
        self.assertIn('tests/.tmp', found)
        self.assertFalse([p for p in found if '__pycache__' in p], 'sub-entries must not repeat')

    def test_add_ignores_duplicates_and_missing_paths(self):
        items = []
        present = self.mkdir('dist/Shiying')
        self.cw.add(items, 'bulky', present, 'first')
        self.cw.add(items, 'bulky', present, 'second')
        self.cw.add(items, 'bulky', self.root / 'absent', 'missing')
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0][2], 'first')


class GuardTests(WorkspaceCase):
    def test_inside_rejects_the_root_and_anything_outside(self):
        self.assertTrue(self.cw.inside(self.mkdir('build')))
        self.assertFalse(self.cw.inside(self.root))
        self.assertFalse(self.cw.inside(self.root.parent))
        with tempfile.TemporaryDirectory() as other:
            self.assertFalse(self.cw.inside(Path(other) / 'x'))

    def test_protected_blocks_sources_but_allows_cache_names(self):
        self.make('videodesk/engine.py')
        self.make('videodesk/__pycache__/engine.pyc')
        self.make('tools/ffmpeg.exe')

        self.assertTrue(self.cw.protected(self.root / 'videodesk'))
        self.assertTrue(self.cw.protected(self.root / 'videodesk' / 'engine.py'))
        self.assertTrue(self.cw.protected(self.root / 'tools'))
        self.assertFalse(self.cw.protected(self.root / 'videodesk' / '__pycache__'))
        self.assertFalse(self.cw.protected(self.root / 'build'))


class CliTests(WorkspaceCase):
    def test_purge_without_apply_is_refused(self):
        victim = self.make('build/Shiying/x.toc')
        code, _, err = self.run_cli('--purge')
        self.assertEqual(code, 2)
        self.assertTrue(victim.exists(), 'a refusal must not delete anything')
        self.assertIn('--apply', err)

    def test_dry_run_lists_candidates_without_touching_them(self):
        victim = self.make('.cache/build-1.log', b'y' * 2048)
        code, out, _ = self.run_cli()
        self.assertEqual(code, 0)
        self.assertIn('.cache/build-1.log', out)
        self.assertIn('只列清单', out)
        self.assertTrue(victim.exists())

    def test_apply_purge_deletes_only_the_named_path(self):
        self.make('build/Shiying/x.toc', b'z' * 4096)
        keep = self.make('.cache/build-1.log')
        code, out, err = self.run_cli('--apply', '--purge', '--only', 'build')
        self.assertEqual(code, 0, err)
        self.assertFalse((self.root / 'build').exists())
        self.assertTrue(keep.exists())
        self.assertIn('OK    build', out)
        self.assertIn('抹掉 0 条记录', out)

    def test_only_accepts_both_hidden_and_dot_slash_forms(self):
        # `strip('./')` used to eat the leading dot of `.cache`, so hidden dirs never matched.
        first = self.make('.cache/a.log')
        second = self.make('.cache/b.zip')
        code, _, err = self.run_cli('--apply', '--purge',
                                    '--only', './.cache/a.log', '--only', '.cache/b.zip')
        self.assertEqual(code, 0, err)
        self.assertFalse(first.exists())
        self.assertFalse(second.exists())

    def test_unknown_only_path_exits_with_refusal(self):
        self.make('build/Shiying/x.toc')
        code, _, err = self.run_cli('--apply', '--only', 'no/such/thing')
        self.assertEqual(code, 2)
        self.assertIn('一个都没匹配上', err)
        self.assertTrue((self.root / 'build').exists())

    def test_min_size_and_json_output(self):
        self.make('.cache/small.log', b'1' * 10)
        self.make('.cache/big.log', b'2' * 3000)
        code, out, err = self.run_cli('--json', '--group', 'safe', '--min-size', '1000')
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertEqual(payload['group'], 'safe')
        self.assertEqual([r['path'] for r in payload['items']], ['.cache/big.log'])
        self.assertEqual(payload['items'][0]['kind'], 'file')
        self.assertGreaterEqual(payload['items'][0]['size'], 3000)

    def test_sensitive_group_needs_explicit_yes(self):
        profile = self.make('downloads/_edge-profile/Cookies')
        code, _, err = self.run_cli('--apply', '--group', 'sensitive')
        self.assertEqual(code, 2)
        self.assertTrue(profile.exists(), 'credentials must survive an unconfirmed run')
        self.assertIn('--yes', err)

    def test_group_all_without_yes_skips_credentials_but_cleans_the_rest(self):
        profile = self.make('downloads/_edge-profile/Cookies')
        leftover = self.make('build/Shiying/x.toc')
        code, _, err = self.run_cli('--apply', '--purge', '--group', 'all')
        self.assertEqual(code, 0, err)
        self.assertTrue(profile.exists())
        self.assertFalse(leftover.exists())
        self.assertIn('已跳过 sensitive', err)

    def test_protected_path_is_refused_at_deletion_time(self):
        engine = self.make('videodesk/engine.py')
        with patch.object(self.cw, 'collect',
                          lambda: [('safe', self.root / 'videodesk', 'source tree')]):
            code, _, err = self.run_cli('--apply', '--only', 'videodesk')
        self.assertEqual(code, 1, 'a skipped path counts as a failure')
        self.assertTrue(engine.exists())
        self.assertIn('受保护路径', err)


class TrashTests(WorkspaceCase):
    def fake_entry(self, original, payload, index_name):
        index = self.root / 'trash' / index_name
        index.parent.mkdir(parents=True, exist_ok=True)
        index.write_bytes(b'')
        return (str(original), index, payload)

    def test_empty_trash_for_wipes_only_the_named_trees(self):
        profile = self.root / 'downloads' / '_edge-profile'
        cookie = profile / 'Default' / 'Cookies'
        cookie.parent.mkdir(parents=True)
        cookie.write_bytes(b'c' * 4096)
        unrelated = self.make('keep/other.bin', b'o' * 100)

        entries = [
            self.fake_entry(profile, profile, '$I000001'),
            self.fake_entry(cookie, cookie, '$I000002'),
            self.fake_entry(unrelated, unrelated, '$I000003'),
        ]
        with patch.object(self.cw, '_trash_entries', lambda: iter(entries)):
            count, freed = self.cw.empty_trash_for([profile])

        self.assertEqual(count, 2, 'parent record plus the child record it covered')
        self.assertEqual(freed, 4096, 'a covered child must not be counted twice')
        self.assertFalse(profile.exists())
        self.assertTrue(unrelated.exists())
        self.assertTrue((self.root / 'trash' / '$I000003').exists())

    def test_empty_trash_for_returns_zero_when_nothing_matches(self):
        other = self.make('keep/other.bin')
        entries = [self.fake_entry(other, other, '$I000020')]
        with patch.object(self.cw, '_trash_entries', lambda: iter(entries)):
            self.assertEqual(self.cw.empty_trash_for([self.root / 'nope']), (0, 0))
        self.assertTrue(other.exists(), 'an unmatched record must stay in the bin')

    def test_purge_reports_the_recycle_bin_pass(self):
        (self.root / 'build').mkdir()
        (self.root / 'build' / 'x.toc').write_bytes(b'b' * 1024)
        recycled = self.root / 'trash' / 'build'
        recycled.mkdir(parents=True)
        (recycled / 'x.toc').write_bytes(b'b' * 1024)
        entries = [self.fake_entry(self.root / 'build', recycled, '$I000010')]

        code, out, err = self.run_cli('--apply', '--purge', '--only', 'build', entries=entries)
        self.assertEqual(code, 0, err)
        self.assertFalse((self.root / 'build').exists())
        self.assertFalse(recycled.exists())
        self.assertIn('抹掉 1 条记录', out)


class TrashOnlyTests(WorkspaceCase):
    """--trash-only 只认回收站记录：候选池、现存文件一概不碰。"""

    def recycle(self, original, payload, name='$I000100', deleted=0):
        index = self.root / 'trash' / name
        index.parent.mkdir(parents=True, exist_ok=True)
        index.write_bytes(index_bytes(original, deleted=deleted))
        return (str(original), index, payload)

    def test_listing_reports_the_records_without_touching_them(self):
        payload = self.root / 'trash' / 'build'
        payload.mkdir(parents=True)
        (payload / 'x.toc').write_bytes(b'b' * 2048)
        entries = [self.recycle(self.root / 'build', payload)]

        code, out, _ = self.run_cli('--trash-only', entries=entries)

        self.assertEqual(code, 0)
        self.assertIn('只列清单', out)
        self.assertIn('1 条', out)
        self.assertIn('2.0 KB', out)
        self.assertIn(str(self.root / 'build'), out)
        self.assertTrue(payload.exists(), 'a listing must not wipe anything')
        self.assertTrue(entries[0][1].exists())

    def test_apply_wipes_the_records_and_leaves_existing_files_alone(self):
        survivor = self.make('dist/Shiying/Shiying.exe', b'e' * 512)
        payload = self.root / 'trash' / 'release'
        payload.mkdir(parents=True)
        (payload / 'Shiying-1.0.0.zip').write_bytes(b'z' * 4096)
        entries = [self.recycle(self.root / 'dist' / 'release', payload)]

        code, out, err = self.run_cli('--trash-only', '--apply', entries=entries)

        self.assertEqual(code, 0, err)
        self.assertIn('抹除回收站记录 1 条', out)
        self.assertFalse(payload.exists())
        self.assertFalse(entries[0][1].exists())
        self.assertTrue(survivor.exists(), '--trash-only 不许动现存文件')

    def test_records_outside_the_workspace_are_left_alone(self):
        outside = self.root / 'trash' / 'elsewhere'
        outside.mkdir(parents=True)
        (outside / 'a.bin').write_bytes(b'a' * 32)
        inside = self.root / 'trash' / 'old'
        inside.mkdir()
        (inside / 'b.bin').write_bytes(b'b' * 32)
        entries = [self.recycle(Path('C:/Elsewhere/video'), outside, '$I000201'),
                   self.recycle(self.root / 'old', inside, '$I000202')]

        code, _, err = self.run_cli('--trash-only', '--apply', entries=entries)

        self.assertEqual(code, 0, err)
        self.assertTrue(outside.exists(), 'another project must keep its records')
        self.assertFalse(inside.exists())

    def test_limit_caps_one_round_and_reports_the_remainder(self):
        entries, payloads = [], []
        for i in range(3):
            payload = self.root / 'trash' / f'blob{i}'
            payload.mkdir(parents=True)
            (payload / 'f.bin').write_bytes(b'x' * 100)
            payloads.append(payload)
            entries.append(self.recycle(self.root / f'gone{i}', payload, f'$I00030{i}'))

        code, out, err = self.run_cli('--trash-only', '--apply', '--limit', '1', entries=entries)

        self.assertEqual(code, 0, err)
        self.assertEqual(len([p for p in payloads if p.exists()]), 2)
        self.assertIn('再跑一次', out)

    def test_limit_spends_the_round_on_the_largest_records(self):
        small = self.root / 'trash' / 'small'
        small.mkdir(parents=True)
        (small / 's.bin').write_bytes(b's' * 100)
        big = self.root / 'trash' / 'big'
        big.mkdir(parents=True)
        (big / 'b.bin').write_bytes(b'b' * 9000)
        # 小记录的原始路径更短：按路径排序会先挑到它，只有比体积才会挑到大的
        entries = [self.recycle(self.root / 'gone-a', small, '$I000401'),
                   self.recycle(self.root / 'gone-zzz', big, '$I000402')]

        code, out, err = self.run_cli('--trash-only', '--apply', '--limit', '1', entries=entries)

        self.assertEqual(code, 0, err)
        self.assertFalse(big.exists(), 'the largest record must be the one that goes')
        self.assertTrue(small.exists())

    def test_orphan_record_costs_only_its_index(self):
        missing = self.root / 'trash' / 'vanished'  # $R 已不在，只剩 $I
        entries = [self.recycle(self.root / 'vanished', missing)]

        code, out, err = self.run_cli('--trash-only', '--apply', entries=entries)

        self.assertEqual(code, 0, err)
        self.assertFalse(entries[0][1].exists())
        self.assertIn('抹除回收站记录 1 条', out)

    def test_group_and_only_are_refused_instead_of_ignored(self):
        payload = self.root / 'trash' / 'dist'
        payload.mkdir(parents=True)
        entries = [self.recycle(self.root / 'dist', payload)]
        for flag, extra in (('--group', ['safe']), ('--only', ['dist'])):
            with self.subTest(flag=flag):
                code, _, err = self.run_cli('--trash-only', '--apply', flag, *extra, entries=entries)
                self.assertEqual(code, 2)
                self.assertIn(flag, err)
                self.assertTrue(payload.exists())

    def test_json_lists_every_record_with_its_delete_time(self):
        moment = datetime.datetime(2026, 12, 2, 10, 11, 12)
        payload = self.root / 'trash' / 'zip'
        payload.mkdir(parents=True)
        (payload / 'a.zip').write_bytes(b'q' * 4096)
        entries = [self.recycle(self.root / 'Shiying-1.0.3.zip', payload,
                                deleted=filetime(moment))]

        code, out, _ = self.run_cli('--trash-only', '--json', entries=entries)

        self.assertEqual(code, 0)
        payload_json = json.loads(out)
        self.assertTrue(payload_json['trash_only'])
        self.assertEqual(payload_json['total_size'], 4096)
        self.assertEqual(payload_json['records'][0]['path'], str(self.root / 'Shiying-1.0.3.zip'))
        self.assertEqual(payload_json['records'][0]['deleted'], moment.isoformat())

    def test_zero_limit_is_rejected_by_the_parser(self):
        with self.assertRaises(SystemExit) as caught:
            self.run_cli('--trash-only', '--limit', '0')
        self.assertEqual(caught.exception.code, 2)


if __name__ == '__main__':
    unittest.main()
