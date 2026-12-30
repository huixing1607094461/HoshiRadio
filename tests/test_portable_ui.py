import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'scripts')]

from PySide6.QtWidgets import QApplication, QDialog, QMessageBox
from PySide6.QtCore import Qt
import portable_ui as ui


class FirstRun(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = self.tmp / 'new'
        self.old = self.tmp / 'old'
        for folder in (self.root, self.old):
            folder.mkdir()
            (folder / 'HoshiRadio.exe').write_bytes(b'fixture')
        (self.old / 'lessons').mkdir()

    def test_startup_only_when_empty_and_writable(self):
        with patch.object(ui.Welcome, 'exec', return_value=0) as prompt:
            self.assertFalse(ui.first_run(self.root, '4.0.2'))
            self.assertTrue(ui.fresh_install(self.root))
            for key in ('lessons', 'profiles365', '自定义词库.tsv', '收藏.sqlite3'):
                (self.root / key).touch()
                self.assertTrue(ui.first_run(self.root, '4.0.2'))
                (self.root / key).unlink()
            prompt.assert_called_once()
        with patch.object(ui.tempfile, 'TemporaryFile', side_effect=PermissionError), \
                patch.object(QMessageBox, 'warning') as warning:
            self.assertFalse(ui.first_run(self.root, '4.0.2'))
            warning.assert_called_once()

    def test_guest_reopens_without_welcome_even_before_importing_anything(self):
        with patch.object(ui.Welcome, 'exec', side_effect=[0, 1]) as prompt:
            self.assertFalse(ui.first_run(self.root, '4.0.2'))
            self.assertFalse((self.root / ui.WELCOME_DONE).exists())
            self.assertTrue(ui.first_run(self.root, '4.0.2'))
            self.assertTrue((self.root / ui.WELCOME_DONE).is_file())
            self.assertTrue(ui.first_run(self.root, '4.0.2'))
            self.assertEqual(prompt.call_count, 2)
        self.assertTrue(ui.fresh_install(self.root))

    def test_program_path_is_selectable_and_desktop_shortcut_requires_opt_in(self):
        for opt_in in (False, True):
            with self.subTest(opt_in=opt_in):
                root = self.desktop('4.6.9' if opt_in else '4.6.8')
                welcome = ui.Welcome(root, root.name)
                self.addCleanup(welcome.close)
                self.assertEqual(welcome.entry.text(), str(root / 'HoshiRadio.exe'))
                for field in (welcome.entry, welcome.location):
                    self.assertTrue(field.isReadOnly())
                    self.assertFalse(field.focusPolicy() & Qt.TabFocus)
                    field.selectAll()
                    self.assertEqual(field.selectedText(), field.text())
                self.assertFalse(welcome.link.isChecked())
                if opt_in:
                    welcome.link.click()
                with patch.object(ui, 'Welcome', return_value=welcome), \
                        patch.object(welcome, 'exec', return_value=QDialog.Accepted), \
                        patch.object(ui, 'QStandardPaths') as locations, patch.object(ui, 'shortcut') as create:
                    locations.writableLocation.return_value = str(self.tmp)
                    self.assertTrue(ui.first_run(root, root.name))
                    self.assertTrue(ui.first_run(root, root.name))
                    if opt_in:
                        create.assert_called_once_with(root, self.tmp, root.name)
                    else:
                        locations.writableLocation.assert_not_called()
                        create.assert_not_called()

    def test_long_path_keeps_welcome_compact(self):
        root = self.tmp / ('LongName' * 10)
        root.mkdir()
        welcome = ui.Welcome(root, '4.6.9')
        self.addCleanup(welcome.close)
        welcome.setAttribute(Qt.WA_DontShowOnScreen)
        welcome.show()
        self.app.processEvents()
        self.assertLessEqual(welcome.width(), 700)
        for field in (welcome.entry, welcome.location):
            self.assertEqual(field.toolTip(), field.text())
            self.assertEqual(field.cursorPosition(), 0)

    def desktop(self, version, library=False):
        path = self.tmp / version
        path.mkdir()
        (path / 'HoshiRadio.exe').write_bytes(b'fixture')
        (path / '.desktop-ready').write_text(version, encoding='ascii')
        if library:
            (path / 'lessons').mkdir()
        return path

    def test_only_recommend_a_unique_older_sibling_or_explicit_handoff(self):
        root = self.desktop('4.6.10')
        a = self.desktop('4.6.9.1', True)
        self.desktop('4.6.10.0', True)
        self.desktop('4.6.10.1', True)
        self.desktop('4.6.8')
        self.assertEqual(ui.previous_install(root, root.name), a)
        for hint in ('', a.name, self.tmp.parent / a.name, root, self.tmp / '4.6.10.1'):
            with self.subTest(hint=hint):
                self.assertIsNone(ui.previous_install(root, root.name, hint))
        b = self.desktop('4.6.5', True)
        self.assertIsNone(ui.previous_install(root, root.name))
        with patch.dict(ui.os.environ, HOSHIRADIO_UPDATE_FROM=str(b)):
            d = ui.Welcome(root, root.name)
            self.addCleanup(d.close)
            self.assertEqual(d.previous, b)
        (root / 'lessons').mkdir()
        self.assertIsNone(ui.previous_install(root, root.name, b))

    def test_reject_unmarked_incomplete_or_aliased_desktops(self):
        root = self.desktop('4.6.6')
        old = self.desktop('4.6.5', True)
        for marker in (root / '.desktop-ready', old / '.desktop-ready'):
            marker.write_bytes(b'4.6.0')
            self.assertIsNone(ui.previous_install(root, root.name, old))
            marker.write_text(marker.parent.name, encoding='ascii')
        for marker in (old / ui.migration.MIGRATING, old / '.recover461.json'):
            marker.touch()
            self.assertIsNone(ui.previous_install(root, root.name))
            marker.unlink()
        regular = ui.migration.ordinary
        for blocked in (old, old / 'lessons', old / 'HoshiRadio.exe', old / '.desktop-ready', root.parent):
            def reject_link(path):
                if path == blocked:
                    raise ui.migration.Unsafe('fixture link')
                return regular(path)
            with self.subTest(blocked=blocked), patch.object(ui.migration, 'ordinary', side_effect=reject_link):
                self.assertIsNone(ui.previous_install(root, root.name, old))
        (root / '.desktop-ready').unlink()
        with patch.object(Path, 'iterdir', side_effect=AssertionError('portable scan')):
            self.assertIsNone(ui.previous_install(root, root.name))

    def test_handoff_requires_backup_selection_confirmation_and_a_live_source(self):
        root = self.desktop('4.6.6')
        old = self.desktop('4.6.5', True)
        with patch.dict(ui.os.environ, HOSHIRADIO_UPDATE_FROM=str(old)), \
                patch.object(ui, 'transfer') as work, \
                patch.object(ui.QFileDialog, 'getExistingDirectory', side_effect=['', str(self.tmp)]) as pick, \
                patch.object(QMessageBox, 'exec', return_value=QMessageBox.Cancel) as confirm:
            d = ui.Welcome(root, root.name)
            self.addCleanup(d.close)
            self.assertTrue(d.upgrade.isDefault())
            self.assertEqual(d.previous, old)
            pick.assert_not_called()
            d.upgrade.click()
            confirm.assert_not_called()
            d.upgrade.click()
            confirm.assert_called_once()
            self.assertIn('独立备份', pick.call_args.args[1])
            (old / '.desktop-ready').unlink()
            d.upgrade.click()
            self.assertIn('无法核实', d.message.text())
            work.assert_not_called()
            self.assertTrue(ui.fresh_install(root))
            with patch.object(QMessageBox, 'question', return_value=QMessageBox.Cancel):
                d.next.click()
            self.assertNotEqual(d.result(), QDialog.Accepted)

    def test_handoff_success_uses_the_existing_migration_and_preserves_desktop_choice(self):
        from update_ui import load_settings, save_settings
        root = self.desktop('4.6.6')
        old = self.desktop('4.6.5', True)
        save_settings(old, {'auto': True, 'download': True, 'checked': 123, 'dismissed': '4.6.6'})
        with patch.dict(ui.os.environ, HOSHIRADIO_UPDATE_FROM=str(old)), \
                patch.object(ui.QFileDialog, 'getExistingDirectory', return_value=str(self.tmp)), \
                patch.object(QMessageBox, 'exec', return_value=QMessageBox.Ok), \
                patch.object(ui.migration, 'create_backup') as backup, patch.object(ui.migration, 'migrate') as migrate:
            d = ui.Welcome(root, root.name)
            self.addCleanup(d.close)
            d.link.setChecked(True)
            d.upgrade.click()
            self.assertTrue(d.busy)
            self.assertTrue(all(not c.isEnabled() for c in d.choices))
            deadline = time.monotonic() + 5
            while d.busy and time.monotonic() < deadline:
                self.app.processEvents()
                time.sleep(.01)
            self.assertFalse(d.busy)
            source, snapshot, target = backup.call_args.args
            self.assertEqual((source, target, snapshot.parent), (old, root, self.tmp))
            migrate.assert_called_once_with(snapshot, source, target, apply=True)
            self.assertEqual(load_settings(root), {'auto': True, 'download': True})
            self.assertTrue(d.link.isChecked())
            with patch.object(QMessageBox, 'question') as start_over:
                d.next.click()
                start_over.assert_not_called()
            self.assertEqual(d.result(), QDialog.Accepted)

    def test_migration_must_finish_before_continue(self):
        d = ui.Welcome(self.root, '4.0.2')
        d.setAttribute(Qt.WA_DontShowOnScreen)
        d.show()
        self.addCleanup(d.close)
        locations = [str(self.old), str(self.tmp)]
        with patch.object(ui.QFileDialog, 'getExistingDirectory', side_effect=locations * 2), \
                patch.object(QMessageBox, 'exec', side_effect=[QMessageBox.Cancel, QMessageBox.Ok]), \
                patch.object(ui, 'transfer') as work:
            d.upgrade.click()
            work.assert_not_called()
            d.upgrade.click()
            self.assertTrue(d.busy)
            d.reject()
            d.accept()
            self.assertTrue(d.isVisible())
            d.results.put('资料未完成校验')
            d.poll()
            self.assertIn('旧库保留', d.message.text())
            self.assertFalse(d.next.isEnabled())
            self.assertTrue(d.upgrade.isEnabled())
            d.results.put(None)
            d.poll()
            d.next.click()
            self.assertEqual(d.result(), QDialog.Accepted)

    def test_account_warning_requires_same_service_and_detects_partial_transfer(self):
        from types import SimpleNamespace
        self.assertFalse(ui.account_warning(self.old, self.root))
        (self.old / 'profiles365' / ('b' * 32)).mkdir(parents=True)
        self.assertIn('离线副本', ui.account_warning(self.old, self.root))
        host = SimpleNamespace(host='fixture.invalid')
        other = SimpleNamespace(host='other.invalid')
        with patch.object(ui.AuthService, 'load', side_effect=[host, host, host, other]):
            self.assertFalse(ui.account_warning(self.old, self.root))
            self.assertIn('不一致', ui.account_warning(self.old, self.root))
        (self.root / ui.migration.MIGRATING).touch()
        with patch.object(QMessageBox, 'warning') as warning:
            self.assertFalse(ui.first_run(self.root, '4.0.2'))
            warning.assert_called_once()

    def test_failure_after_snapshot_says_where_the_backup_was_kept(self):
        result = ui.queue.SimpleQueue()
        snapshot = self.tmp / 'saved'
        with patch.object(ui.migration, 'create_backup'), \
                patch.object(ui.migration, 'migrate', side_effect=ui.migration.Unsafe('缺少原片')):
            ui.transfer(self.old, snapshot, self.root, result)
        self.assertIn(str(snapshot), result.get_nowait())

    def test_transfer_creates_distinct_copy_before_creating_library(self):
        d = ui.Welcome(self.root, '4.0.2')
        self.addCleanup(d.close)
        with patch.object(ui.QFileDialog, 'getExistingDirectory',
                          side_effect=[str(self.old), str(self.tmp)]), \
                patch.object(QMessageBox, 'exec', return_value=QMessageBox.Ok), \
                patch.object(ui.migration, 'create_backup', create=True) as backup, \
                patch.object(ui.migration, 'migrate') as migrate:
            d.upgrade.click()
            deadline = time.monotonic() + 5
            while d.busy and time.monotonic() < deadline:
                self.app.processEvents()
                time.sleep(.01)
            self.assertFalse(d.busy)
            source, snapshot, target = backup.call_args.args
            self.assertEqual((source, target, snapshot.parent), (self.old, self.root, self.tmp))
            migrate.assert_called_once_with(snapshot, source, target, apply=True)
            self.assertTrue(d.next.isEnabled())

    @unittest.skipUnless(sys.platform == 'win32', 'Windows shell links')
    def test_shortcut_uses_versioned_name_and_never_replaces_another_target(self):
        desktop = self.tmp / 'desk'
        desktop.mkdir()
        self.assertTrue(ui.shortcut(self.root, desktop, '4.0.2'))
        path, = list(desktop.iterdir())
        before = path.read_bytes()
        self.assertTrue(ui.shortcut(self.root, desktop, '4.0.2'))
        self.assertFalse(ui.shortcut(self.old, desktop, '4.0.2'))
        self.assertEqual(path.read_bytes(), before)
