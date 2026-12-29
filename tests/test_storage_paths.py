"""Use only synthetic installation records and private temporary directories."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'scripts')]
from PySide6.QtWidgets import QApplication, QMessageBox
import portable_ui as ui
import storage_paths as paths


class StoragePaths(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.program = self.desktop('程序', '4.6.7')
        self.parent = self.base / '听力 资料'
        self.parent.mkdir()
        self.data = self.parent / 'HoshiRadio-学习资料-4.6.7'

    def desktop(self, folder, version):
        root = self.base / folder / version
        root.mkdir(parents=True)
        (root / 'HoshiRadio.exe').write_bytes(b'fixture')
        (root / '.desktop-ready').write_text(version, 'ascii')
        return root

    def welcome(self):
        dialog = ui.Welcome(self.program, self.program.name)
        self.addCleanup(dialog.close)
        return dialog

    def test_preview_cancel_reset_and_recheck_on_confirm(self):
        with patch.object(ui.QFileDialog, 'getExistingDirectory', return_value=str(self.parent)):
            d = self.welcome()
            d.browse.click()
            self.assertEqual(d.location.text(), str(self.data))
            d.reset_path.click()
            self.assertEqual(d.destination, self.program)
            d.browse.click()
            d.quit.click()
            self.assertFalse(self.data.exists())
            self.assertEqual(paths.study_root(self.program), self.program)
            d = self.welcome()
            d.browse.click()
            self.data.mkdir()
            existing = self.data / 'note'
            existing.write_bytes(b'preserve')
            d.next.click()
            self.assertFalse(d.result())
            self.assertIn('已有内容', d.message.text())
            self.assertEqual(existing.read_bytes(), b'preserve')
            self.assertEqual(paths.study_root(self.program), self.program)

    def test_reject_nested_paths_and_unwritable_destinations(self):
        for parent in (self.program, self.desktop('旧版', '4.6.5'), self.base / 'profiles365'):
            parent.mkdir(exist_ok=True)
            with self.assertRaises(paths.StudyLocationError):
                paths.bind_study_root(self.program, parent / 'study')
        with patch.object(paths.tempfile, 'TemporaryFile', side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                paths.bind_study_root(self.program, self.data)
        self.assertEqual(paths.study_root(self.program), self.program)
        self.assertFalse((self.data / paths.OWNER).exists())

    def test_missing_disk_or_wrong_identity_never_opens_an_empty_guest(self):
        paths.bind_study_root(self.program, self.data)
        (self.data / 'lessons').mkdir()
        self.assertFalse(ui.fresh_install(self.program))
        for item in (self.data, self.program / paths.CONFIG, self.program / paths.EXTERNAL,
                     self.data / paths.OWNER):
            moved = item.with_name(item.name + '.moved')
            item.rename(moved)
            with patch.object(QMessageBox, 'warning') as warning, patch.object(ui.Welcome, 'exec') as welcome:
                self.assertFalse(ui.first_run(self.program, '4.6.7'))
                warning.assert_called_once()
                welcome.assert_not_called()
            self.assertFalse(item.exists())
            moved.rename(item)
        self.assertTrue(ui.first_run(self.program, '4.6.7'))
        (self.data / paths.OWNER).write_text('0' * 32, 'ascii')
        with self.assertRaises(paths.StudyLocationError):
            paths.study_root(self.program)

    def test_update_across_parents_and_cancel_before_copy(self):
        old = self.desktop('原安装盘', '4.6.6')
        source = paths.bind_study_root(old, self.parent / 'old')
        (source / 'lessons').mkdir()
        with patch.dict(os.environ, HOSHIRADIO_UPDATE_FROM=str(old)):
            dialog = self.welcome()
        self.assertEqual(dialog.previous, old)
        self.assertEqual(dialog.destination, self.data)
        with patch.object(ui.QFileDialog, 'getExistingDirectory', return_value=str(self.base)), \
                patch.object(QMessageBox, 'exec', return_value=QMessageBox.Cancel):
            dialog.upgrade.click()
        self.assertFalse(self.data.exists())
        self.assertEqual(paths.study_root(self.program), self.program)

    def test_failed_migration_allows_another_disk_and_keeps_old_library(self):
        old = self.desktop('程序', '4.6.6')
        (old / 'lessons').mkdir()
        d = self.welcome()
        with patch.object(ui.QFileDialog, 'getExistingDirectory', side_effect=[str(self.parent), str(self.base)]), \
                patch.object(QMessageBox, 'exec', return_value=QMessageBox.Ok), \
                patch.object(ui, 'transfer'):
            d.browse.click()
            d.upgrade.click()
            self.assertEqual(paths.study_root(self.program), self.data)
            self.assertFalse(d.browse.isEnabled())
            d.results.put('测试失败')
            d.poll()
            self.assertTrue(d.browse.isEnabled())
            self.assertEqual(paths.study_root(self.program), self.program)
            self.assertTrue((old / 'lessons').exists())
            self.assertFalse(any(self.data.iterdir()))
            d.reset_path.click()
            self.assertEqual(d.destination, self.program)
