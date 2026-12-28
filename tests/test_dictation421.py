"""Offline Windows dictation with a disposable lesson and real Qt input events."""
import io
import shutil
import sys
import unittest
from unittest.mock import patch
import wave

import test_library as library


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class Dictation(library.Fixtures):
    launch = library.Interface.launch
    wait_for = library.Interface.wait_for

    def setUp(self):
        super().setUp()
        from Hasu import QApplication
        self.app = QApplication.instance() or QApplication([])
        self.enterContext(patch('workspace35.HOME', self.home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.home/'fake.dpapi'))
        library.write(self.folder/'notebook35.json', {'0|こんにちは。': {'notes': {'こんにちは！': '问候语'}}})
        self.w = w = self.launch()
        self.addCleanup(self.close_dialog)
        w.resize(1280, 800)
        w.shelf.continue_top()
        self.wait_for(lambda: w.player.duration() > 0)
        self.assertEqual(w.lines.currentRow(), 0)
        self.assertEqual((w.edit.text(), w.notes.toPlainText()), ('こんにちは！', '问候语'))

    def close_dialog(self):
        if self.w.dictation_dialog is not None:
            self.w.dictation_dialog.close()
        self.app.processEvents()

    def start(self, button=None):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QMenu
        w = self.w
        if button is w.dictation_button:
            menu = w.player_more.findChild(QMenu)
            menu.setAttribute(Qt.WA_DontShowOnScreen)
            w.player_more.click()
            self.app.processEvents()
            self.assertTrue(menu.isVisible())
        if button is None:
            w.open_dictation()
        else:
            self.assertTrue(button.isVisible() and button.isEnabled())
            QTest.mouseClick(button, Qt.LeftButton)
        d = w.dictation_dialog
        self.assertIsNotNone(d)
        self.assertIsNone(self.app.activePopupWidget())
        if button is w.dictation_button:
            self.assertFalse(menu.isVisible())
        self.assertIs(d.parentWidget(), w.full_surface or w)
        d.windowHandle().requestActivate()
        self.wait_for(d.isActiveWindow)
        self.assertTrue(d.input.hasFocus())
        self.assertEqual((d.input.toPlainText(), d.reference.toPlainText()), ('', ''))
        self.assertTrue(w.blind.isChecked() and w.hidden_answers and not w.peeking)
        self.assertEqual(w.video.band, (True, 0, 100))
        self.assertFalse(w.player.isPlaying())
        self.assertIsNot(d.session.player, w.player)
        return d

    def assert_clip(self, d, index):
        self.wait_for(d.session.player.isPlaying)
        self.assertEqual((d.session.index, d.session.count), (index, 2))
        self.assertIs(d.session.player.sourceDevice(), d.session.buffer)
        with wave.open(io.BytesIO(bytes(d.session.buffer.data()))) as audio:
            start, end = self.w.bounds(index)
            self.assertEqual(audio.getnframes(), round((end-start)*audio.getframerate()))
        self.assertFalse(self.w.player.isPlaying())

    def test_menu_replay_saved_correction_and_drafts_stay_in_dialog(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        w = self.w
        files = [self.folder/name for name in ('turbo10.json', 'edits.json', 'ocr-0.7.json', 'notebook35.json')]
        before = [p.read_bytes() for p in files]
        w.offset.setValue(-0.5)
        w.seek(700)
        w.edit.setText('未保存的校正')
        w.context_dialog.set_question('未发出的问题')
        w.player.play()
        self.wait_for(w.player.isPlaying)
        d = self.start(w.dictation_button)
        self.assert_clip(d, 0)
        pos = w.player.position()
        self.assertFalse(d.previous.isEnabled())
        self.assertTrue(d.next.isEnabled())
        self.assertTrue(d.reference.isReadOnly() and not d.input.isReadOnly())
        self.assertLessEqual(abs(d.input.width()-d.reference.width()), 1)
        d.input.setPlainText('听写甲')
        d.reveal.click()
        self.assertEqual(d.reference.toPlainText(), 'こんにちは！')
        d.session.stop()
        d.replay.click()
        self.assert_clip(d, 0)
        self.assertEqual((d.input.toPlainText(), d.reference.toPlainText()), ('听写甲', 'こんにちは！'))
        d.next.click()
        self.assert_clip(d, 1)
        self.assertFalse(d.next.isEnabled())
        QTest.keyClick(d.input, Qt.Key_Z, Qt.ControlModifier)
        self.assertEqual((d.input.toPlainText(), d.reference.toPlainText()), ('', ''))
        d.input.setPlainText('听写乙')
        d.reveal.click()
        self.assertEqual(d.reference.toPlainText(), 'ご飯を食べた。')
        d.previous.click()
        self.assert_clip(d, 0)
        self.assertEqual((d.input.toPlainText(), d.reference.toPlainText()), ('听写甲', ''))
        d.next.click()
        self.assertEqual((d.input.toPlainText(), d.reference.toPlainText()), ('听写乙', ''))
        self.assertEqual((w.lines.currentRow(), w.player.position()), (0, pos))
        d.close_button.click()
        self.assertFalse(d.session.buffer.isOpen() or d.session.player.isPlaying())
        self.assertEqual(d.session.buffer.size(), 0)
        self.assertIsNone(w.dictation_dialog)
        self.assertFalse(w.blind.isChecked() or w.player.isPlaying())
        self.assertEqual(w.edit.text(), '未保存的校正')
        self.assertEqual(w.context_dialog.question.toPlainText(), '未发出的问题')
        self.assertEqual([p.read_bytes() for p in files], before)
        self.assertEqual(self.start().session.index, 0)

    def test_ime_commit_and_typing_do_not_trigger_studio_shortcuts(self):
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QInputMethodEvent
        from PySide6.QtTest import QTest
        w = self.w
        d = self.start()
        d.session.stop()
        field = d.input
        before = w.vol.value(), w.lines.currentRow(), w.player.position()
        self.app.sendEvent(field, QInputMethodEvent('たべた', []))
        self.assertEqual(field.toPlainText(), '')
        commit = QInputMethodEvent()
        commit.setCommitString('食べた')
        self.app.sendEvent(field, commit)
        QTest.keyClick(field, Qt.Key_Return)
        QTest.keyClicks(field, 'rade ')
        self.assertEqual(field.toPlainText(), '食べた\nrade ')
        QTest.keyClick(field, Qt.Key_Z, Qt.ControlModifier)
        self.assertNotEqual(field.toPlainText(), '食べた\nrade ')
        field.redo()
        for key in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down, Qt.Key_F8, Qt.Key_F11):
            QTest.keyClick(field, key)
        QTest.keyClick(field, Qt.Key_Down, Qt.ShiftModifier)
        self.assertEqual((w.vol.value(), w.lines.currentRow(), w.player.position()), before)
        self.assertFalse(w.playback_full or w.passage.rows or d.session.player.isPlaying() or w.player.isPlaying())
        self.assertEqual((w.blind_stage(), d.session.index), (0, 0))
        self.assertEqual((field.toPlainText(), d.reference.toPlainText()), ('食べた\nrade ', ''))
        d.reveal.click()
        field.appendPlainText('追記')
        self.assertEqual(d.reference.toPlainText(), 'こんにちは！')
        d.reveal.click()
        self.assertEqual(d.reference.toPlainText(), '')
        self.assertTrue(field.toPlainText().endswith('追記'))

    def test_blind_button_and_escape_restore_each_fullscreen_host(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        w = self.w
        self.assertFalse(w.blind_dictation.isVisible())
        w.blind.click()
        for level in range(3):
            if level == 2:
                w.showMaximized()
                self.app.processEvents()
            if level:
                w.full_button.click()
                self.app.processEvents()
            w.blind_level.setCurrentIndex(level)
            d = self.start(w.blind_dictation)
            w.open_dictation()
            self.assertIs(w.dictation_dialog, d)
            QTest.keyClick(d.input, Qt.Key_Escape)
            self.app.processEvents()
            self.assertIsNone(w.dictation_dialog)
            self.assertEqual(w.blind_stage(), level)
            self.assertTrue(w.hidden_answers and not w.peeking)
            self.assertEqual(w.playback_full, bool(level))
            if level:
                self.assertEqual(w.full_surface is not None, level == 2)
                w.full_button.click()
                self.app.processEvents()
        w.blind_level.setCurrentIndex(3)
        self.assertFalse(w.blind_dictation.isVisible())
        self.start(w.dictation_button).close()
        self.assertTrue(w.blind.isChecked())
        self.assertEqual(w.blind_stage(), 3)

    def test_missing_audio_still_allows_comparison(self):
        w = self.w
        with patch.object(w, 'wav', self.folder/'missing.wav'):
            d = self.start()
            self.assertIn('音频', d.message.text())
            self.assertTrue(d.session.valid())
            d.input.setPlainText('听写')
            d.replay.click()
            self.assertFalse(d.session.player.isPlaying() or w.player.isPlaying())
            d.reveal.click()
            self.assertEqual((d.input.toPlainText(), d.reference.toPlainText()), ('听写', 'こんにちは！'))
            d.close()

    def test_wrong_page_missing_selection_and_unfinished_courses(self):
        w = self.w
        w.switch('library')
        w.open_dictation()
        self.assertIsNone(w.dictation_dialog)
        w.switch('studio')
        for name, value in (('processing', True), ('analyzing', True), ('downloading', True), ('wav', None)):
            with patch.object(w, name, value):
                w.open_dictation()
                self.assertIsNone(w.dictation_dialog)
        w.lines.setCurrentRow(-1)
        w.open_dictation()
        self.assertIsNone(w.dictation_dialog)
        self.assertIn('选择一句', w.status.text())
        self.assertFalse(w.blind.isChecked())

    def assert_expired(self, d):
        self.wait_for(lambda: not d.input.isEnabled())
        self.assertIn('已变化', d.message.text())
        self.assertEqual((d.input.toPlainText(), d.reference.toPlainText(), d.session.answer()), ('', '', ''))
        self.assertFalse(any(b.isEnabled() for b in (d.previous, d.next, d.replay, d.reveal)))
        self.assertFalse(d.session.player.isPlaying() or d.session.buffer.isOpen())
        d.close()

    def test_same_row_of_another_course_cannot_reuse_answer(self):
        w = self.w
        d = self.start()
        d.input.setPlainText('上期听写')
        d.reveal.click()
        other = self.folder.with_name('2'*20)
        other.mkdir()
        shutil.copyfile(self.folder/'audio.wav', other/'audio.wav')
        lines = [[0, 3, '別の番組。', False], [4, 8, '次の文。', False]]
        library.write(other/'turbo10.json', lines)
        w.load(other/'audio.wav', lines, '节目库', opening={'audio': True})
        self.assert_expired(d)
        d = self.start()
        d.reveal.click()
        self.assertEqual(d.reference.toPlainText(), '別の番組。')

    def test_saved_correction_invalidates_open_reference_before_replay(self):
        w = self.w
        d = self.start()
        d.reveal.click()
        w.edit.setText('おはよう。')
        w.correct()
        d.replay.click()
        self.assert_expired(d)
        self.assertEqual(self.start().session.answer(), 'おはよう。')
