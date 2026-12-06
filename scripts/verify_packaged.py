"""Exercise the Windows distribution against localhost; never calls a cloud AI service."""
import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
from test_integration import IntegrationTests  # noqa: E402
from videodesk.core import new_task  # noqa: E402

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--exe', type=Path, default=ROOT / 'dist' / 'Shiying' / 'Shiying.exe')
exe = parser.parse_args().exe.resolve()
if not exe.is_file():
    raise SystemExit('Build Shiying.exe first.')

IntegrationTests.setUpClass()
try:
    fixture = IntegrationTests
    env = os.environ.copy()
    env['SHIYING_DATA_DIR'] = str(fixture.root / 'packaged-state')
    env['QT_QPA_PLATFORM'] = 'offscreen'
    screenshot = ROOT / 'docs' / 'packaged-preview.png'
    screenshot.unlink(missing_ok=True)
    result = subprocess.run([str(exe), '--smoke', '--screenshot', str(screenshot)], env=env,
                            capture_output=True, timeout=40)
    if result.returncode or not screenshot.is_file():
        raise RuntimeError(f'Packaged GUI failed: {result.returncode}, {result.stderr!r}')
    print('PASS packaged GUI startup and screenshot', flush=True)

    def worker(payload):
        result = subprocess.run([str(exe), '--worker'], input=json.dumps(payload).encode('utf-8'),
                                env=env, capture_output=True, timeout=60)
        lines = [json.loads(line) for line in result.stdout.decode('utf-8').splitlines() if line.strip()]
        if result.returncode or not lines or lines[-1]['event'] != 'done':
            raise RuntimeError(f'Packaged worker failed: {result.returncode}, {lines}, {result.stderr!r}')
        return lines

    worker({'action': 'test', 'settings': fixture.settings})
    print('PASS packaged custom AI connection and inherited pipe handles', flush=True)
    task = new_task(fixture.base + '/sample.mp4', fixture.settings)
    events = worker({'settings': fixture.settings, 'task': task})
    artifact = next(e['item'] for e in events if e['event'] == 'artifact')
    assert Path(artifact['file']).is_file()
    print('PASS packaged yt-dlp download and bundled FFmpeg', flush=True)
    transcript = fixture.root / 'packaged-transcript.txt'
    transcript.write_text('[00:00:01] 测试视频文字稿，包含需要总结的观点。', encoding='utf-8')
    task = new_task('', fixture.settings, action='notes', ai=True,
                    files=[{'file': str(transcript), 'title': '打包测试', 'source': '', 'subtitles': []}])
    events = worker({'settings': fixture.settings, 'task': task})
    note = next(e['note'] for e in events if e['event'] == 'note')
    assert Path(note['markdown']).is_file()
    print('PASS packaged transcript-to-summary workflow', flush=True)
    # Exercise Netscape cookie import with synthetic data, never a user's real browser.
    cookies_file = fixture.root / 'synthetic-cookies.txt'
    cookies_file.write_text(
        '# Netscape HTTP Cookie File\n'
        + '\t'.join(('.youtube.com', 'TRUE', '/', 'TRUE', str(int(time.time()) + 3600),
                     'SAPISID', 'synthetic-cookie-only')) + '\n'
        + '\t'.join(('.google.com', 'TRUE', '/', 'TRUE', str(int(time.time()) + 3600),
                     'SID', 'must-not-read')) + '\n',
        encoding='utf-8')
    worker({'action': 'cookie_import', 'site': 'youtube', 'path': str(cookies_file),
            'settings': fixture.settings})
    encrypted = (Path(env['SHIYING_DATA_DIR']) / 'youtube-session.json').read_text(encoding='utf-8')
    assert 'synthetic-cookie-only' not in encrypted
    assert 'must-not-read' not in encrypted
    exported = (Path(env['SHIYING_DATA_DIR']) / 'youtube-cookies.txt').read_text(encoding='utf-8')
    assert 'synthetic-cookie-only' in exported and 'must-not-read' not in exported
    print('PASS packaged Netscape import, site scoping and encrypted session', flush=True)
    # The EJS solver scripts ship as package data and the solver runs on the bundled
    # Node. If either is absent from the build, YouTube's n-signature cannot be
    # solved and only low-resolution formats remain downloadable.
    internal = exe.parent / '_internal'
    solver = internal / 'yt_dlp_ejs' / 'yt' / 'solver'
    lib, core = solver / 'lib.min.js', solver / 'core.min.js'
    node = internal / 'playwright' / 'driver' / 'node.exe'
    for component in (lib, core, node):
        if not component.is_file():
            raise RuntimeError(f'Missing packaged challenge-solver component: {component}')
    script = (lib.read_text(encoding='utf-8') + '\nObject.assign(globalThis, lib);\n'
              + core.read_text(encoding='utf-8') + '\nconsole.log(JSON.stringify({solver: typeof jsc}));\n')
    solver_env = {key: value for key, value in env.items() if key != 'NODE_OPTIONS'}
    probe = subprocess.run([str(node), '--permission', '-'], input=script, capture_output=True,
                           text=True, encoding='utf-8', timeout=120, env=solver_env)
    if probe.returncode or '"solver":"function"' not in probe.stdout:
        raise RuntimeError(f'Packaged JS challenge solver failed: rc={probe.returncode}, {probe.stderr[:300]!r}')
    print('PASS packaged JS challenge solver (EJS scripts + bundled Node)', flush=True)
    native_env = env | {'QT_QPA_PLATFORM': 'windows'}
    native_screenshot = ROOT / 'docs' / 'native-preview.png'
    native_screenshot.unlink(missing_ok=True)
    native = subprocess.run([str(exe), '--smoke', '--screenshot', str(native_screenshot)], env=native_env,
                            capture_output=True, timeout=40)
    if native.returncode or not native_screenshot.is_file():
        raise RuntimeError(f'Native Windows platform startup failed: {native.returncode}, {native.stderr!r}')
    print('PASS native Windows platform startup and rendering', flush=True)
finally:
    IntegrationTests.tearDownClass()
