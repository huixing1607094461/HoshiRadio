"""Do not open study databases on top of an interrupted restore."""
import sys
import unittest
from unittest.mock import patch

import test_library as library


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class RecoveryGate(library.Fixtures):
    launch = library.Interface.launch
    wait_for = library.Interface.wait_for

    def setUp(self):
        super().setUp()
        from Hasu import QApplication
        self.app = QApplication.instance() or QApplication([])
        self.enterContext(patch('workspace35.HOME', self.home))
        self.enterContext(patch('Hasu.HOME', self.home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.home / 'fake.dpapi'))

    def test_unknown_journal_prevents_opening_the_guest_or_account_database(self):
        from archive35 import PendingError
        from Hasu import Window
        for arg in (None, self.home / 'other'):
            target = arg or self.home
            target.mkdir(exist_ok=True)
            bad = target / '.recover461.json'
            bad.write_bytes(b'broken')
            before = set(target.iterdir())
            with self.assertRaises(PendingError):
                Window(arg, startup=False)
            self.assertEqual(set(target.iterdir()), before)
            self.assertEqual(bad.read_bytes(), b'broken')

    def test_recovery_precedes_startup_and_outgoing_window_does_not_overwrite_restored_files(self):
        with patch('archive35.recover', return_value=True) as recover:
            w = self.launch()
            recover.assert_called_once_with(self.home)
            self.assertTrue(w.reverted_restore)
        w.today.restored = True
        with patch.object(w, 'checkpoint') as save, patch.object(w.today, 'save') as activity:
            self.assertTrue(w.close())
            save.assert_not_called()
            activity.assert_not_called()
