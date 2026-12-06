"""Accessibility regressions for the status palette, WCAG contrast and keyboard focus."""
import os
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtWidgets import QApplication, QPushButton  # noqa: E402

from videodesk.theme import DARK_STYLE, LIGHT_COLORS, STATUS_TONES, themed  # noqa: E402
from videodesk.widgets import STATUS  # noqa: E402


def luminance(color):
    value = color.lstrip('#')
    channels = [int(value[index:index + 2], 16) / 255 for index in (0, 2, 4)]
    channels = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def contrast(foreground, background):
    high, low = sorted((luminance(foreground), luminance(background)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def resolve(color, theme):
    if theme == 'light':
        return LIGHT_COLORS.get(color.lower(), color)
    return color


# (label, foreground source color, background source color, minimum ratio)
PAIRS = [
    ('正文', '#eef1ee', '#101416', 4.5),
    ('次要文字', '#9ba8ac', '#101416', 4.5),
    ('面板次要文字', '#9ba8ac', '#191f22', 4.5),
    ('导航文字', '#a9b6b9', '#14191b', 4.5),
    ('普通按钮禁用态', '#9aa7ac', '#20282b', 4.5),
    ('主按钮禁用态', '#e8f2dc', '#4d633c', 4.5),
    ('复选框文字', '#b6c2c5', '#191f22', 4.5),
    ('笔记列表文字', '#adbabe', '#191f22', 4.5),
    ('输入框文字', '#e5ece7', '#111719', 4.5),
    ('工具提示', '#edf4ed', '#28352e', 4.5),
    ('焦点环', '#c9f5a3', '#222b2f', 3.0),
    ('主按钮反相焦点环', '#152111', '#b7ef85', 3.0),
    ('进行中进度条', '#8fc6ff', '#2c373c', 3.0),
    ('完成进度条', '#b7ef85', '#2c373c', 3.0),
]


class ThemeContrastTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_foreground_background_pairs_meet_wcag_aa_in_both_themes(self):
        for label, foreground, background, minimum in PAIRS:
            self.assertIn(foreground, DARK_STYLE, f'{label} 前景色未用于样式表')
            self.assertIn(background, DARK_STYLE, f'{label} 背景色未用于样式表')
            for theme in ('dark', 'light'):
                ratio = contrast(resolve(foreground, theme), resolve(background, theme))
                self.assertGreaterEqual(ratio, minimum, f'{label} / {theme} 对比度 {ratio:.2f}')

    def test_status_colors_only_express_five_semantics(self):
        self.assertEqual(set(STATUS_TONES), {'neutral', 'progress', 'success', 'warning', 'danger'})
        self.assertEqual({tone for _, tone in STATUS.values()}, set(STATUS_TONES))
        in_progress = {'running', 'analyzing', 'downloading', 'processing', 'transcribing', 'summarizing'}
        self.assertEqual({STATUS[state][1] for state in in_progress}, {'progress'})
        self.assertEqual(STATUS['complete'][1], 'success')
        self.assertEqual(STATUS['partial'][1], 'warning')
        self.assertEqual(STATUS['interrupted'][1], 'warning')
        self.assertEqual(STATUS['failed'][1], 'danger')
        self.assertEqual(STATUS['queued'][1], 'neutral')
        self.assertEqual(STATUS['cancelled'][1], 'neutral')

    def test_status_pill_contrast_meets_aa_in_both_themes(self):
        for tone, colors in STATUS_TONES.items():
            for theme in ('dark', 'light'):
                foreground = resolve(colors['fg'], theme)
                background = resolve(colors['bg'], theme)
                if theme == 'light':
                    self.assertIn(colors['fg'], LIGHT_COLORS, f'{tone} 缺少浅色映射')
                    self.assertIn(colors['bg'], LIGHT_COLORS, f'{tone} 缺少浅色映射')
                ratio = contrast(foreground, background)
                self.assertGreaterEqual(ratio, 4.5, f'{tone} / {theme} 对比度 {ratio:.2f}')

    def test_focus_rules_cover_all_interactive_widgets(self):
        for selector in (
            'QPushButton:focus', 'QPushButton#Primary:focus', 'QPushButton#Nav:focus',
            'QPushButton#Quiet:focus',
            'QLineEdit:focus', 'QComboBox:focus', 'QCheckBox::indicator:focus',
            'QListWidget#NoteList::item:focus',
        ):
            self.assertIn(selector, DARK_STYLE, f'缺少焦点样式：{selector}')

    def test_focus_ring_is_rendered_on_a_real_button(self):
        previous = self.app.styleSheet()
        self.app.setStyleSheet(DARK_STYLE)
        other = QPushButton('其他控件')
        widget = QPushButton('焦点测试')
        widget.setFixedSize(160, 40)
        other.show()
        widget.show()
        try:
            self.app.processEvents()
            other.setFocus()
            self.app.processEvents()

            def edge():
                image = widget.grab().toImage()
                return image.pixelColor(0, image.height() // 2).name()

            before = edge()
            widget.setFocus()
            self.app.processEvents()
            after = edge()
            self.assertNotEqual(after, before, '按钮获得焦点后边框未变化')
            self.assertEqual(after, '#c9f5a3'.lower(), f'焦点环颜色异常：{after}')
        finally:
            widget.close()
            other.close()
            self.app.setStyleSheet(previous)

    def test_light_theme_converts_status_pill_colors(self):
        from videodesk.theme import status_tone_style
        dark = status_tone_style('progress')
        light = themed(dark)
        self.assertIn('#a8d4ff', dark)
        self.assertIn('#2c5a86', light)
        self.assertNotEqual(dark, light)


if __name__ == '__main__':
    unittest.main()
