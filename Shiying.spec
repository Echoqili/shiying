# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata

root = Path(SPECPATH)
datas = [
    (str(root / 'tools'), 'tools'),
    (str(root / 'README.md'), '.'),
    (str(root / 'LICENSE'), '.'),
    (str(root / 'docs' / 'INSTALL.md'), '.'),
    (str(root / 'THIRD_PARTY_NOTICES.md'), '.'),
    (str(root / 'licenses'), 'licenses'),
]
datas += collect_data_files('yt_dlp_ejs')
datas += collect_data_files('playwright')
for package in ('yt-dlp', 'yt-dlp-ejs', 'requests', 'certifi', 'PySide6', 'shiboken6'):
    try:
        datas += copy_metadata(package)
    except Exception:
        pass

# Qoder Agent SDK 是专有软件，其服务条款未授予再分发权，因此不打进发行包。
# 需要 Qoder 总结的用户请自行 `pip install qoder-agent-sdk` 后从源码运行，
# 或在设置里指向自己安装的 qodercli；仅用自定义 AI 接口时无需安装。
hiddenimports = collect_submodules('yt_dlp')
a = Analysis(
    ['main.py'], pathex=[str(root)], binaries=[], datas=datas,
    hiddenimports=hiddenimports,
    excludes=['tkinter', 'matplotlib', 'numpy', 'pandas', 'scipy', 'IPython', 'notebook', 'pytest',
              'zmq', 'jupyter_client', 'jupyter_core', 'torch', 'tensorflow', 'PyQt5', 'PyQt6', 'PySide2',
              'qoder_agent_sdk', 'qodercn_agent_sdk'],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [], exclude_binaries=True, name='Shiying', debug=False,
    bootloader_ignore_signals=False, strip=False, upx=False, console=False,
    icon=str(root / 'assets' / 'app.ico'),
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='Shiying')
