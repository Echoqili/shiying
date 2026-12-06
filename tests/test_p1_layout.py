"""P1 regressions: 4px spacing grid and task-card information hierarchy."""
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtWidgets import QApplication  # noqa: E402

from videodesk.core import Store, new_task  # noqa: E402
from videodesk.theme import DARK_STYLE, SPACE  # noqa: E402
from videodesk.ui import MainWindow  # noqa: E402
from videodesk.widgets import TaskCard  # noqa: E402


class P1LayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_spacing_tokens_follow_a_4px_grid(self):
        self.assertEqual(set(SPACE), {'xs', 'sm', 'md', 'lg', 'xl', 'xxl'})
        for name, value in SPACE.items():
            self.assertEqual(value % 4, 0, f'{name} 不在 4px 网格上')

    def test_task_card_hierarchy_uses_distinct_title_and_quiet_actions(self):
        task = new_task('https://example.test/a', {'output': '.'}, status='downloading')
        card = TaskCard(task)
        self.assertEqual(card.title.objectName(), 'TaskTitle')
        self.assertEqual(card.source.objectName(), 'Muted')
        self.assertEqual(card.detail.objectName(), 'Muted')
        self.assertEqual(card.extra_button.objectName(), 'Quiet')
        self.assertEqual(card.delete_button.objectName(), 'Quiet')
        self.assertEqual(card.minimumHeight(), 118)
        self.assertEqual(card.progress.height(), 6)
        title_rule = DARK_STYLE.split('QLabel#TaskTitle {')[1].split('}')[0]
        self.assertIn('font-size: 15px', title_rule)
        self.assertIn('font-weight: 600', title_rule)

    def test_detail_drops_status_prefix(self):
        task = new_task('https://example.test/b', {'output': '.'},
                        status='downloading', detail='下载中 · 高清合并')
        card = TaskCard(task)
        self.assertEqual(card.detail.text(), '高清合并')

    def test_main_layout_margins_come_from_spacing_tokens(self):
        with tempfile.TemporaryDirectory() as directory:
            window = MainWindow(Store(Path(directory)))
            try:
                right = window.centralWidget().layout().itemAt(1)
                margins = right.contentsMargins()
                self.assertEqual(margins.left(), SPACE['xxl'])
                self.assertEqual(margins.top(), SPACE['xl'])
                self.assertEqual(margins.right(), SPACE['xxl'])
                self.assertEqual(margins.bottom(), SPACE['xl'])
                self.assertEqual(right.spacing(), SPACE['xl'])
                self.assertEqual(window.task_list.spacing(), SPACE['xs'])
            finally:
                window.close()


if __name__ == '__main__':
    unittest.main()
