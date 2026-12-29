"""Storage controls only touch disposable, synthetic courses."""
import sys
import threading
import unittest
from unittest.mock import patch

import test_library as library
import cache462


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class StorageWindow(library.Fixtures):
    launch = library.Interface.launch
    wait_for = library.Interface.wait_for

    def setUp(self):
        super().setUp()
        from Hasu import QApplication
        self.app = QApplication.instance() or QApplication([])
        self.enterContext(patch('workspace35.HOME', self.home))
        self.enterContext(patch('Hasu.HOME', self.home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.home/'fake.dpapi'))
        self.main = self.folder/'ocr-0.7.json'
        library.write(self.folder/'course35.json', dict(ocr=self.main.name, title='<b>合成节目</b>'))
        self.copies = [self.folder/name for name in ('ocr-precise-0.5.json', 'ocr-precise-0.7.json')]
        for file in self.copies:
            file.write_bytes(self.main.read_bytes())
        self.w = self.launch()
        self.w.resize(1120, 670)
        self.w.nav['account'].click()
        self.page = self.w.account_page
        self.app.processEvents()

    def open(self):
        self.page.storage_btn.click()
        p = self.page.storage_panel
        self.wait_for(lambda: p.job is None)
        return p

    def select(self, lessons=1):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        p = self.open()
        self.assertEqual([x.name for x in p.model.items], [x.name for x in self.copies] * lessons)
        self.assertFalse(p.clean_btn.isEnabled())
        p.files.setFocus()
        QTest.keyClick(p.files, Qt.Key_Space)
        self.assertTrue(p.clean_btn.isEnabled())
        self.assertEqual(p.model.checked, {0})
        self.assertEqual(p.model.size, self.main.stat().st_size)
        self.wait_for(self.w.backup_schedule._idle)
        return p

    def test_keyboard_selection_cancel_and_independent_sections(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        self.page.backup_btn.click()
        p = self.select()
        self.assertIn('访客', p.library)
        self.assertIn('可清理 2 项', p.summary.text())
        self.assertIn('1 项', p.selection.text())
        self.assertIn('&lt;b&gt;', p.model.index(0).data(Qt.ToolTipRole))
        self.assertEqual(self.page.overview.horizontalScrollBar().maximum(), 0)
        view = self.page.overview.viewport()
        self.wait_for(lambda: view.rect().contains(p.clean_btn.mapTo(view, p.clean_btn.rect().bottomRight())))
        with patch('cache462.clean') as clean:
            p.clean_btn.click()
            self.assertTrue(p.confirm.cancel_btn.isDefault())
            QTest.keyClick(p.confirm, Qt.Key_Return)
            self.assertIsNone(p.confirm)
            self.page.storage_btn.click()
            self.assertTrue(self.page.backup_btn.isChecked())
            self.assertFalse(self.open().model.checked)
            self.w.nav['home'].click()
            self.assertFalse(p.isVisible() or self.page.storage_btn.isChecked())
            clean.assert_not_called()
        self.assertTrue(all(x.is_file() for x in self.copies))

    def test_confirm_only_one_and_discard_old_search_results(self):
        p = self.select()
        self.w.shelf.result_set = [object()]
        p.clean_btn.click()
        p.confirm.apply_btn.click()
        self.wait_for(lambda: p.job is None)
        self.assertIn('已清理 1 项', p.message.text())
        self.assertFalse(self.w.archiving or self.w.shelf.result_set)
        self.assertTrue(self.w.isEnabled())
        self.assertIn('重新搜索', self.w.shelf.message.text())
        self.assertFalse(self.copies[0].exists())
        self.assertEqual(self.copies[1].read_bytes(), self.main.read_bytes())
        self.assertEqual([x.name for x in p.model.items], [self.copies[1].name])
        self.assertFalse(p.model.checked)

    def test_multi_select_confirms_same_titles_distinctly_and_leaves_empty_state(self):
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QListView
        from shutil import copytree
        other = self.folder.with_name('2' * 20)
        copytree(self.folder, other)
        p = self.select(2)
        self.assertEqual(p.model.rowCount(), 4)
        first, third = [p.model.index(i).data() for i in (0, 2)]
        self.assertNotEqual(first, third)
        for i in (1, 2, 3):
            p.model.setData(p.model.index(i), Qt.Checked, Qt.CheckStateRole)
        self.assertEqual(p.model.size, self.main.stat().st_size * 4)
        p.clean_btn.click()
        shown = p.confirm.findChild(QListView).model()
        self.assertEqual(shown.rowCount(), 4)
        self.assertEqual([shown.index(i).data() for i in (0, 2)], [first, third])
        p.confirm.apply_btn.click()
        self.wait_for(lambda: p.job is None)
        self.assertIn('已清理 4 项', p.message.text())
        self.assertIn('暂无', p.summary.text())
        self.assertFalse(p.clean_btn.isVisible() or p.files.isVisible())
        self.assertTrue(self.main.is_file() and (other / self.main.name).is_file())

    def test_changed_cache_skipped_and_busy_or_stale_confirmation_refused(self):
        p = self.select()
        with patch('cache462.clean') as clean:
            p.clean_btn.click()
            with patch.object(self.w, 'processing', True):
                p.confirm.apply_btn.click()
            self.assertIn('正忙', p.message.text())
            p.clean_btn.click()
            with patch.object(self.w, 'study_home', self.home/'other'):
                p.confirm.apply_btn.click()
            clean.assert_not_called()
        p.clean_btn.click()
        self.copies[0].write_bytes(b'changed')
        p.confirm.apply_btn.click()
        self.wait_for(lambda: p.job is None)
        self.assertIn('跳过 1 项', p.message.text())
        self.assertEqual(self.copies[0].read_bytes(), b'changed')

    def test_late_scan_after_cancel_or_fold_is_ignored(self):
        stale = cache462.scan(self.home)
        ready, release, done = threading.Event(), threading.Event(), threading.Event()

        def delayed(home, stop):
            ready.set()
            release.wait(4)
            done.set()
            return stale

        for fold in (False, True):
            ready.clear()
            release.clear()
            done.clear()
            with patch('cache462.scan', side_effect=delayed):
                self.page.storage_btn.click()
                p = self.page.storage_panel
                self.wait_for(ready.is_set)
                job = p.job
                (self.page.storage_btn if fold else p.refresh_btn).click()
                release.set()
                self.wait_for(done.is_set)
                self.assertTrue(job.is_set())
                self.assertFalse(p.model.items)
                self.assertIsNone(p.job)
                if not fold:
                    self.page.storage_btn.click()

    def test_scan_and_cleanup_errors_allow_retry_and_hide_paths(self):
        with patch('cache462.scan', side_effect=OSError(str(self.home))):
            p = self.open()
        self.assertIn('未完成', p.summary.text())
        self.assertNotIn(str(self.home), p.summary.text())
        self.page.storage_btn.click()
        p = self.select()
        with patch('cache462.clean', side_effect=OSError(str(self.home))):
            p.clean_btn.click()
            p.confirm.apply_btn.click()
            self.wait_for(lambda: not p.job)
        self.assertIn('清理未完成', p.message.text())
        self.assertNotIn(str(self.home), p.message.text())
        self.assertTrue(self.w.isEnabled() and not self.w.archiving)
        self.assertEqual(p.model.rowCount(), 2)
