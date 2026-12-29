"""Offline tests of the final desktop handoff. No external process is started."""
import hashlib
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
import update_install as ui


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class Handoff(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory(prefix='软件 升级')))
        content = b'isolated fixture'
        self.release = ui.Release('4.6.10', len(content), hashlib.sha256(content).hexdigest())
        self.file = self.home / '.updates' / self.release.filename
        self.file.parent.mkdir()
        self.file.write_bytes(content)
        self.window = Mock()
        self.window.notes_in_flight.return_value = False
        self.window.backup_schedule._idle.return_value = True
        self.ask = self.enterContext(patch.object(ui.QMessageBox, 'question', return_value=ui.QMessageBox.Yes))
        self.launch = self.enterContext(patch.object(ui.subprocess, 'Popen'))

    def apply(self, current='4.6.6', path=None):
        return ui.install(self.window, self.home, current, self.release, path or self.file)

    def test_busy_or_cancelled_never_launches(self):
        self.window.notes_in_flight.return_value = True
        with self.assertRaises(RuntimeError):
            self.apply()
        self.ask.assert_not_called()
        self.window.notes_in_flight.return_value = False
        self.ask.return_value = ui.QMessageBox.Cancel
        self.assertFalse(self.apply())
        self.window.close.assert_not_called()
        self.launch.assert_not_called()

    def test_changed_state_while_confirming(self):
        self.window.backup_schedule._idle.side_effect = [True, False]
        with self.assertRaises(RuntimeError):
            self.apply()
        self.window.close.assert_not_called()
        self.launch.assert_not_called()

    def test_save_or_close_failure(self):
        self.window.account_page.ready.return_value = False
        with self.assertRaises(RuntimeError):
            self.apply()
        self.window.close.assert_not_called()
        self.window.account_page.ready.return_value = True
        self.window.close.return_value = False
        self.assertFalse(self.apply())
        self.launch.assert_not_called()

    def test_rollback_and_wrong_directory(self):
        for current in ('4.6.10', '4.6.10.1', '4.7.0'):
            with self.assertRaises(ui.UpdateError):
                self.apply(current)
        with self.assertRaises(ui.UpdateError):
            self.apply(path=self.home / self.file.name)
        self.ask.assert_not_called()
        self.launch.assert_not_called()

    def test_changed_after_download(self):
        self.file.write_bytes(b'x' * self.release.size)
        with self.assertRaises(ui.UpdateError):
            self.apply()
        self.file.unlink()
        with self.assertRaises(ui.UpdateError):
            self.apply()
        self.window.close.assert_not_called()
        self.launch.assert_not_called()

    def test_launch_after_close_with_locked_verified_file(self):
        def close():
            self.launch.assert_not_called()
            with self.assertRaises(PermissionError):
                self.file.write_bytes(b'replaced')
            return True

        self.window.close.side_effect = close
        self.assertTrue(self.apply())
        self.assertEqual(self.launch.call_args.args, ([str(self.file)],))
        params = self.launch.call_args.kwargs
        self.assertEqual(params['env']['HOSHIRADIO_UPDATE_FROM'], str(self.home))
        self.assertEqual(params['cwd'], self.file.parent)
        self.assertFalse(params.get('shell'))
        self.file.unlink()

    def test_launch_failure_reports_recovery(self):
        self.launch.side_effect = PermissionError()
        with patch.object(ui.QMessageBox, 'warning') as warn:
            self.assertFalse(self.apply())
            warn.assert_called_once()
        self.assertTrue(self.file.exists())


class Versions(unittest.TestCase):
    def test_windows_and_public_launcher_match(self):
        from Hasu import APP_VERSION
        scripts = ROOT / 'scripts'
        launcher = (scripts / 'Launcher.cs').read_text('utf8')
        self.assertIn(f'const string VersionName = "{APP_VERSION}";', launcher)
        padded = '.'.join(map(str, ui.version_key(APP_VERSION)))
        self.assertIn(f'AssemblyFileVersion("{padded}")', launcher)
        self.assertIn(f"Hasu.APP_VERSION != '{APP_VERSION}'", (scripts / 'start_desktop.py').read_text('utf8'))
        self.assertIn(f"filevers=({padded.replace('.', ',')})", (scripts / 'windows-version.txt').read_text('utf8'))
