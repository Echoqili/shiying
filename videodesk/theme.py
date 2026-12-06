from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

# 4px baseline grid. Layout code uses these instead of ad-hoc margins.
SPACE = {'xs': 4, 'sm': 8, 'md': 12, 'lg': 16, 'xl': 24, 'xxl': 32}


DARK_STYLE = '''
QWidget { background: #101416; color: #eef1ee; font-family: "Microsoft YaHei UI", "Segoe UI"; font-size: 13px; }
QMainWindow { background: #101416; }
QFrame#Sidebar { background: #14191b; border-right: 1px solid #283034; }
QFrame#Panel { background: #191f22; border: 1px solid #30383c; border-radius: 12px; }
QFrame#TaskCard { background: #191f22; border: 1px solid #2c3539; border-radius: 12px; }
QFrame#Panel QLabel, QFrame#TaskCard QLabel { background: transparent; }
QLabel#Muted { color: #9ba8ac; background: transparent; }
QLabel#TaskTitle { font-size: 15px; font-weight: 600; }
QLabel#Title { font-size: 30px; font-weight: 700; letter-spacing: 1px; }
QLabel#Section { font-size: 17px; font-weight: 600; }
QLabel#Brand { font-size: 23px; font-weight: 700; letter-spacing: 3px; background: transparent; }
QLabel#Eyebrow { color: #b7ef85; font-size: 11px; letter-spacing: 2px; background: transparent; }
QPushButton { background: #222b2f; border: 1px solid #364247; border-radius: 8px; padding: 8px 16px; font-weight: 500; }
QPushButton:hover { background: #303c40; border-color: #66767b; }
QPushButton:pressed { background: #37464a; }
QPushButton:focus { border: 3px solid #c9f5a3; padding: 6px 14px; }
QPushButton:disabled { color: #9aa7ac; border-color: #445156; background: #20282b; }
QPushButton#Primary { background: #b7ef85; color: #152111; border: none; font-weight: 700; padding: 12px 20px; }
QPushButton#Primary:hover { background: #c8ffa0; }
QPushButton#Primary:focus { border: 3px solid #152111; padding: 10px 18px; }
QPushButton#Primary:disabled { background: #4d633c; color: #e8f2dc; }
QPushButton#Nav { text-align: left; padding: 12px 20px; border: none; background: transparent; color: #a9b6b9; font-size: 14px; }
QPushButton#Nav:checked { background: #28352a; color: #c4f1a2; }
QPushButton#Nav:hover { background: #222b2e; color: #eef1ee; }
QPushButton#Nav:focus { border: 3px solid #c9f5a3; padding: 10px 18px; }
QPushButton#Small { padding: 5px 10px; font-size: 12px; }
QPushButton#Small:focus { padding: 3px 8px; }
QPushButton#Quiet { background: transparent; border: 1px solid transparent; border-radius: 6px; padding: 6px 10px; font-size: 12px; color: #9ba8ac; }
QPushButton#Quiet:hover { background: #222b2f; border-color: #364247; color: #eef1ee; }
QPushButton#Quiet:focus { border: 3px solid #c9f5a3; padding: 4px 8px; }
QLineEdit, QPlainTextEdit, QTextEdit { background: #111719; color: #e5ece7; border: 1px solid #354044; border-radius: 8px; padding: 12px; selection-background-color: #4b693c; }
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus { border: 3px solid #c9f5a3; padding: 10px; }
QComboBox { background: #20292d; border: 1px solid #39474c; border-radius: 7px; padding: 8px 12px; min-width: 80px; }
QComboBox:focus { border: 3px solid #c9f5a3; padding: 6px 10px; }
QComboBox::drop-down { border: none; width: 25px; }
QComboBox QAbstractItemView { background: #222b2f; selection-background-color: #3a4e35; padding: 6px; border: 1px solid #46544d; }
QCheckBox { spacing: 8px; background: transparent; color: #b6c2c5; }
QCheckBox:focus { color: #d9e9d0; }
QCheckBox::indicator { width: 16px; height: 16px; border-radius: 4px; border: 1px solid #526369; background: #172023; }
QCheckBox::indicator:focus { border: 2px solid #c9f5a3; background: #1c2a20; }
QCheckBox::indicator:checked { background: #a5d77b; border: 1px solid #b7ef85; image: none; }
QProgressBar { border: none; background: #2c373c; border-radius: 3px; height: 6px; text-align: center; }
QProgressBar::chunk { background: #8fc6ff; border-radius: 3px; }
QListWidget { border: none; outline: none; background: transparent; }
QListWidget::item { border: none; padding: 0; margin: 0; background: transparent; }
QListWidget::item:selected { background: transparent; }
QListWidget#NoteList::item { padding: 16px 12px; border-bottom: 1px solid #283237; color: #adbabe; }
QListWidget#NoteList::item:selected { background: #29382c; color: #c5f0a4; border-radius: 7px; }
QListWidget#NoteList::item:focus { border: 2px solid #c9f5a3; border-radius: 7px; }
QTextBrowser { border: 1px solid #303c40; border-radius: 12px; background: #171e21; padding: 24px; color: #d9e2dd; selection-background-color: #4b693c; }
QScrollArea { border: none; background: transparent; }
QScrollBar:vertical { width: 7px; background: transparent; margin: 0; }
QScrollBar::handle:vertical { background: #3a464b; border-radius: 3px; min-height: 30px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QToolTip { color: #edf4ed; background: #28352e; border: 1px solid #52644b; padding: 8px; }
QSplitter::handle { background: transparent; width: 14px; }
QDialog { background: #151c1f; }
'''


