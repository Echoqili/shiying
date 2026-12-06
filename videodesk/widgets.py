from urllib.parse import urlsplit

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout

from .core import ACTIVE
from .theme import SPACE, icon, status_tone_style, themed


def label(text='', name='', size=0):
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    if name:
        widget.setObjectName(name)
    if size:
        widget.setStyleSheet(f'font-size: {size}px; background: transparent;')
    return widget


def button(text, callback=None, primary=False, small=False, symbol=''):
    widget = QPushButton(text)
    widget.setCursor(Qt.CursorShape.PointingHandCursor)
    if primary:
        widget.setObjectName('Primary')
    elif small:
        widget.setObjectName('Small')
    if symbol:
        widget.setIcon(icon(symbol, '#17251b' if primary else '#b0bfc4', 18))
    if callback:
        widget.clicked.connect(callback)
    return widget


class Panel(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('Panel')


# 阶段文案保留区分；颜色只表达 neutral / progress / success / warning / danger。
STATUS = {
    'queued': ('等待中', 'neutral'), 'running': ('启动中', 'progress'),
    'analyzing': ('解析中', 'progress'), 'downloading': ('下载中', 'progress'),
    'processing': ('处理中', 'progress'), 'transcribing': ('转写中', 'progress'),
    'summarizing': ('总结中', 'progress'), 'complete': ('已完成', 'success'),
    'partial': ('AI 待重试', 'warning'), 'failed': ('失败', 'danger'),
    'cancelled': ('已取消', 'neutral'), 'interrupted': ('已中断', 'warning'),
}


class TaskCard(QFrame):
    action = Signal(str, str)

    def __init__(self, task, parent=None):
        super().__init__(parent)
        self.task = task
        self.setObjectName('TaskCard')
        self.setMinimumHeight(118)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(SPACE['lg'], SPACE['md'], SPACE['lg'], SPACE['md'])
        layout.setSpacing(SPACE['md'])
        badge = QLabel()
        badge.setFixedSize(44, 44)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setPixmap(icon('notes' if task.get('action') == 'notes' else 'play', '#b4cdab', 22).pixmap(22, 22))
        badge.setStyleSheet(themed('background: #2a372f; border-radius: 12px;'))
        badge.setProperty('theme_original', 'background: #2a372f; border-radius: 12px;')
        badge.setProperty('theme_applied', badge.styleSheet())
        layout.addWidget(badge, 0, Qt.AlignmentFlag.AlignTop)
        center = QVBoxLayout()
        center.setSpacing(SPACE['sm'])
        top = QHBoxLayout()
        top.setSpacing(SPACE['sm'])
        self.title = label('', 'TaskTitle')
        self.title.setMinimumWidth(0)
        top.addWidget(self.title, 1)
        self.tag = label()
        top.addWidget(self.tag)
        center.addLayout(top)
        self.source = label('', 'Muted', 12)
        center.addWidget(self.source)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(6)
        center.addWidget(self.progress)
        self.detail = label('', 'Muted', 11)
        self.detail.setMinimumWidth(0)
        center.addWidget(self.detail)
        layout.addLayout(center, 1)
        actions = QVBoxLayout()
        actions.setSpacing(SPACE['xs'])
        self.main_button = button('', lambda: self.action.emit(task['id'], self.main_action), small=True)
        self.extra_button = button('详情', lambda: self.action.emit(task['id'], 'detail'), small=True)
        self.extra_button.setObjectName('Quiet')
        self.delete_button = button('删除记录', lambda: self.action.emit(task['id'], 'delete'), small=True)
        self.delete_button.setObjectName('Quiet')
        self.delete_button.setToolTip('只删除任务记录，保留已下载的视频、字幕和 AI 笔记文件。')
        actions.addWidget(self.main_button)
        actions.addWidget(self.extra_button)
        actions.addWidget(self.delete_button)
        actions.addStretch()
        layout.addLayout(actions)
        self.refresh()

    def refresh(self):
        task = self.task
        state = task['status']
        text, tone = STATUS.get(state, (state, 'neutral'))
        self.tag.setText(text)
        tag_style = status_tone_style(tone)
        self.tag.setStyleSheet(themed(tag_style))
        self.tag.setProperty('theme_original', tag_style)
        self.tag.setProperty('theme_applied', self.tag.styleSheet())
        chunk_color = '#b7ef85' if state == 'complete' else '#8fc6ff'
        chunk_style = f'QProgressBar::chunk {{ background: {chunk_color}; }}'
        self.progress.setStyleSheet(themed(chunk_style))
        self.progress.setProperty('theme_original', chunk_style)
        self.progress.setProperty('theme_applied', self.progress.styleSheet())
        self.title.setText(self.fontMetrics().elidedText(task['title'], Qt.TextElideMode.ElideRight, max(240, self.width() - 280)))
        self.title.setToolTip(task['title'])
        domain = urlsplit(task.get('url', '')).hostname or '本地文件'
        mode = 'AI 笔记' if task.get('action') == 'notes' else ('MP3 音频' if task.get('mode') == 'audio' else '视频')
        latest = (task.get('files') or [{}])[-1]
        resolution = f'  ·  {latest["height"]}p' if latest.get('height') else ''
        self.source.setText(f'{domain}  ·  {mode}{resolution}  ·  {task.get("created", "")}')
        self.progress.setValue(task.get('progress', 0))
        detail = task.get('detail', '').replace('\n', ' ')
        if detail.startswith(f'{text} · '):
            detail = detail[len(text) + 3:].lstrip()
        self.detail.setText(self.fontMetrics().elidedText(detail, Qt.TextElideMode.ElideRight, max(240, self.width() - 260)))
        self.detail.setToolTip(task.get('detail', ''))
        if state in ACTIVE or state == 'queued':
            self.main_action = 'cancel'
            self.main_button.setText('取消任务')
        elif state == 'complete':
            self.main_action = 'notes' if task.get('notes') else 'open'
            self.main_button.setText('查看笔记' if task.get('notes') else '打开目录')
        elif state == 'partial':
            self.main_action = 'retry_notes'
            self.main_button.setText('重试 AI')
        else:
            self.main_action = 'retry'
            self.main_button.setText('重新开始')
        self.delete_button.setVisible(state not in ACTIVE | {'queued'})
        self.delete_button.setToolTip(
            '删除后无法在应用内继续重试 AI 笔记；本地文件仍保留。' if state == 'partial'
            else '只删除任务记录，保留已下载的视频、字幕和 AI 笔记文件。'
        )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.refresh()
