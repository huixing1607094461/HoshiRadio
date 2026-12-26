"""Mouse and keyboard interaction checks with a temporary two-sentence program."""
import sys
import unittest
from unittest.mock import patch

import test_library as library


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class Interactions(library.Fixtures):
    launch = library.Interface.launch
    wait_for = library.Interface.wait_for

    def setUp(self):
        super().setUp()
        from Hasu import QApplication
        self.app = QApplication.instance() or QApplication([])
        self.enterContext(patch('workspace35.HOME', self.home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.home/'fake.dpapi'))
        self.w = self.launch()
        self.w.switch('library')
        self.app.processEvents()

    def test_button_focus_does_not_draw_a_box(self):
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QPainter, QPixmap
        from PySide6.QtWidgets import QStyle, QStyleOptionButton

        def render(button, focused, pressed):
            option = QStyleOptionButton()
            button.initStyleOption(option)
            option.state &= ~(QStyle.State_HasFocus | QStyle.State_Sunken)
            if focused:
                option.state |= QStyle.State_HasFocus
            if pressed:
                option.state |= QStyle.State_Sunken
            image = QPixmap(button.size())
            image.fill(Qt.transparent)
            with QPainter(image) as painter:
                button.style().drawControl(QStyle.CE_PushButton, option, painter, button)
            return image.toImage()

        w = self.w
        for button in (w.start, w.nav['library'], w.shelf.resume, w.tools, w.local_btn):
            for pressed in (True, False):
                with self.subTest(button=button.objectName(), pressed=pressed):
                    self.assertEqual(render(button, True, pressed), render(button, False, pressed))

    def test_rapid_navigation_and_blocked_switch(self):
        from PySide6.QtTest import QTest
        w = self.w
        nav = w.navigation
        with patch('interaction.motion_enabled', return_value=True):
            w.nav['search'].click()
            QTest.qWait(40)
            w.nav['studio'].click()
            self.wait_for(lambda:nav.marker == w.nav['studio'].geometry())
            self.assertEqual(nav.marker, w.nav['studio'].geometry())
            self.assertIs(w.focusWidget(), w.lines)
            w.processing = True
            try:
                w.nav['library'].click()
                self.assertIs(nav.tabs[nav.index], w.nav['studio'])
                self.assertTrue(w.nav['studio'].isChecked())
                self.assertFalse(w.nav['library'].isChecked())
            finally:
                w.processing = False
        with patch('interaction.motion_enabled', return_value=False):
            w.nav['search'].click()
            self.assertEqual(nav.marker, w.nav['search'].geometry())
            self.assertIs(w.focusWidget(), w.shelf.text)

    def test_cover_keyboard_pointer_and_cancel(self):
        from interaction import ProgramCover
        from PySide6.QtCore import Qt, QPoint, QEvent
        from PySide6.QtGui import QFocusEvent
        from PySide6.QtTest import QTest
        w = self.w
        cover = w.shelf.cards.itemAt(0).widget().findChild(ProgramCover)
        with patch('interaction.motion_enabled', return_value=False), patch.object(w, 'open_entry') as opened:
            cover.action.setFocus(Qt.TabFocusReason)
            # Offscreen windows receive no native focus or hover events.
            self.app.sendEvent(cover.action, QFocusEvent(QEvent.FocusIn, Qt.TabFocusReason))
            self.assertEqual(cover.amount, 1.)
            QTest.mousePress(cover, Qt.LeftButton)
            QTest.mouseRelease(cover, Qt.LeftButton, pos=QPoint(-10, 30))
            opened.assert_not_called()
            QTest.mouseClick(cover, Qt.LeftButton)
            opened.assert_called_once_with(w.shelf.entries[0])
            opened.reset_mock()
            QTest.keyClick(cover.action, Qt.Key_Space)
            opened.assert_called_once_with(w.shelf.entries[0])

    def test_preview_does_not_seek_or_reveal_blind_answers(self):
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest
        w = self.w
        w.shelf.continue_top()
        self.wait_for(lambda: w.track.maximum()>0)
        t = w.track
        before = (t.value(), w.lines.currentRow(), w.player.position())
        mid = QPoint(t.width()//2, t.height()//2)
        from PySide6.QtCore import QEvent, QPointF
        from PySide6.QtGui import QMouseEvent
        self.app.sendEvent(t, QMouseEvent(QEvent.MouseMove, QPointF(mid),
            QPointF(t.mapToGlobal(mid)), Qt.NoButton, Qt.NoButton, Qt.NoModifier))
        self.assertIn('ご飯', t.preview.text())
        self.assertTrue(t.preview.isVisible())
        self.assertLess(t.preview.geometry().bottom(), w.stack.geometry().bottom())
        self.assertEqual(before, (t.value(), w.lines.currentRow(), w.player.position()))
        self.assertIn('こんにちは！', w.describe_position(1000))
        self.assertEqual(w.describe_position(3500), '00:03')
        w.blind.setChecked(True)
        self.assertFalse(t.preview.isVisible())
        self.assertEqual(t.preview.text(), '')
        self.assertEqual(w.describe_position(6000), '00:06')
        w.blind.setChecked(False)
        w.subtitle_mode.setCurrentIndex(2)
        self.assertIn('吃饭了', w.describe_position(6000))
        w.subtitle_mode.setCurrentIndex(3)
        self.assertEqual(w.describe_position(6000), '00:06')
        w.subtitle_mode.setCurrentIndex(0)
        w.offset.setValue(1.)
        self.assertEqual(w.describe_position(4500), '00:04')
        self.assertIn('ご飯', w.describe_position(5100))
        QTest.mousePress(t, Qt.LeftButton, pos=mid)
        self.assertTrue(t.preview.isVisible())
        QTest.mouseRelease(t, Qt.LeftButton, pos=mid)
        self.assertFalse(t.preview.isVisible())
        self.assertFalse(w.player.isPlaying())
