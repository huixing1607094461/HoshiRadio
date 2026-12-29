"""Move synthetic guest and account libraries within one installation."""
from contextlib import closing
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from test_migrate_install import ACCOUNT, COURSE, DOWNLOAD, migration, put, snapshot
from test_migrate_paths import seed
import storage_paths as paths


class RelocateStudy(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.program = self.root / '程序'
        put(self.program / 'HoshiRadio.exe')
        self.target = self.root / '新学习库'
        self.args = self.program, self.program, self.target

    def test_move_twice_and_upgrade_reads_active_data_only(self):
        old = self.program
        for key, payload in ((Path(), b'guest'), (ACCOUNT, b'member')):
            home = old / key
            seed(home, payload)
            put(home / COURSE / 'notebook35.json', payload)
            auto = home / '学习备份' / '自动.zip'
            auto.parent.mkdir()
            with zipfile.ZipFile(auto, 'w') as archive:
                archive.writestr('HoshiRadio.txt', b'HoshiRadio-learning-3.5')
                archive.writestr('自定义词库.tsv', payload)
        for name in ('profiles365/account365.dpapi', 'profiles365/login-method365.txt',
                     'account-service.json', 'model/model.bin', 'Browser/state'):
            put(old / name)
        original = snapshot(old)
        messages = []
        result = migration.relocate_study(*self.args, progress=messages.append)
        self.assertEqual((result['libraries'], result['databases']), (2, 2))
        self.assertGreaterEqual(len(messages), 3)
        self.assertEqual(paths.study_root(old), self.target)
        self.assertFalse(paths.relocation_busy(old))
        for p, value in original.items():
            self.assertEqual(snapshot(old)[p], value)
        self.assertFalse(any(p.suffix == '.dpapi' or p.name in {'login-method365.txt', 'account-service.json',
                                                                  'model.bin', 'state', 'HoshiRadio.exe'}
                             for p in snapshot(self.target)))
        put(self.target / '自定义词库.tsv', b'updated after move')
        first = snapshot(self.target)
        second = self.root / '第二次'
        migration.relocate_study(old, self.target, second)
        self.assertEqual(snapshot(self.target), first)
        self.assertEqual(paths.study_root(old), second)
        self.assertNotEqual((second / paths.OWNER).read_bytes(), (self.target / paths.OWNER).read_bytes())
        backup, upgrade = self.root / 'backup', self.root / 'next'
        put(upgrade / 'HoshiRadio.exe')
        with patch.object(migration, 'check_processes'):
            migration.create_backup(old, backup, upgrade)
            migration.migrate(backup, old, upgrade, apply=True)
        for library in (second, upgrade):
            self.assertEqual((library / '自定义词库.tsv').read_bytes(), b'updated after move')
            for key, payload in ((Path(), b'guest'), (ACCOUNT, b'member')):
                home = library / key
                self.assertEqual((home / DOWNLOAD).read_bytes(), payload)
                self.assertEqual((home / COURSE / 'notebook35.json').read_bytes(), payload)
                self.assertEqual((home / '学习备份/自动.zip').read_bytes(), original[key / '学习备份/自动.zip'][0])
                self.assertEqual(json.loads((home / COURSE / 'course35.json').read_bytes())['source'],
                                 str(home / DOWNLOAD))
                with closing(migration.database(home / migration.CARDS)) as db:
                    self.assertEqual(db.execute('SELECT * FROM cards').fetchall(), [(str(home / DOWNLOAD), payload)])

    def test_empty_library_and_detached_source_do_not_need_old_drive_after_commit(self):
        old = paths.bind_study_root(self.program, self.root / '初次独立')
        migration.relocate_study(self.program, old, self.target)
        old.rename(self.root / '已拔出')
        self.assertEqual(paths.study_root(self.program), self.target)
        self.target.rename(self.root / '目标暂时离线')
        with self.assertRaises(paths.StudyLocationError):
            paths.study_root(self.program)

    def test_no_merge_wrong_source_or_concurrent_operation(self):
        seed(self.program, b'first')
        before = snapshot(self.program)
        with paths.relocation_lock(self.program):
            self.assertTrue(paths.relocation_busy(self.program))
            with self.assertRaises(paths.StudyLocationError):
                migration.relocate_study(*self.args)
        with self.assertRaises(paths.StudyLocationError):
            migration.relocate_study(self.program, self.root / 'wrong', self.target)
        for target in (self.program, self.program / 'nested', self.root):
            with self.assertRaises(paths.StudyLocationError):
                migration.relocate_study(self.program, self.program, target)
        self.target.mkdir()
        with self.assertRaises(paths.StudyLocationError):
            migration.relocate_study(*self.args)
        self.assertEqual(snapshot(self.program), before)
        self.assertFalse(any(self.target.iterdir()))

    def test_low_disk_and_copy_failure_leave_active_root_and_files_untouched(self):
        seed(self.program, b'first')
        before = snapshot(self.program)
        with patch.object(migration.shutil, 'disk_usage') as usage:
            usage.return_value.free = 1
            with self.assertRaisesRegex(migration.Unsafe, '空间不足'):
                migration.relocate_study(*self.args)
            usage.assert_called_once_with(self.target.parent)
        with patch.object(migration, 'copy_checked', side_effect=OSError), self.assertRaises(OSError):
            migration.relocate_study(*self.args)
        self.assertEqual(paths.study_root(self.program), self.program)
        self.assertEqual(snapshot(self.program), before)
        self.assertEqual(list(self.root.iterdir()), [self.program])

    def test_change_during_copy_and_racing_destination_are_not_overwritten(self):
        seed(self.program, b'first')
        copy = migration.copy_checked

        def change(src, dest):
            copy(src, dest)
            put(self.program / '自定义词库.tsv', b'new')

        with patch.object(migration, 'copy_checked', change), self.assertRaisesRegex(migration.Unsafe, '变化'):
            migration.relocate_study(*self.args)
        self.assertEqual((self.program / '自定义词库.tsv').read_bytes(), b'new')
        self.assertFalse(self.target.exists())

        def compete(src, dest):
            copy(src, dest)
            put(self.target / '保留.txt')

        with patch.object(migration, 'copy_checked', compete), self.assertRaises(paths.StudyLocationError):
            migration.relocate_study(*self.args)
        self.assertEqual(paths.study_root(self.program), self.program)
        self.assertEqual([p.name for p in self.target.iterdir()], ['保留.txt'])

    def test_first_commit_failure_and_interrupted_marker_can_retry_without_fallback(self):
        seed(self.program, b'first')
        rename = Path.rename
        partial = {}
        before = snapshot(self.program)

        def fail(path, dest):
            if dest == self.program / paths.CONFIG:
                self.assertEqual(paths.study_root(self.program), self.program)
                partial[path] = path.read_bytes()
                marker = self.program / paths.EXTERNAL
                partial[marker] = marker.read_bytes()
                raise OSError
            return rename(path, dest)

        with patch.object(Path, 'rename', fail), self.assertRaises(OSError):
            migration.relocate_study(*self.args)
        self.assertEqual(snapshot(self.program), before)
        self.assertFalse(self.target.exists())
        for path, data in partial.items():
            put(path, data)
        self.assertEqual(paths.study_root(self.program), self.program)
        migration.relocate_study(*self.args)
        self.assertEqual(paths.study_root(self.program), self.target)
        (self.program / paths.CONFIG).unlink()
        with self.assertRaises(paths.StudyLocationError):
            paths.study_root(self.program)

    def test_existing_binding_commit_failure_preserves_original_location(self):
        old = paths.bind_study_root(self.program, self.root / '初次独立')
        seed(old, b'first')
        before = snapshot(self.root)
        with patch.object(Path, 'replace', side_effect=OSError), self.assertRaises(OSError):
            migration.relocate_study(self.program, old, self.target)
        self.assertEqual(paths.study_root(self.program), old)
        self.assertEqual(snapshot(self.root), before)
        self.assertFalse(self.target.exists())
