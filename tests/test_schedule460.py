"""Per-library scheduling and job barriers. Synthetic Windows study directories."""
import sys
import unittest
from unittest.mock import patch
from types import SimpleNamespace
from threading import Event

import test_library as library
import rolling460


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class Schedule(library.Fixtures):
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
        self.schedule = self.w.backup_schedule
        self.wait_for(self.schedule._idle)

    def test_due_only_when_safe_and_no_second_job_inside_interval(self):
        w = self.w
        self.schedule.timer.timeout.emit()
        self.assertFalse(rolling460.directory(self.home).exists())
        rolling460.save(self.home, 1, 2)
        with patch.object(w.account_page, 'storage_panel', SimpleNamespace(job=Event())):
            self.schedule.check()
            self.assertFalse(w.archiving)
        for flag in ('processing', 'checking_account', 'downloading', 'analyzing', 'archiving', 'retired'):
            with patch.object(w, flag, True):
                self.schedule.check()
                self.assertFalse(rolling460.directory(self.home).exists())
        with patch.object(w.today, 'players', [SimpleNamespace(isPlaying=lambda: True)]):
            self.schedule.check()
            self.assertFalse(w.archiving)
        with patch.object(w, 'playlist_dialog', SimpleNamespace(isVisible=lambda: False, background=True)):
            self.schedule.check()
            self.assertFalse(w.archiving)
        self.schedule.timer.timeout.emit()
        self.assertTrue(w.archiving)
        self.wait_for(lambda: not w.archiving)
        self.assertTrue(self.schedule.timer.isActive() and w.isEnabled())
        self.assertGreater(rolling460.load(self.home).last, 0)
        self.schedule.check()
        self.assertFalse(w.archiving)
        self.assertEqual(len(list(rolling460.directory(self.home).glob('*.zip'))), 1)

    def test_write_failure_unlocks_window_defers_retry_and_keeps_manual_option(self):
        w = self.w
        rolling460.save(self.home, 7, 3)
        w.switch('account')
        w.account_page.backup_btn.click()
        started, release = Event(), Event()

        def interrupted(home):
            started.set()
            release.wait(5)
            raise OSError('test write failure')

        with patch('rolling460.run', side_effect=interrupted) as run:
            self.schedule.check()
            try:
                self.wait_for(started.is_set)
                self.assertFalse(w.close())
                self.assertFalse(w.isEnabled())
                w.run_rolling_backup(manual=True)
                self.assertEqual(run.call_count, 1)
            finally:
                release.set()
                self.wait_for(lambda: not w.archiving)
            self.assertTrue(w.isEnabled())
            self.schedule.check()
            self.assertFalse(w.archiving)
            self.assertEqual(run.call_count, 1)
        self.assertEqual(rolling460.load(self.home).last, 0)
        w.run_rolling_backup(manual=True)
        self.wait_for(lambda: not w.archiving)
        self.assertGreater(rolling460.load(self.home).last, 0)
        self.assertTrue(w.close())
        self.assertFalse(self.schedule.timer.isActive())
