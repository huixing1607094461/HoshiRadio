"""Restore and restart tests on disposable libraries."""
import os
from types import SimpleNamespace
from unittest.mock import patch
import zipfile

import test_library as library
import archive35 as a
import recovery461 as recovery


class Recovery(library.Fixtures):
    def setUp(self):
        super().setUp()
        self.word = self.home / a.VOCAB
        self.word.write_bytes(b'import')
        self.source = self.home / 'old.zip'
        a.backup(self.home, self.source)
        self.word.write_bytes(b'original')
        self.edits = self.folder / 'edits.json'
        self.edits.unlink()
        self.mark = self.home / recovery.JOURNAL

    def test_preview_is_read_only_and_confirm_rechecks_scope(self):
        plan = a.preview(self.home, self.source)
        self.assertEqual(plan.added, (self.edits.relative_to(self.home).as_posix(),))
        self.assertIn(a.VOCAB, plan.replaced)
        self.assertEqual(plan.size, sum(i.file_size for i in self.members() if i.filename != a.META))
        self.assertFalse(self.edits.exists() or (self.home / '学习备份').exists())
        self.word.write_bytes(b'modified')
        with self.assertRaises(a.ChangedError):
            a.restore(self.home, self.source, plan=plan)
        self.assertEqual(self.word.read_bytes(), b'modified')
        self.word.write_bytes(b'original')
        with zipfile.ZipFile(self.source, 'a') as z:
            z.comment = b'changed'
        with self.assertRaises(a.ChangedError):
            a.restore(self.home, self.source, plan=plan)
        self.assertFalse(self.mark.exists())

    def members(self):
        with zipfile.ZipFile(self.source) as z:
            return z.infolist()

    def test_refuse_links_low_space_busy_and_snapshot_failure(self):
        with patch.object(recovery.shutil, 'disk_usage', return_value=SimpleNamespace(free=0)):
            with self.assertRaises(a.SpaceError):
                a.preview(self.home, self.source)
        journal = self.home / (a.ACTIVITY + '-wal')
        journal.touch()
        with self.assertRaises(a.BusyError):
            a.restore(self.home, self.source)
        journal.unlink()
        with patch.object(a, 'backup', side_effect=OSError):
            with self.assertRaises(OSError):
                a.restore(self.home, self.source)
        os.link(self.word, self.home / 'hardlink')
        with self.assertRaises(ValueError):
            a.preview(self.home, self.source)
        self.assertEqual(self.word.read_bytes(), b'original')
        self.assertFalse(self.mark.exists() or self.edits.exists())

    def interrupt(self, error, *, before=False):
        publish = recovery._publish

        def inject(source, dest):
            if before and dest == self.word:
                raise error
            publish(source, dest)
            if not before and dest == self.edits:
                raise error

        with patch.object(recovery, '_publish', side_effect=inject):
            with self.assertRaises(error):
                a.restore(self.home, self.source)

    def test_write_failure_rolls_back_existing_and_added_files(self):
        self.interrupt(OSError)
        self.assertFalse(self.mark.exists() or self.edits.exists())
        self.assertEqual(self.word.read_bytes(), b'original')
        safety, = (self.home / '学习备份').glob('恢复前-*.zip')
        with zipfile.ZipFile(safety) as z:
            self.assertEqual(z.read(a.VOCAB), b'original')

    def test_process_interrupted_between_moves(self):
        self.interrupt(SystemExit, before=True)
        self.assertTrue(self.mark.exists())
        self.assertFalse(self.word.exists())
        self.assertTrue(a.recover(self.home))
        self.assertFalse(a.recover(self.home))
        self.assertEqual(self.word.read_bytes(), b'original')

    def test_pending_recovery_blocks_conflict_before_any_rollback(self):
        self.interrupt(SystemExit)
        self.assertTrue(self.edits.exists())
        self.word.write_bytes(b'unexpected')
        with self.assertRaises(a.PendingError):
            a.recover(self.home)
        with self.assertRaises(a.PendingError):
            a.preview(self.home, self.source)
        self.assertEqual(self.word.read_bytes(), b'unexpected')
        self.assertTrue(self.edits.exists() and self.mark.exists())
        self.word.write_bytes(b'import')
        self.assertTrue(a.recover(self.home))
        self.assertEqual(self.word.read_bytes(), b'original')
        self.assertFalse(self.edits.exists() or self.mark.exists())

    def test_unknown_progress_marker_stops_changes(self):
        self.mark.write_bytes(b'{}')
        with self.assertRaises(a.PendingError):
            a.recover(self.home)
        self.assertEqual(self.mark.read_bytes(), b'{}')
        self.assertEqual(self.word.read_bytes(), b'original')
