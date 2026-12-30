"""End-to-end deletion tests are limited to synthetic, disposable Windows libraries."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from test_migrate_install import ACCOUNT, COURSE, DOWNLOAD, put
from test_migrate_paths import seed

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import migrate_install as migration
import release_old469 as release
import storage_paths as paths


@unittest.skipUnless(os.name == 'nt', 'Windows file handles')
class ReleaseOldStudy(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.program = self.root / '程序'
        put(self.program / 'HoshiRadio.exe')
        self.old = self.program
        self.new = self.root / '新库'
        self.files = {}

    def move(self):
        migration.relocate_study(self.program, self.old, self.new, receipt=self.files)
        self.assertEqual(paths.study_root(self.program), self.new)
        self.assertTrue(self.files)

    def clean(self):
        return release.release_files(self.program, self.old, self.new, self.files)

    def unchanged(self):
        self.assertEqual(self.clean(), (0, 0))
        for path, (before, _) in self.files.items():
            if before is not None:
                self.assertTrue((self.old / path).exists())

    def test_guests_accounts_and_backups_in_program(self):
        for profile, value in [(Path(), b'guest'), (ACCOUNT, b'account')]:
            home = self.old / profile
            seed(home, value)
            put(home / COURSE / 'audio.wav', value)
            put(home / '中断任务备份' / ('ocr353-' + 'b' * 64 + '.json'))
            for where in (home, home / '学习备份'):
                where.mkdir(exist_ok=True)
                with zipfile.ZipFile(where / '备份.zip', 'w') as archive:
                    archive.writestr('HoshiRadio.txt', b'HoshiRadio-learning-3.5')
        for name in ('profiles365/account365.dpapi', 'profiles365/login-method365.txt',
                     'account-service.json', 'model/model.bin', 'my-file.txt', 'recording.mp4'):
            put(self.program / name)
        self.move()
        original = {p.relative_to(self.old): p.read_bytes() for p in self.old.rglob('*') if p.is_file()}
        removed = sum(len(original[p]) for p in self.files)
        self.assertEqual(self.clean(), (10, removed))
        for path, old in original.items():
            if path in self.files:
                self.assertFalse((self.old / path).exists())
                self.assertEqual(release.stamp(self.new / path), self.files[path][1])
            else:
                self.assertEqual((self.old / path).read_bytes(), old)
        self.assertEqual(paths.study_root(self.program), self.new)
        self.assertEqual(self.clean(), (0, 0))

    def test_move_from_external_location_does_not_sweep_historical_copy(self):
        self.old = paths.bind_study_root(self.program, self.root / '首库')
        seed(self.old, b'original')
        self.move()
        path = self.old / DOWNLOAD
        self.old = self.new
        self.new = self.root / '第三处'
        self.files = {}
        self.move()
        self.assertEqual(self.clean()[0], 4)
        self.assertTrue(path.is_file())
        self.assertTrue((self.old / paths.OWNER).is_file())
        self.assertFalse((self.old / DOWNLOAD).exists())
        self.assertEqual((self.new / DOWNLOAD).read_bytes(), b'original')

    def test_unchanged_size_and_timestamp_cannot_hide_modified_content(self):
        seed(self.old, b'original')
        self.move()
        for parent in (self.old, self.new):
            path = parent / DOWNLOAD
            when = path.stat().st_mtime_ns
            path.write_bytes(b'overrule')
            os.utime(path, ns=(when, when))
            self.unchanged()
            path.write_bytes(b'original')
            os.utime(path, ns=(when, when))
        self.assertEqual(self.clean()[0], 4)

    def test_replacement_lock_extra_stream_and_journal_preserve_entire_source(self):
        seed(self.old, b'original')
        self.move()
        path = self.old / DOWNLOAD
        with path.open('rb'):
            self.unchanged()
        with (self.new / DOWNLOAD).open('r+b'):
            self.unchanged()
        with paths.relocation_lock(self.program):
            self.unchanged()
        link = self.root / 'additional.mp4'
        os.link(path, link)
        self.unchanged()
        link.unlink()
        journal = self.new / (migration.CARDS + '-wal')
        journal.write_bytes(b'pending')
        self.unchanged()
        journal.unlink()
        other = Path(str(path) + ':private')
        other.write_bytes(b'keep')
        self.unchanged()
        self.assertEqual(other.read_bytes(), b'keep')
        other.unlink()
        former = self.root / 'former.mp4'
        path.rename(former)
        path.write_bytes(former.read_bytes())
        when = former.stat().st_mtime_ns
        os.utime(path, ns=(when, when))
        self.unchanged()

    def test_changed_owner_or_missing_target_keeps_originals(self):
        seed(self.old, b'original')
        self.move()
        owner = self.new / paths.OWNER
        original = owner.read_bytes()
        owner.write_bytes(b'invalid')
        self.unchanged()
        owner.write_bytes(original)
        (self.new / DOWNLOAD).unlink()
        self.unchanged()

    def test_unlisted_or_malformed_receipt_and_extra_files_cannot_expand_scope(self):
        seed(self.old, b'original')
        self.move()
        for relative in [Path('HoshiRadio.exe'), Path('../outside.mp4'), self.root / 'outside.mp4']:
            path = self.old / relative
            put(path)
            with patch.dict(self.files, {relative: (release.stamp(path),) * 2}):
                self.unchanged()
            self.assertTrue(path.is_file())
        put(self.old / COURSE / 'notebook35.json', b'new')
        self.unchanged()

    def test_delete_is_rolled_back_before_close_and_copies_stay_locked(self):
        seed(self.old, b'original')
        self.move()
        original = release._mark
        calls = []

        def fail(handle, remove):
            calls.append(remove)
            if len(calls) == 2:
                with self.assertRaises(PermissionError):
                    (self.new / DOWNLOAD).write_bytes(b'changed')
                with self.assertRaises(PermissionError):
                    (self.new / DOWNLOAD.parent).rename(self.root / 'replaced')
                raise PermissionError
            original(handle, remove)

        with patch.object(release, '_mark', fail):
            self.unchanged()
        self.assertEqual(calls, [True, True, False])
        self.assertEqual(self.clean()[0], 4)
