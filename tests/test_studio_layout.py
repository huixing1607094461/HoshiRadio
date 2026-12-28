"""Exercise the actual three-pane studio with a disposable, offline lesson."""
import json
import sys
import unittest
from unittest.mock import patch

import test_library as library


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class StudioLayoutTests(library.Fixtures):
    launch = library.Interface.launch
    wait_for = library.Interface.wait_for

    def setUp(self):
        super().setUp()
        from Hasu import QApplication, QMessageBox
        self.app = QApplication.instance() or QApplication([])
        self.enterContext(patch('workspace35.HOME', self.home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.home/'fake.dpapi'))
        self.enterContext(patch('context362.QMessageBox.question', return_value=QMessageBox.Yes))
        self.w = self.launch()
        self.w.resize(1280, 800)
        self.w.shelf.continue_top()
        self.wait_for(lambda: self.w.player.duration()>0)
        self.app.processEvents()

    def test_drag_and_fullscreen(self):
        from PySide6.QtTest import QTest
        from PySide6.QtCore import Qt, QPoint
        w = self.w
        self.assertEqual(w.base_split.count(), 3)
        self.assertFalse(w.context_dialog.isWindow())
        for i, delta in ((1, 18), (2, -18)):
            handle = w.base_split.handle(i)
            old = w.base_split.sizes()
            p = handle.rect().center()
            QTest.mousePress(handle, Qt.LeftButton, Qt.NoModifier, p)
            QTest.mouseMove(handle, p+QPoint(delta,0), 15)
            QTest.mouseRelease(handle, Qt.LeftButton)
            self.assertNotEqual(w.base_split.sizes(), old)
        old = w.base_split.sizes()
        w.seek(1200)
        w.full_button.click()
        self.app.processEvents()
        self.assertTrue(w.isFullScreen() and w.player.position()>=1100)
        for pane in [w.left_column, w.right_column, w.side, w.nav_frame, w.footer]:
            self.assertFalse(pane.isVisible())
        self.assertTrue(w.stack.isVisible() and w.full_button.isVisible())
        QTest.keyClick(w.full_button, Qt.Key_Escape)
        self.app.processEvents()
        self.assertFalse(w.isFullScreen())
        self.assertTrue(all(abs(a-b)<=2 for a,b in zip(old,w.base_split.sizes())))
        w.show_left.click()
        w.blind.setChecked(True)
        self.assertTrue(w.right_column.isHidden() and w.side.isHidden())
        w.blind.setChecked(False)
        self.assertTrue(w.left_column.isHidden() and w.right_column.isVisible())

    def test_scope_drafts_and_late_reply(self):
        w = self.w
        d = w.context_dialog
        d.set_question('为什么？')
        with patch.object(w, 'ask_context') as send:
            d.send()
            request = send.call_args.args[0]
        w.lines.setCurrentRow(1)
        other = w.context_dialog
        self.assertIsNot(other, d)
        other.set_question('另一句')
        w.emit('context_done', (request, '原句回答', 21, ''))
        w.tick()
        self.assertNotIn('原句回答', other.history.toPlainText())
        w.lines.setCurrentRow(0)
        self.assertIn('原句回答', w.context_dialog.history.toPlainText())
        w.lines.setCurrentRow(1)
        self.assertEqual(w.context_dialog.question.toPlainText(), '另一句')
        w.sentences.select((0,1))
        self.assertEqual(w.context_dialog.mode, 'passage')
        self.assertTrue(w.passage.notes.isVisible())
        w.passage.leave()
        self.assertEqual(w.context_dialog.mode, 'single')
        self.assertEqual(len(json.loads((self.folder/'questions362.json').read_text('utf8'))), 1)

    def test_search_reading_and_control_strip(self):
        w = self.w
        w.search_line.setText('饭')
        w.find_line()
        self.assertEqual(w.lines.currentRow(), 1)
        self.assertIn('たべ', w.guide.text())
        w.highlight_words(0,1)
        self.assertTrue(w.edit.selectedText())
        w.expand_lines.click()
        self.assertTrue(w.word_frame.isHidden())
        w.expand_lines.click()
        self.assertTrue(w.word_frame.isVisible())
        for width in (1120, 1280, 1600):
            w.resize(width, 800)
            self.app.processEvents()
            controls = [w.pause,w.replay,w.loop_button,w.pause_each,w.blind,w.speed,
                        w.subtitle_mode,w.full_button,w.player_more]
            for left,right in zip(controls,controls[1:]):
                self.assertLess(left.geometry().right(),right.x())
                self.assertLessEqual(abs(left.geometry().center().y()-right.geometry().center().y()),1)
        w.player_more.click()
        self.app.processEvents()
        self.assertTrue(w.mask.isVisible() and w.offset.isVisible())
        w.mask.window().close()
