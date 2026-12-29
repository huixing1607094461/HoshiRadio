"""No network, production accounts or personal media."""
import sys
import unittest
from unittest.mock import patch

import test_library as library
import taskstore465 as store
import resume_download465 as recovery
from download import staging_id
from tasks353 import Transfer
from downloads455 import DOWNLOADS


class Records(library.Fixtures):
    def test_invalid_or_replaced_records_do_not_authorize_writes(self):
        key = 'download-' + 'a' * 24
        self.assertTrue(store.put(self.home, key, {'a': 1}))
        actual = self.home / store.FILE
        before = actual.read_bytes()
        self.assertFalse(store.drop(self.home, key, expected={'a': 2}))
        self.assertFalse(store.put(self.home, '../unsafe', {}))
        self.assertFalse(store.put(self.home, key, {'a': 'x' * 17000}))
        self.assertEqual(before, actual.read_bytes())
        with patch.object(store.QSaveFile, 'commit', return_value=False):
            self.assertFalse(store.put(self.home, key, {'changed': 1}))
        self.assertEqual(before, actual.read_bytes())
        actual.write_bytes(b'broken')
        self.assertEqual(store.records(self.home), {})
        self.assertFalse(store.put(self.home, key, {}))
        self.assertEqual(actual.read_bytes(), b'broken')


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class Downloads(library.Fixtures):
    wait_for = library.Interface.wait_for
    launch = library.Interface.launch

    def setUp(self):
        super().setUp()
        from Hasu import QApplication
        self.app = QApplication.instance() or QApplication([])
        self.enterContext(patch('workspace35.HOME', self.home))
        self.enterContext(patch('Hasu.HOME', self.home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.home/'fake.dpapi'))
        self.enterContext(patch('socket.socket.connect', side_effect=AssertionError('offline')))
        self.root = self.home / DOWNLOADS
        self.root.mkdir()
        self.w = self.launch()
        self.wait_for(self.w.account_page.idle)

    def reopen(self):
        self.assertTrue(self.w.close())
        self.w = w = self.launch()
        self.wait_for(w.account_page.idle)
        self.assertIn('待核对', w.task_button.text())
        self.assertFalse(w.transfers or w.queue_timer.isActive())
        w.task_button.click()
        return w

    def test_direct_url_requires_same_input_and_rechecks_destination(self):
        url = 'https://example.org/movie.mp4?signature=private-marker'
        job = Transfer(url, self.root / 'movie.mp4', 0)
        recovery.remember(self.w, job)
        raw = (self.home / store.FILE).read_text('utf8')
        self.assertNotIn('private-marker', raw)
        self.assertNotIn('example.org', raw)
        key, data = next(iter(store.records(self.home).items()))
        w = self.reopen()
        w.task_dialog.links.setPlainText('https://example.org/changed.mp4')
        self.assertIn('movie.mp4', store.describe(w, key, data)[0])
        self.assertEqual(store.describe(w, key, data)[2:], (False, False))
        w.task_dialog.links.setPlainText(url)
        self.assertEqual(store.describe(w, key, data)[2:], (False, True))
        job.dest.write_bytes(b'original')
        self.assertFalse(store.resume(w, key, data, True))
        self.assertEqual(job.dest.read_bytes(), b'original')
        self.assertFalse(store.resume(w, key, dict(data, target='../file.mp4'), True))
        self.assertFalse(w.transfers)

    def test_real_dialog_reject_and_resume_only_selected_paused_download(self):
        from Hasu import QMessageBox
        url = 'https://www.bilibili.com/video/BV1234567890/'
        self.w.show_tasks()
        original = self.w.task_dialog
        original.links.setPlainText(url+'?ignore=private-marker\nhttps://example.org/video.mp4')
        original.enqueue()
        self.w.queue_timer.stop()
        original.hide()
        self.assertNotIn('private-marker', (self.home / store.FILE).read_text('utf8'))
        first = self.w.transfers[0]
        key = recovery.marker(first)
        partial = self.root / ('.hoshi-part-' + staging_id(first.url, first.quality))
        partial.mkdir()
        (partial / 'video.m4s').write_bytes(b'1234')
        (partial / 'video.resume').write_text('0'*64, 'ascii')
        saved = store.records(self.home)
        self.assertEqual(len(saved), 2)
        calls = []

        def transfer(link, dest, stop, emit, quality, *unused):
            calls.append((link, quality, stop.transfer_stage))
            emit('saved', dest)

        with patch('tasks353.worker', side_effect=transfer), patch.object(
                QMessageBox, 'question', return_value=QMessageBox.No) as confirm:
            w = self.reopen()
            w.task_dialog.recovery_btn.click()
            d = w.recovery_dialog
            self.wait_for(lambda: d.items.count() == 2)
            from Hasu import Qt
            index = next(i for i in range(2) if d.items.item(i).data(Qt.UserRole) == key)
            d.items.setCurrentRow(index)
            self.wait_for(d.resume_btn.isEnabled)
            d.resume_btn.click()
            self.assertEqual(calls, [])
            self.assertEqual(store.records(self.home), saved)
            confirm.return_value = QMessageBox.Yes
            d.resume_btn.click()
            self.wait_for(lambda: w.transfer is None and len(calls) == 1)
        self.assertEqual(calls, [(url, first.quality, '')])
        self.assertEqual(store.records(self.home), {k: d for k, d in saved.items() if k != key})
        self.assertIsNone(w.recovery_dialog)

    def test_fresh_run_uses_a_different_stage_and_preserves_old_partial(self):
        url = 'https://example.org/restart.mp4'
        job = Transfer(url, self.root / 'restart.mp4', 0)
        recovery.remember(self.w, job)
        key, data = next(iter(store.records(self.home).items()))
        old = self.root / ('.hoshi-part-' + staging_id(url, 0))
        old.mkdir()
        sample = old / 'ready.mp4'
        sample.write_bytes(b'keep')
        w = self.reopen()
        w.task_dialog.links.setPlainText(url)
        w.task_dialog.hide()
        with patch('tasks353.worker', side_effect=lambda u, d, s, emit, *a: emit('download_error', 'offline')):
            self.assertTrue(store.resume(w, key, data, True))
            self.wait_for(lambda: w.transfer is None)
        current = store.records(self.home)[key]
        self.assertNotEqual(staging_id(url, 0, current['stage']), staging_id(url, 0))
        self.assertEqual(sample.read_bytes(), b'keep')
