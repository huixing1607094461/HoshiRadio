"""The update card runs entirely against local fakes, without launching installers."""
import hashlib
import sys
from threading import Event, get_ident
import time
import unittest
from unittest.mock import patch

import test_library as library
from courses import read, write
import update_service as service


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class UpdateCard(library.Fixtures):
    launch = library.Interface.launch
    wait_for = library.Interface.wait_for

    def setUp(self):
        super().setUp()
        from Hasu import QApplication
        self.app = QApplication.instance() or QApplication([])
        self.enterContext(patch('workspace35.HOME', self.home))
        self.enterContext(patch('Hasu.HOME', self.home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.home / 'fake.dpapi'))
        self.check = self.enterContext(patch.object(service, 'check', return_value=None))
        self.download = self.enterContext(patch.object(service, 'download'))
        self.release = service.Release('4.6.99.1', 1048576, 'a' * 64,
                                       '<img src="missing">测试\n[外部链接](https://example.invalid)', True)
        self.cache = self.home / '.updates'
        self.file = self.cache / self.release.filename
        self.config = self.cache / 'settings.json'
        self.download.return_value = self.file

    def open(self, options=None):
        if options is not None:
            self.cache.mkdir(exist_ok=True)
            write(self.config, options)
        self.w = self.launch()
        self.w.resize(1080, 640)
        self.install = self.enterContext(patch.object(self.w, 'install_update', create=True, return_value=False))
        self.page = self.w.account_page
        self.w.nav['account'].click()
        self.page.update_btn.click()
        self.app.processEvents()
        self.p = self.page.update_panel
        self.assertTrue(self.p.isVisible())
        self.assertEqual(self.p.directory, self.cache)
        return self.p

    def finish(self):
        self.wait_for(lambda: self.p.job is None)

    def test_default_off_keyboard_and_narrow_section(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        p = self.open()
        p.start_auto()
        self.check.assert_not_called()
        self.assertFalse(self.config.exists() or p.auto.isChecked() or p.auto_download.isEnabled())
        self.assertEqual(self.page.overview.horizontalScrollBar().maximum(), 0)
        self.page.update_btn.setFocus()
        QTest.keyClick(self.page.update_btn, Qt.Key_Tab)
        self.assertIs(self.w.focusWidget(), p.check_btn)
        self.page.update_btn.click()
        self.assertFalse(p.isVisible())
        p.check_btn.click()
        self.check.assert_not_called()
        QTest.keyClick(self.page.update_btn, Qt.Key_Return)
        self.assertTrue(p.isVisible())
        p.check_btn.click()
        self.finish()
        self.assertIn('已是最新', p.message.text())
        self.download.assert_not_called()
        self.assertFalse(p.action_btn.isVisible() or p.badge.isVisible())

    def test_explicit_install_and_postpone_keep_navigation_and_notes_safe(self):
        self.check.return_value = self.release
        p = self.open()
        title = p.tab.text()
        p.check_btn.click()
        self.finish()
        self.assertTrue(p.badge.isVisible())
        self.assertEqual(title, p.tab.text())
        self.assertIn('测试版', p.message.text())
        self.assertIn(self.release.version, self.page.update_btn.text())
        self.assertTrue(p.notes.isReadOnly())
        self.assertEqual(p.notes.toPlainText(), self.release.notes)
        self.download.assert_not_called()
        p.action_btn.click()
        self.finish()
        self.assertEqual(self.download.call_args.args, (self.release, self.cache))
        self.assertEqual(p.action_btn.text(), '安装更新')
        self.install.assert_not_called()
        self.install.side_effect = [RuntimeError('请先保存'), False]
        p.action_btn.click()
        self.assertIn('请先保存', p.message.text())
        p.action_btn.click()
        self.install.assert_called_with(self.release, self.file)
        self.assertIn('暂缓', p.message.text())
        p.later_btn.click()
        self.assertFalse(p.isVisible() or p.badge.isVisible() or self.page.update_btn.isChecked())
        self.assertEqual(read(self.config, {})['dismissed'], self.release.version)
        self.page.update_btn.click()
        self.assertEqual(p.action_btn.text(), '安装更新')
        self.assertTrue(self.w.isVisible())

    def test_enable_now_then_limit_to_daily_and_opt_in_download(self):
        self.check.return_value = self.release
        p = self.open()
        p.auto.click()
        self.finish()
        self.check.assert_called_once()
        self.download.assert_not_called()
        p.auto_download.click()
        self.finish()
        self.download.assert_called_once()
        self.install.assert_not_called()
        self.assertTrue(read(self.config, {})['download'])
        p.start_auto()
        self.check.assert_called_once()
        p.options['checked'] = int(time.time()) - 86400
        self.w.nav['home'].click()
        p.start_auto()
        self.finish()
        self.assertEqual(self.check.call_count, 2)
        self.assertEqual(self.download.call_count, 2)
        self.assertTrue(p.badge.isVisible())
        self.assertEqual(self.w.current_page(), 'home')
        self.assertFalse(p.isVisible())
        self.install.assert_not_called()

    def test_saved_options_backoff_and_newer_notice(self):
        self.check.return_value = self.release
        p = self.open(dict(auto=True, checked=int(time.time()), dismissed=self.release.version))
        self.assertTrue(p.auto.isChecked())
        p.start_auto()
        self.check.assert_not_called()
        p.check_btn.click()
        self.finish()
        self.assertFalse(p.badge.isVisible())
        self.check.return_value = service.Release('4.6.99.2', 1024, 'a' * 64)
        p.check_btn.click()
        self.finish()
        self.assertTrue(p.badge.isVisible())
        p.auto.click()
        self.assertFalse(read(self.config, {})['auto'])

    def test_cache_requires_a_fresh_check_then_failed_recheck_offers_download(self):
        contents = b'not an executable'
        self.check.return_value = service.Release(self.release.version, len(contents),
                                                  hashlib.sha256(contents).hexdigest())
        self.cache.mkdir()
        self.file.write_bytes(contents)
        p = self.open(dict(auto=False, download=True))
        p.start_auto()
        self.assertFalse(p.auto_download.isChecked() or p.action_btn.isVisible())
        self.check.assert_not_called()
        self.assertIn('检查更新', p.message.text())
        p.check_btn.click()
        self.finish()
        self.assertEqual(p.path, self.file)
        self.assertEqual(p.action_btn.text(), '安装更新')
        self.download.assert_not_called()
        self.file.write_bytes(b'changed')
        self.install.side_effect = service.UpdateError('校验失败。')
        p.action_btn.click()
        self.assertIsNone(p.path)
        self.assertEqual(p.action_btn.text(), '下载更新')
        p.check_btn.click()
        self.finish()
        self.assertIsNone(p.path)
        self.download.assert_not_called()

    def test_settings_persist_only_choices_and_reject_local_release_metadata(self):
        from update_ui import load_settings, save_settings
        options = dict(auto=True, download=False, dismissed='4.6.9', checked=123)
        self.assertEqual(load_settings(self.home), {})
        save_settings(self.home, options)
        self.assertEqual(load_settings(self.home), options)
        for invalid in (dict(url='https://example.invalid/'), dict(download='yes'),
                        dict(checked=True), dict(dismissed='../../x')):
            with self.assertRaises(ValueError):
                save_settings(self.home, invalid)
        self.assertEqual(load_settings(self.home), options)

    def test_failure_to_save_opt_in_never_starts_automatic_request(self):
        p = self.open()
        with patch('update_ui.save_settings', side_effect=OSError):
            p.auto.click()
        self.assertTrue(p.warning.isVisible())
        self.assertFalse(p.auto.isChecked() or p.auto_download.isEnabled())
        self.check.assert_not_called()

    def test_late_empty_media_grid_does_not_clip_the_open_backup_section(self):
        p = self.open()
        page = self.page
        self.w.resize(1120, 670)
        page.update_btn.click()
        finish = Event()
        self.addCleanup(finish.set)
        with patch('download_audio455.collect', side_effect=lambda *a, **k: (finish.wait(5) and 0)):
            page.appearance_btn.click()
            page.downloads_btn.click()
            page.backup_btn.click()
            view = page.overview.viewport()
            def all_visible():
                last = page.backup_panel.open_btn
                return (view.rect().contains(page.backup_btn.mapTo(view, page.backup_btn.rect().topLeft()))
                        and view.rect().contains(last.mapTo(view, last.rect().bottomRight())))
            self.wait_for(all_visible)
            self.assertTrue(page.downloads.busy)
            finish.set()
            self.wait_for(lambda: not page.downloads.busy and page.downloads.list.isHidden())
            self.app.processEvents()
            self.wait_for(all_visible)
        page.update_btn.click()
        self.wait_for(lambda: view.rect().contains(p.auto.mapTo(view, p.auto.rect().bottomLeft())))
        bar = page.overview.verticalScrollBar()
        bar.setValue(0)
        p.notes.show()
        self.app.processEvents()
        self.app.processEvents()
        self.assertEqual(bar.value(), 0)

    def test_worker_cancel_after_switching_tabs_does_not_offer_install(self):
        self.check.return_value = self.release
        ui = get_ident()
        started = Event()

        def blocked(release, folder, *, progress, stop):
            if get_ident() != ui:
                progress(524288, 1048576)
                started.set()
                stop.wait(5)
            return self.file

        self.download.side_effect = blocked
        p = self.open()
        p.check_btn.click()
        self.finish()
        p.action_btn.click()
        self.wait_for(lambda: started.is_set() and p.progress.value() == 50)
        self.w.nav['home'].click()
        self.assertFalse(p.isVisible())
        self.w.nav['account'].click()
        self.page.update_btn.click()
        p.cancel_btn.click()
        self.finish()
        self.assertIn('已取消', p.message.text())
        self.assertIsNone(p.path)
        self.assertEqual(p.action_btn.text(), '下载更新')
        self.install.assert_not_called()

    def test_shutdown_cancels_background_check_and_discards_late_reply(self):
        waiting = Event()

        def wait_for_exit(current, *, stop):
            waiting.set()
            stop.wait(5)
            return self.release

        self.check.side_effect = wait_for_exit
        p = self.open()
        p.auto.click()
        self.wait_for(waiting.is_set)
        job = p.job
        self.assertTrue(self.w.close())
        self.assertTrue(job.stop.is_set())
        self.assertFalse(p.timer.isActive())
        self.wait_for(lambda: not job.is_alive())
        self.assertIsNone(p.release)
        self.download.assert_not_called()
        self.install.assert_not_called()

    def test_invalid_preferences_are_not_overwritten_and_errors_are_safe(self):
        raw = dict(auto='false', download=True)
        self.check.side_effect = [OSError('private-error'), self.release]
        self.download.side_effect = service.UpdateError('校验失败，请重试。')
        p = self.open(raw)
        p.start_auto()
        self.assertFalse(p.auto.isEnabled())
        self.check.assert_not_called()
        self.assertTrue(p.warning.isVisible())
        p.check_btn.click()
        self.finish()
        self.assertNotIn('private-error', p.message.text())
        p.check_btn.click()
        self.finish()
        self.download.assert_not_called()
        p.action_btn.click()
        self.finish()
        self.assertIn('校验失败', p.message.text())
        self.assertIsNone(p.path)
        self.install.assert_not_called()
        self.assertEqual(read(self.config, {}), raw)