LIGHT_COLORS = {
    # 表面
    '#101416': '#f5f1e8', '#14191b': '#eee9df', '#191f22': '#fffcf6',
    '#111719': '#f8f5ee', '#171e21': '#fffcf6', '#151c1f': '#f5f1e8',
    '#222b2f': '#f1eee4', '#20292d': '#f1eee4', '#222b2e': '#e8e9dd',
    '#20282b': '#ebe8df', '#20272a': '#ebe8df', '#2a372f': '#e4eadb',
    # 正文与次要文字（WCAG AA 4.5:1）
    '#eef1ee': '#29362f', '#e5ece7': '#29362f', '#d9e2dd': '#29362f',
    '#eaf2e6': '#29362f', '#89969b': '#5b665d', '#9ba8ac': '#5b665d',
    '#94a1a6': '#4d5b4f', '#a9b6b9': '#4d5b4f', '#b6c2c5': '#536353',
    '#adbabe': '#61705f', '#aeb8bd': '#4b5850', '#92a1a8': '#4b5850',
    '#8ea298': '#5b665d',
    # 品牌、强调与禁用态
    '#b7ef85': '#52704d', '#152111': '#ffffff', '#17251b': '#ffffff',
    '#c8ffa0': '#63845b', '#c4f1a2': '#355b33', '#c5f0a4': '#355b33',
    '#b4cdab': '#52704d', '#a5b9a0': '#627b59', '#728b6d': '#728b6d',
    '#667278': '#59665c', '#9aa7ac': '#59665c', '#a1b192': '#5a6a55',
    '#4d633c': '#dfe7d7', '#e8f2dc': '#5a6a55',
    '#445156': '#b8c3bb', '#d9e9d0': '#2c4f2a', '#1c2a20': '#e4efdd',
    '#b0bfc4': '#62715c', '#acbabf': '#62715c',
    '#a5d77b': '#52704d', '#9ecbff': '#3e6595', '#8fc6ff': '#3e6595',
    '#cfb8ff': '#795498', '#d8c1ff': '#795498', '#eea09b': '#a24d45',
    '#e7bf86': '#936727',
    # 边框、分隔线、滚动条
    '#283034': '#d9d6cb', '#30383c': '#dedbcf', '#2c3539': '#dedbcf',
    '#364247': '#d2d5c7', '#354044': '#d2d5c7', '#39474c': '#d2d5c7',
    '#283237': '#dfdfd2', '#2c373c': '#e2e5d8', '#3a464b': '#c9cdbf',
    '#526369': '#a9b49e', '#172023': '#faf8f1', '#46544d': '#c3ceba',
    '#28352a': '#dfe7d7', '#29382c': '#dfe7d7', '#303c40': '#e6e7da',
    '#37464a': '#dce3d2', '#4b693c': '#c9dbb8', '#3a4e35': '#dce7d1',
    '#edf4ed': '#29362f', '#28352e': '#edf0e3', '#a0ce7e': '#3f6d34',
    # 焦点环
    '#c9f5a3': '#3f6d34',
    # 语义状态色：neutral / progress / success / warning / danger
    '#b8c3c6': '#4b5850', '#242d31': '#e8e9df', '#3d4a4f': '#c8cdbf',
    '#a8d4ff': '#2c5a86', '#1e3040': '#e3edfa', '#3c5d7a': '#bcd0e6',
    '#c7f59c': '#3b6434', '#243523': '#e4efdd', '#48673b': '#c4d8b8',
    '#f5cd8c': '#805316', '#3a2e1d': '#f8ecd6', '#6e5430': '#e3c99e',
    '#ffb3ac': '#9b3b33', '#3c2423': '#f9e4e1', '#78433e': '#e8bfba',
}

# 状态色只表达五种语义，阶段差异由文案承担。
STATUS_TONES = {
    'neutral': {'fg': '#b8c3c6', 'bg': '#242d31', 'border': '#3d4a4f'},
    'progress': {'fg': '#a8d4ff', 'bg': '#1e3040', 'border': '#3c5d7a'},
    'success': {'fg': '#c7f59c', 'bg': '#243523', 'border': '#48673b'},
    'warning': {'fg': '#f5cd8c', 'bg': '#3a2e1d', 'border': '#6e5430'},
    'danger': {'fg': '#ffb3ac', 'bg': '#3c2423', 'border': '#78433e'},
}

