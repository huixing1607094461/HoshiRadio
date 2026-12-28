"""Exercise layered listening with synthetic captions, a silent WAV and real Qt controls."""
from contextlib import contextmanager
from html import escape
import sys
import unittest
from unittest.mock import patch

import test_library as library


LINE = 'ご飯を食べている。<b>声</b>'
NOTE = '「ている」表示正在进行。'


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class BlindListening(library.Fixtures):
    launch = library.Interface.launch
    wait_for = library.Interface.wait_for

    def setUp(self):
        super().setUp()
        from Hasu import QApplication
        self.app = QApplication.instance() or QApplication([])
        self.enterContext(patch('workspace35.HOME', self.home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.home/'fake.dpapi'))
        library.write(self.folder/'turbo10.json', [[0, 3, 'こんにちは。', False], [4, 8, LINE, False]])
        library.write(self.folder/'notebook35.json', {'4|'+LINE: {'notes': {LINE: NOTE}, 'zh': '正在吃饭。'}})
        self.w = w = self.launch()
        w.resize(1280, 800)
        w.shelf.continue_top()
        self.wait_for(lambda: w.player.duration() > 0)
        w.lines.setCurrentRow(1)
        self.app.processEvents()
        self.assertEqual(w.notes.toPlainText(), NOTE)

    def key(self, widget, key):
        from PySide6.QtTest import QTest
        host = widget.window()
        # WA_DontShowOnScreen keeps the fixture isolated. Shortcuts still need an active host.
        host.windowHandle().requestActivate()
        self.wait_for(host.isActiveWindow)
        widget.setFocus()
        QTest.keyClick(widget, key)
        self.app.processEvents()

    @contextmanager
    def peek(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        w = self.w
        QTest.mousePress(w.reveal, Qt.LeftButton)
        try:
            self.assertTrue(w.peeking)
            self.assertEqual(w.blind_stage(), 3)
            self.assertFalse(w.hidden_answers or w.video.cover.isVisible())
            self.assertFalse(any(p.isVisible() for p in (w.left_column, w.right_column, w.side)))
            self.assertEqual(w.zh_caption.text(), '正在吃饭。')
            self.assertNotIn('href=', w.jp_caption.text())
            self.assertEqual(w.blind_note.toPlainText(), NOTE)
            yield
        finally:
            QTest.mouseRelease(w.reveal, Qt.LeftButton)

    def assert_hidden(self, level):
        w = self.w
        self.assertFalse(w.peeking)
        self.assertEqual((w.blind_stage(), w.blind_level.currentIndex()), (level, level))
        self.assertTrue(w.hidden_answers and w.video.cover.isVisible())
        self.assertFalse(any(p.isVisible() for p in (
            w.left_column, w.right_column, w.side, w.notes, w.edit, w.guide, w.program_name,
            w.zh_caption, w.blind_note)))
        self.assertEqual((w.zh_caption.text(), w.blind_note.toPlainText()), ('', ''))
        self.assertEqual((w.jp_caption.toolTip(), w.zh_caption.toolTip()), ('', ''))
        self.assertNotIn('href=', w.jp_caption.text())
        if level == 0:
            self.assertEqual(w.jp_caption.text(), '')
            self.assertEqual(w.video.band, (True, 0, 100))
            self.assertEqual(w.video.cover.rect(), w.video.sceneRect())
        else:
            self.assertTrue(w.jp_caption.isVisible())
            self.assertEqual(w.video.band, (True, w.top.value(), w.height_pct.value()))

    def test_levels_detail_links_saved_word_grammar_and_mask(self):
        w = self.w
        w.subtitle_mode.setCurrentIndex(2)
        w.mask.setChecked(True)
        w.colors.setChecked(False)
        w.saved_words = {'食べる': '已收藏'}
        w.blind.click()
        self.assertTrue(w.blind_level.isVisible() and not w.subtitle_mode.isVisible())
        self.assertEqual([w.blind_level.itemText(i) for i in range(w.blind_level.count())],
                         ['纯听', '日文', '假名重点', '译文讲解'])
        self.assertFalse(w.mask.isEnabled())
        w.top.setValue(64)
        w.height_pct.setValue(22)
        self.assert_hidden(0)
        with patch.object(w, 'lookup') as lookup:
            for level in (1, 2):
                w.blind_level.setCurrentIndex(level)
                self.assert_hidden(level)
                text = w.jp_caption.text()
                self.assertNotIn('<b>', text)
                if level == 1:
                    self.assertEqual(text, escape(LINE))
                else:
                    for marker in ('〔たべ〕', 'background-color:', 'text-decoration:underline'):
                        self.assertIn(marker, text)
                w.jp_caption.linkActivated.emit('0')
                lookup.assert_not_called()
            w.blind_level.setCurrentIndex(3)
            self.assertFalse(w.hidden_answers or w.video.cover.isVisible() or w.reveal.isVisible())
            self.assertTrue(w.right_column.isVisible() and w.side.isVisible())
            self.assertEqual(w.zh_caption.text(), '正在吃饭。')
            self.assertTrue(w.notes.isVisible() and w.blind_note.isReadOnly())
            self.assertEqual(w.notes.toPlainText(), NOTE)
            self.assertFalse(w.blind_note.isVisible())
            self.assertEqual(w.blind_note.toPlainText(), '')
            self.assertIn('href=', w.jp_caption.text())
            w.jp_caption.linkActivated.emit('0')
            lookup.assert_called_once_with(0)
        w.blind.click()
        self.assertTrue(w.subtitle_mode.isVisible() and not w.blind_level.isVisible())
        self.assertEqual((w.subtitle_mode.currentIndex(), w.jp_caption.text()), (2, ''))
        self.assertEqual(w.video.band, (True, 64, 22))
        self.assertFalse(w.colors.isChecked() or w.blind_note.isVisible())
        self.assertTrue(w.mask.isEnabled())

    def test_full_explanation_follows_side_panel_focus_and_fullscreen(self):
        w = self.w
        w.blind.click()
        w.blind_level.setCurrentIndex(3)

        def check(in_player):
            self.app.processEvents()
            self.assertEqual(w.blind_stage(), 3)
            self.assertEqual(w.blind_note.isVisible(), in_player)
            self.assertEqual(w.blind_note.toPlainText(), NOTE if in_player else '')
            # A maximized host can remain visible behind its separate playback window.
            in_panel = w.notes.isVisible() and w.notes.window() is w.screen_frame.window()
            self.assertEqual(in_panel, not in_player)
            self.assertEqual(w.notes.toPlainText(), NOTE)

        check(False)
        for control in (w.show_right, w.focus_mode, w.full_button):
            control.click()
            check(True)
            control.click()
            check(False)
        w.showMaximized()
        self.app.processEvents()
        w.full_button.click()
        self.assertIsNotNone(w.full_surface)
        check(True)
        w.full_surface.close()
        check(False)

    def test_time_preview_never_shows_other_lines_in_blind_mode(self):
        w = self.w
        t = w.track
        t.preview_at(1000, 100)
        self.assertIn('こんにちは', t.preview.text())
        w.blind.click()
        for level in range(4):
            w.blind_level.setCurrentIndex(level)
            self.assertFalse(t.preview.isVisible())
            self.assertEqual(t.preview.text(), '')
            t.preview_at(1000, 100)
            self.assertTrue(t.preview.isVisible())
            self.assertEqual(t.preview.text(), '00:01')
            if level < 3:
                with self.peek():
                    self.assertEqual(w.describe_position(1000), '00:01')
                self.assert_hidden(level)
        w.blind.click()
        self.assertIn('こんにちは', w.describe_position(1000))
        self.assertEqual(w.lines.currentRow(), 1)

    def test_popup_deactivation_and_interrupted_press(self):
        from PySide6.QtCore import QEvent, Qt
        from PySide6.QtGui import QFocusEvent
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QDialog, QMenu
        import test_words
        w = self.w
        self.assertIsNotNone(test_words.Popup.drag(self, w, '食べる'))
        w.blind.click()
        self.assertIsNone(w.notes.popup)
        w.blind_level.setCurrentIndex(2)
        for obj, event in ((w, QEvent(QEvent.WindowDeactivate)),
                           (w.reveal, QFocusEvent(QEvent.FocusOut, Qt.PopupFocusReason)),
                           (w.reveal, QEvent(QEvent.UngrabMouse))):
            with self.peek():
                self.app.sendEvent(obj, event)
                self.assert_hidden(2)
        menu = QMenu(w)
        menu.addAction('练习菜单')
        dialog = QDialog(w)
        dialog.setWindowModality(Qt.WindowModal)
        for window in (menu, dialog):
            window.setAttribute(Qt.WA_DontShowOnScreen)
            with self.peek():
                try:
                    window.show()
                    QTest.keyClick(window, Qt.Key_F8)
                    self.assert_hidden(2)
                finally:
                    window.close()
        with self.peek():
            w.reveal.setEnabled(False)
            self.assert_hidden(2)

    def test_hold_then_change_line_level_or_page(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        w = self.w
        w.blind.click()
        with self.peek():
            w.blind_level.setCurrentIndex(1)
            self.assert_hidden(1)
        with self.peek():
            w.lines.setCurrentRow(0)
            QTest.mouseMove(w.reveal, w.reveal.rect().center())
            self.assert_hidden(1)
            self.assertEqual(w.jp_caption.text(), 'こんにちは！')
        w.blind_level.setCurrentIndex(3)
        self.assertEqual(w.zh_caption.text(), '你好。')
        self.assertEqual(w.blind_note.toPlainText(), '')
        w.blind_level.setCurrentIndex(1)
        w.lines.setCurrentRow(1)
        with self.peek():
            w.switch('library')
            self.assertFalse(w.peeking)
        for page in ('library', 'review', 'home'):
            w.switch(page)
            self.key(w.nav[page], Qt.Key_F8)
            self.assertTrue(w.blind.isChecked())
        w.switch('studio')
        self.assert_hidden(1)
        self.assertEqual(w.jp_caption.text(), escape(LINE))

    def test_f8_preserves_unsaved_text_questions_and_display_settings(self):
        from PySide6.QtCore import QEvent, Qt
        from PySide6.QtGui import QKeyEvent
        w = self.w
        w.subtitle_mode.setCurrentIndex(3)
        w.show_left.setChecked(False)
        w.context_dialog.set_question('练习问题')
        w.edit.setText('校正中')
        self.key(w.edit, Qt.Key_F8)
        self.app.sendEvent(w.full_button, QKeyEvent(QEvent.KeyPress, Qt.Key_F8, Qt.NoModifier, '', True))
        self.assert_hidden(0)
        w.blind_level.setCurrentIndex(3)
        self.assertFalse(w.blind_note.isVisible())
        self.assertEqual(w.blind_note.toPlainText(), '')
        self.key(w.full_button, Qt.Key_F8)
        self.assertFalse(w.blind.isChecked() or w.left_column.isVisible() or w.video.cover.isVisible())
        self.assertEqual((w.jp_caption.text(), w.zh_caption.text()), ('', ''))
        self.assertEqual(w.edit.text(), '校正中')
        self.assertEqual(w.context_dialog.question.toPlainText(), '练习问题')
        w.edit.setText(LINE)
        self.key(w.full_button, Qt.Key_F8)
        self.assert_hidden(0)

    def test_f8_and_peek_in_both_fullscreen_hosts(self):
        from PySide6.QtCore import Qt
        w = self.w
        w.blind.click()
        for maximized in (False, True):
            if maximized:
                w.showMaximized()
                self.app.processEvents()
            with self.peek():
                w.full_button.click()
                self.app.processEvents()
                self.assert_hidden(0)
            host = w.full_surface if maximized else w
            self.assertTrue(host.isFullScreen())
            self.assertIs(w.screen_frame.window(), host)
            self.key(w.full_button, Qt.Key_F8)
            self.assertFalse(w.blind.isChecked())
            self.key(w.full_button, Qt.Key_F8)
            self.assert_hidden(0)
            w.track.preview_at(1000, 100)
            self.assertEqual(w.track.preview.text(), '00:01')
            w.blind_level.setCurrentIndex(3)
            self.assertEqual(w.blind_note.toPlainText(), NOTE)
            self.assertTrue(w.blind_note.isVisible())
            self.assertIs(w.blind_note.window(), host)
            w.blind_level.setCurrentIndex(0)
            with self.peek():
                self.assertTrue(w.blind_note.isVisible())
                self.key(w.full_button, Qt.Key_Escape if maximized else Qt.Key_F11)
            self.assertFalse(w.playback_full)
            self.assertIsNone(w.full_surface)
            self.assertIs(w.screen_frame.window(), w)
            self.assert_hidden(0)
