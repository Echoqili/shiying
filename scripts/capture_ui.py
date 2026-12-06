"""Render real Qt screenshots of the P0 palette, status and focus states."""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import argparse  # noqa: E402

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--offscreen', action='store_true', help='Use the offscreen Qt platform instead of a native window')
parser.add_argument('--tag', default='p0', help='Screenshot file prefix, e.g. p1 -> ui-p1-cream.png')
args = parser.parse_args()

os.environ['QT_QPA_PLATFORM'] = 'offscreen' if args.offscreen else 'windows'
data_dir = Path(tempfile.mkdtemp(prefix='shiying-ui-'))
os.environ['SHIYING_DATA_DIR'] = str(data_dir)

from PySide6.QtCore import QTimer, Qt  # noqa: E402
from PySide6.QtGui import QFont, QFontDatabase  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from videodesk.controller import Controller  # noqa: E402
from videodesk.core import Store, new_task  # noqa: E402
from videodesk.theme import STYLE, app_icon, apply_theme  # noqa: E402
from videodesk.ui import MainWindow  # noqa: E402

STATES = [
    ('queued', '等待中 · 队列'),
    ('downloading', '下载中 · 高清合并'),
    ('analyzing', '解析中 · 可用格式'),
    ('processing', '处理中 · 合并音画'),
    ('transcribing', '转写中 · 语音识别'),
    ('summarizing', '总结中 · AI 笔记'),
    ('running', '启动中 · 引擎'),
    ('complete', '已完成 · 1080p'),
    ('partial', 'AI 待重试 · 视频已保存'),
    ('failed', '失败 · 源站拒绝访问'),
    ('cancelled', '已取消 · 可重试'),
    ('interrupted', '已中断 · 可重试'),
]

app = QApplication([])
app.setApplicationName('Shiying UI Regression')
app.setWindowIcon(app_icon())
app.setFont(QFont('Microsoft YaHei UI', 10))
if not QFontDatabase.families():
    for name in ('msyh.ttc', 'msyhbd.ttc', 'segoeui.ttf'):
        font = Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts' / name
        if font.is_file():
            QFontDatabase.addApplicationFont(str(font))
app.setStyle('Fusion')
app.setStyleSheet(STYLE)

store = Store(data_dir)
settings = store.load_settings()
store.save_settings(settings)
controller = Controller(store)
tasks = []
for index, (state, detail) in enumerate(STATES, 1):
    task = new_task(f'https://example.test/video-{index}', settings, status=state,
                    title=f'状态样本 {index:02d} · {detail}', detail=detail,
                    progress=64 if state in {'downloading', 'processing', 'transcribing', 'summarizing'} else 0)
    tasks.append(task)
controller.tasks = tasks
controller.persist()

window = MainWindow(store)
# Store.load_tasks() recovers active records as interrupted; the samples must keep
# their original states for the screenshot.
window.controller.tasks = tasks
window.rebuild()
window.resize(1280, 1180)
window.setMinimumSize(1100, 780)

prefix = f'ui-{args.tag}-'
outputs = {
    'cream': ROOT / 'docs' / f'{prefix}cream.png',
    'dark': ROOT / 'docs' / f'{prefix}dark.png',
}
pending = iter(outputs.items())


def capture():
    item = next(pending, None)
    if item is None:
        window.close()
        app.quit()
        return
    theme, path = item
    apply_theme(app, theme)
    window.activateWindow()
    window.raise_()
    app.processEvents()
    focus_target = window.add_button if theme == 'cream' else window.nav_buttons[0]
    focus_target.setFocus()
    app.processEvents()
    app.processEvents()
    assert focus_target.hasFocus(), f'{theme} 焦点未落到目标控件'
    path.parent.mkdir(parents=True, exist_ok=True)
    image = window.grab().toImage()
    origin = focus_target.mapTo(window, focus_target.rect().topLeft())
    image.save(str(path))
    print(f'WROTE {path}', flush=True)
    # A closer crop of the task list makes status pills easy to review.
    crop = image.copy(210, 440, min(1040, image.width() - 210), min(460, image.height() - 440))
    detail = path.with_name(path.stem + '-detail.png')
    crop.save(str(detail))
    print(f'WROTE {detail}', flush=True)
    focus_crop = image.copy(max(0, origin.x() - 8), max(0, origin.y() - 8),
                            focus_target.width() + 16, focus_target.height() + 16)
    focus_crop = focus_crop.scaled(focus_crop.width() * 4, focus_crop.height() * 4,
                                   Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.FastTransformation)
    focus_path = path.with_name(path.stem + '-focus.png')
    focus_crop.save(str(focus_path))
    print(f'WROTE {focus_path}', flush=True)
    window.task_list.scrollToBottom()
    app.processEvents()
    bottom = path.with_name(path.stem + '-bottom.png')
    window.grab().save(str(bottom))
    print(f'WROTE {bottom}', flush=True)
    window.task_list.scrollToTop()
    QTimer.singleShot(350, capture)


window.show()
QTimer.singleShot(700, capture)
try:
    app.exec()
finally:
    window.close()
    shutil.rmtree(data_dir, ignore_errors=True)