PLACEHOLDER_DARK = '#89969b'
PLACEHOLDER_LIGHT = '#5b665d'


def status_tone_style(tone):
    """Return the dark-theme QSS for a semantic status pill; themed() maps it per theme."""
    colors = STATUS_TONES.get(tone, STATUS_TONES['neutral'])
    return (f'color: {colors["fg"]}; background: {colors["bg"]}; '
            f'border: 1px solid {colors["border"]}; border-radius: 9px; '
            f'padding: 2px 8px; font-size: 11px; font-weight: 600;')
_theme = 'cream'


def themed(value):
    import re
    if _theme == 'dark':
        return value
    return re.sub(r'#[0-9a-fA-F]{6}', lambda match: LIGHT_COLORS.get(match[0].lower(), match[0]), value)


STYLE = themed(DARK_STYLE)


def apply_theme(app, theme='cream'):
    global _theme
    _theme = 'dark' if theme == 'dark' else 'cream'
    app.setStyleSheet(themed(DARK_STYLE))
    from PySide6.QtGui import QColor, QPalette
    from PySide6.QtWidgets import QLineEdit, QPlainTextEdit, QTextBrowser, QTextEdit
    placeholder = QColor(PLACEHOLDER_DARK if _theme == 'dark' else PLACEHOLDER_LIGHT)
    for widget in app.allWidgets():
        current = widget.styleSheet()
        original = widget.property('theme_original')
        if original is None or current != widget.property('theme_applied'):
            original = current
            widget.setProperty('theme_original', original)
        converted = themed(original)
        if current != converted:
            widget.setStyleSheet(converted)
        widget.setProperty('theme_applied', converted)
        if isinstance(widget, (QLineEdit, QPlainTextEdit, QTextEdit)):
            palette = widget.palette()
            palette.setColor(QPalette.ColorRole.PlaceholderText, placeholder)
            widget.setPalette(palette)
        if isinstance(widget, QTextBrowser):
            document = widget.document()
            base = widget.property('theme_document') or document.defaultStyleSheet()
            widget.setProperty('theme_document', base)
            document.setDefaultStyleSheet(themed(base))


def icon(name, color='#acbabf', size=24):
    color = themed(color)
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(size / 24, size / 24)
    painter.setPen(QPen(QColor(color), 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    if name in ('download', 'arrow'):
        painter.drawLine(12, 3, 12, 15)
        painter.drawLine(7, 10, 12, 15)
        painter.drawLine(17, 10, 12, 15)
        painter.drawLine(4, 17, 4, 21)
        painter.drawLine(4, 21, 20, 21)
        painter.drawLine(20, 21, 20, 17)
    elif name == 'notes':
        painter.drawRoundedRect(QRectF(5, 3, 14, 18), 2, 2)
        for y, width in [(8, 8), (12, 8), (16, 5)]:
            painter.drawLine(8, y, 8 + width, y)
    elif name == 'settings':
        painter.drawEllipse(QRectF(4, 4, 16, 16))
        painter.drawEllipse(QRectF(9, 9, 6, 6))
        for x1, y1, x2, y2 in [(12, 1, 12, 4), (12, 20, 12, 23), (1, 12, 4, 12), (20, 12, 23, 12)]:
            painter.drawLine(x1, y1, x2, y2)
    elif name == 'folder':
        path = QPainterPath()
        path.moveTo(3, 6)
        for point in [(10, 6), (12, 9), (21, 9), (21, 20), (3, 20), (3, 6)]:
            path.lineTo(*point)
        painter.drawPath(path)
    elif name == 'spark':
        path = QPainterPath()
        path.moveTo(12, 2)
        for point in [(15, 9), (22, 12), (15, 15), (12, 22), (9, 15), (2, 12), (9, 9), (12, 2)]:
            path.lineTo(*point)
        painter.drawPath(path)
    elif name == 'play':
        painter.setBrush(QColor(color))
        path = QPainterPath()
        path.moveTo(8, 5)
        path.lineTo(20, 12)
        path.lineTo(8, 19)
        path.closeSubpath()
        painter.drawPath(path)
    elif name == 'plus':
        painter.drawLine(12, 5, 12, 19)
        painter.drawLine(5, 12, 19, 12)
    elif name == 'paste':
        painter.drawRoundedRect(QRectF(5, 5, 14, 16), 2, 2)
        painter.drawRoundedRect(QRectF(9, 2, 6, 5), 1, 1)
    painter.end()
    return QIcon(pixmap)


def app_icon():
    pixmap = QPixmap(128, 128)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor('#b7ef85'))
    painter.drawRoundedRect(QRectF(4, 4, 120, 120), 30, 30)
    painter.setBrush(QColor('#17251b'))
    path = QPainterPath()
    path.moveTo(46, 33)
    path.lineTo(93, 64)
    path.lineTo(46, 95)
    path.closeSubpath()
    painter.drawPath(path)
    painter.end()
    return QIcon(pixmap)
