"""Backup controls in a disposable account, without launching the file manager."""
from dataclasses import replace
from datetime import datetime
import sys
import unittest
from unittest.mock import call, patch

import test_library as library
import rolling460


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class BackupWindow(library.Fixtures):
    launch = library.Interface.launch
    wait_for = library.Interface.wait_for

    def setUp(self):
        super().setUp()
        from Hasu import QApplication
        self.app = QApplication.instance() or QApplication([])
        self.enterContext(patch('workspace35.HOME', self.home))
        self.enterContext(patch('Hasu.HOME', self.home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.home / 'fake.dpapi'))
        self.w = self.launch()
        self.w.nav['account'].click()
        self.page = self.w.account_page
        self.page.backup_btn.click()
        self.app.processEvents()
        self.panel = self.page.backup_panel

    def test_manual_archive_and_restore_remain_available_with_schedule_off(self):
        from PySide6.QtWidgets import QLabel
        p = self.panel
        self.assertEqual([p.days.itemData(i) for i in range(p.days.count())], [0, 1, 3, 7])
        self.assertEqual((p.keep.minimum(), p.keep.maximum()), (1, 10))
        self.assertEqual(p.options(), (0, 3))
        self.assertFalse(p.run_btn.isEnabled() or p.save_btn.isEnabled())
        self.assertIn('暂无', p.last.text())
        text = ' '.join(item.text() for item in p.findChildren(QLabel))
        for hint in ('未加密', '原片', '下载', '凭据', '本机', '空闲'):
            self.assertIn(hint, text)
        with patch.object(self.w, 'archive') as archive:
            p.backup_btn.click()
            p.restore_btn.click()
            self.assertEqual(archive.call_args_list, [call(False), call(True)])
        self.assertFalse(rolling460.directory(self.home).exists())

    def test_apply_run_and_disable_only_change_this_library(self):
        p = self.panel
        other = self.home / 'profiles365' / ('a' * 32)
        other.mkdir(parents=True)
        p.days.setCurrentIndex(p.days.findData(3))
        p.keep.setValue(8)
        self.assertEqual(rolling460.load(self.home).days, 0)
        self.assertFalse(p.run_btn.isEnabled())
        p.save_btn.click()
        self.assertTrue(p.run_btn.isEnabled())
        self.assertIn('保留 8 份', p.state.text())
        self.assertEqual(rolling460.load(self.home), rolling460.Settings(3, 8))
        self.wait_for(self.w.backup_schedule._idle)
        p.run_btn.click()
        self.wait_for(lambda: not self.w.archiving)
        saved = rolling460.load(self.home)
        self.assertGreater(saved.last, 0)
        self.assertIn(datetime.fromtimestamp(saved.last).strftime('%Y-%m-%d %H:%M'), p.last.text())
        root = rolling460.directory(self.home)
        self.assertEqual(p.directory.full_text, str(root))
        archives = list(root.glob('*.zip'))
        self.assertEqual(len(archives), 1)
        p.days.setCurrentIndex(0)
        p.save_btn.click()
        self.assertFalse(p.run_btn.isEnabled())
        self.assertEqual(rolling460.load(self.home), replace(saved, days=0))
        self.assertEqual(rolling460.load(other), rolling460.Settings())
        self.assertEqual(list(root.glob('*.zip')), archives)

    def test_failed_save_preserves_draft_and_a_refresh_does_not_commit_it(self):
        p = self.panel
        p.days.setCurrentIndex(1)
        p.keep.setValue(6)
        with patch('rolling460.save', side_effect=OSError(str(self.home))):
            p.save_btn.click()
        self.assertIn('未保存', p.message.text())
        self.assertNotIn(str(self.home), p.message.text())
        p.refresh('自动备份未完成。')
        self.assertEqual(p.options(), (1, 6))
        self.assertTrue(p.save_btn.isEnabled())
        self.assertFalse(p.run_btn.isEnabled())
        p.save_btn.click()
        self.assertEqual(rolling460.load(self.home), rolling460.Settings(1, 6))
        p.keep.setValue(9)
        self.page.backup_btn.click()
        self.page.backup_btn.click()
        self.assertEqual(p.options(), (1, 6))

    def test_invalid_schedule_does_not_rewrite_settings_or_block_manual_archives(self):
        p = self.panel
        path = self.home / rolling460.FILE
        original = b'[' * 3000
        path.write_bytes(original)
        p.refresh()
        p.days.setCurrentIndex(1)
        p.save_btn.click()
        self.assertEqual(path.read_bytes(), original)
        self.assertIn('未保存', p.message.text())
        self.assertFalse(p.run_btn.isEnabled())
        with patch.object(self.w, 'archive') as archive:
            p.backup_btn.click()
            archive.assert_called_once_with(False)

    def test_open_directory_rechecks_location_and_never_opens_a_file_or_stale_library(self):
        p = self.panel
        root = rolling460.directory(self.home)
        with patch('backup_ui460.QDesktopServices.openUrl', return_value=True) as launch:
            p.open_btn.click()
            self.assertFalse(root.exists())
            root.write_text('fixture')
            p.open_btn.click()
            launch.assert_not_called()
            root.unlink()
            root.mkdir()
            p.open_btn.click()
            launch.assert_called_once()
            self.assertEqual(launch.call_args.args[0].toLocalFile().replace('\\', '/'), root.as_posix())
            p.days.setCurrentIndex(1)
            with patch.object(self.w, 'study_home', self.home / 'other'), patch('rolling460.save') as save:
                p.save_btn.click()
                p.open_btn.click()
                save.assert_not_called()
            launch.assert_called_once()

    def test_three_sections_are_independent_and_fold_on_page_exit(self):
        w, page, p = self.w, self.page, self.panel
        w.resize(1120, 670)
        page.appearance_btn.click()
        page.downloads_btn.click()
        w.appearance.dialog.themes['dark'].click()
        for _ in range(2):
            page.backup_btn.click()
            self.app.processEvents()
            self.assertTrue(page.appearance_btn.isChecked() and page.downloads_btn.isChecked())
            self.assertEqual(page.overview.horizontalScrollBar().maximum(), 0)
        view = page.overview.viewport()
        # The body may enter the viewport before the queued header scroll is applied.
        self.wait_for(lambda: (
            view.rect().contains(p.open_btn.mapTo(view, p.open_btn.rect().bottomRight()))
            and view.rect().contains(page.backup_btn.mapTo(view, page.backup_btn.rect().topLeft()))))
        w.nav['home'].click()
        self.assertFalse(page.backup_btn.isChecked() or p.isVisible())
        w.nav['account'].click()
        self.assertFalse(page.backup_btn.isChecked() or p.isVisible())
