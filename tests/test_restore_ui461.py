"""Only synthetic legacy lessons, archives and local test windows."""
import sys
import unittest
from unittest.mock import patch
import zipfile

import test_library as library
import archive35


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class RestoreWindow(library.Fixtures):
    launch = library.Interface.launch
    wait_for = library.Interface.wait_for

    def setUp(self):
        super().setUp()
        from Hasu import QApplication
        self.app = QApplication.instance() or QApplication([])
        self.enterContext(patch('workspace35.HOME', self.home))
        self.enterContext(patch('Hasu.HOME', self.home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.home/'fake.dpapi'))
        self.source = self.home/'old.zip'
        self.words = self.home/archive35.VOCAB
        self.words.write_bytes(b'before')
        archive35.backup(self.home, self.source)
        self.words.write_bytes(b'after')
        self.warning = self.enterContext(patch('workspace35.QMessageBox.warning'))
        self.info = self.enterContext(patch('workspace35.QMessageBox.information'))
        self.critical = self.enterContext(patch('workspace35.QMessageBox.critical'))
        self.enterContext(patch('workspace35.QFileDialog.getOpenFileName', return_value=(str(self.source), '')))
        self.w = self.launch()
        self.wait_for(self.w.account_page.idle)

    def preview(self):
        w = self.w
        w.archive(True)
        self.assertTrue(w.archiving, w.status.text())
        self.wait_for(lambda: w.restore_preview is not None or not w.archiving)
        self.assertIsNotNone(w.restore_preview, str(self.warning.call_args))
        self.assertEqual(self.words.read_bytes(), b'after')
        return w.restore_preview

    def old_lesson(self):
        w = self.w
        w.shelf.continue_top()
        self.wait_for(lambda: w.player.duration() > 0)
        w.seek(4800)
        self.wait_for(lambda: w.lines.currentRow() == 1)
        w.edit.setText('未保存の文')
        w.context_dialog.set_question('未发送的追问')

    def check_draft(self):
        w = self.w
        self.wait_for(lambda: w.player.position() == 4800)
        self.assertTrue(w.isEnabled() and not w.archiving and not w.retired)
        self.assertEqual(w.lines.currentRow(), 1)
        self.assertEqual(w.edit.text(), '未保存の文')
        self.assertEqual(w.context_dialog.question.toPlainText(), '未发送的追问')
        self.assertEqual(self.words.read_bytes(), b'after')

    def test_preview_enter_defaults_to_cancel_and_keeps_current_lesson(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        self.old_lesson()
        d = self.preview()
        self.assertIn(archive35.VOCAB, d.plan.replaced)
        self.assertEqual(d.files.model().rowCount(), len(d.plan.names))
        self.assertTrue(d.cancel_btn.isDefault())
        QTest.keyClick(d, Qt.Key_Return)
        self.assertIsNone(self.w.restore_preview)
        self.check_draft()

    def test_confirm_installs_legacy_archive_and_keeps_snapshot(self):
        d = self.preview()
        d.apply_btn.click()
        self.wait_for(lambda: not self.w.archiving)
        self.assertTrue(self.w.today.restored, str(self.warning.call_args))
        self.assertEqual(self.words.read_bytes(), b'before')
        saved, = (self.home/'学习备份').glob('恢复前-*.zip')
        with zipfile.ZipFile(saved) as z:
            self.assertEqual(z.read(archive35.VOCAB), b'after')

    def test_changed_archive_cannot_overwrite_after_confirmation(self):
        self.old_lesson()
        d = self.preview()
        self.source.write_bytes(b'changed')
        d.apply_btn.click()
        self.wait_for(lambda: not self.w.archiving)
        self.warning.assert_called_once()
        self.check_draft()

    def test_invalid_archive_and_progress_cancel_never_confirm(self):
        from PySide6.QtWidgets import QPushButton
        w = self.w
        with patch('archive35.restore') as restore:
            w.archive(True)
            cancel = w.progress.findChild(QPushButton)
            enabled = cancel.isEnabled()
            cancel.click()
            self.wait_for(lambda: not w.archiving or w.restore_preview is not None)
            if w.restore_preview:
                w.restore_preview.reject()
                self.fail('The cancellation did not prevent the preview')
            self.assertTrue(enabled)
            self.assertIsNone(w.restore_preview)
            self.warning.assert_not_called()
            self.source.write_bytes(b'broken')
            w.archive(True)
            self.wait_for(lambda: not w.archiving)
            self.warning.assert_called_once()
            self.assertIsNone(w.restore_preview)
            self.assertTrue(w.isEnabled())
            restore.assert_not_called()
        self.assertEqual(self.words.read_bytes(), b'after')

    def test_switching_libraries_invalidates_confirmation(self):
        d = self.preview()
        with patch.object(self.w, 'study_home', self.home/'other'), patch('archive35.restore') as restore:
            d.apply_btn.click()
            self.assertFalse(self.w.archiving)
            restore.assert_not_called()

    def test_pending_rollback_stops_session_even_if_preview_canceled(self):
        with patch('archive35.preview', side_effect=archive35.PendingError):
            self.w.archive(True)
            self.w.progress.cancel()
            self.wait_for(lambda: not self.w.archiving)
        self.critical.assert_called_once()
        self.assertTrue(self.w.retired and self.w.today.restored)

    def test_manual_backup_saves_without_restore_dialog(self):
        target = self.home/'manual.zip'
        with patch('workspace35.QFileDialog.getSaveFileName', return_value=(str(target), '')):
            self.w.archive(False)
            self.wait_for(lambda: not self.w.archiving)
        self.assertIsNone(self.w.restore_preview)
        self.info.assert_called_once()
        with zipfile.ZipFile(target) as z:
            self.assertEqual(z.read(archive35.VOCAB), b'after')
