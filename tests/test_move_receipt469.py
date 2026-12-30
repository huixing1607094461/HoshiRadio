"""Verified copies only. All libraries and data here are synthetic."""
import hashlib
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from test_migrate_install import ACCOUNT, COURSE, DOWNLOAD, migration, put
from test_migrate_paths import seed
from release_old469 import stamp
from storage_paths import study_root


class MoveReceipt(unittest.TestCase):
    def setUp(self):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.program, self.new = tmp / '程序', tmp / '学习库'
        put(self.program / 'HoshiRadio.exe')
        self.receipt = {}

    def relocate(self):
        return migration.relocate_study(self.program, self.program, self.new, receipt=self.receipt)

    def test_both_profiles_include_rewritten_paths_and_exclude_all_backups(self):
        expected = set()
        for library in (Path(), ACCOUNT):
            folder = self.program / library
            seed(folder, b'video')
            put(folder / '学习备份' / 'auto.zip')
            for archive in ('export.zip', '学习备份/auto.zip'):
                with zipfile.ZipFile(folder / archive, 'w') as f:
                    f.writestr('HoshiRadio.txt', b'HoshiRadio-learning-3.5')
            put(folder / '中断任务备份' / ('asr353-' + 'a' * 64 + '.json'))
            expected.update(library / p for p in (DOWNLOAD, COURSE / 'course35.json',
                                                   'preferences353.json', migration.CARDS))
        put(self.program / 'profiles365/account365.dpapi')
        put(self.program / 'private.txt')
        self.relocate()
        self.assertEqual(set(self.receipt), expected)
        for p, (old, new) in self.receipt.items():
            self.assertEqual(stamp(self.program / p), old)
            self.assertEqual(stamp(self.new / p), new)
            self.assertEqual(old[-1] == new[-1], p.name == DOWNLOAD.name)
        for folder in (self.program, self.new):
            for key in (Path(), ACCOUNT):
                for p in ('export.zip', '学习备份/auto.zip', '中断任务备份/asr353-' + 'a' * 64 + '.json'):
                    self.assertTrue((folder / key / p).is_file())

    def test_legacy_metadata_is_verified_but_has_no_source_to_delete(self):
        media = self.program / DOWNLOAD
        put(media)
        info = media.stat()
        name = hashlib.sha256(f'{media}{info.st_mtime_ns}{info.st_size}0v2'.encode()).hexdigest()[:20]
        lesson = Path('lessons') / name
        put(self.program / lesson / 'turbo10.json', b'[]')
        self.relocate()
        record = lesson / 'course35.json'
        self.assertEqual(self.receipt[record], (None, stamp(self.new / record)))
        self.assertFalse((self.program / record).exists())

    def test_failure_publishes_no_receipt_and_previous_receipts_cannot_be_reused(self):
        seed(self.program, b'video')
        with patch.object(migration, 'switch_study_root', side_effect=OSError), self.assertRaises(OSError):
            self.relocate()
        self.assertEqual(self.receipt, {})
        self.assertEqual(study_root(self.program), self.program)
        self.relocate()
        with self.assertRaisesRegex(migration.Unsafe, '空白清单'):
            migration.relocate_study(self.program, self.new, self.new.parent / '第三处', receipt=self.receipt)
        self.assertEqual(study_root(self.program), self.new)

    def test_digest_describes_copied_data_even_if_original_is_changed_with_same_timestamp(self):
        media = self.program / DOWNLOAD
        put(media, b'original')
        before = stamp(media)
        original = migration.copy_checked

        def change(source, destination, **options):
            digest = original(source, destination, **options)
            source.write_bytes(b'modified')
            os.utime(source, ns=(before[3], before[3]))
            return digest

        with patch.object(migration, 'copy_checked', change):
            self.relocate()
        self.assertEqual(self.receipt[DOWNLOAD][0], before)
        self.assertNotEqual(stamp(media), before)
        self.assertEqual(self.receipt[DOWNLOAD][1], stamp(self.new / DOWNLOAD))
