"""Exercise upgrades with independently selected application and library folders."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from test_migrate_install import ACCOUNT, COURSE, DOWNLOAD, migration, put, snapshot
from storage_paths import bind_study_root, study_root


def seed(home, payload):
    put(home / DOWNLOAD, payload)
    put(home / COURSE / 'course35.json', json.dumps(dict(source=str(home / DOWNLOAD), row=5)).encode())
    put(home / 'preferences353.json', json.dumps(dict(directory=str(home / DOWNLOAD.parent))).encode())
    with closing(sqlite3.connect(home / migration.CARDS)) as db, db:
        db.execute('CREATE TABLE cards(source TEXT, sound BLOB)')
        db.execute('INSERT INTO cards VALUES (?, ?)', (str(home / DOWNLOAD), payload))


class MigrationPaths(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(migration, 'check_processes'))
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.old = self.root / '旧版程序'
        self.new = self.root / '新安装'
        self.backup = self.root / '独立备份'
        for folder in (self.old, self.new):
            put(folder / 'HoshiRadio.exe')

    def upgrade(self, old, new):
        for key, payload in ((Path(), b'guest'), (ACCOUNT, b'account')):
            seed(old / key, payload)
        put(old / 'profiles365/account365.dpapi', b'excluded')
        before = snapshot(self.old), snapshot(old), snapshot(self.new), snapshot(new)
        copied = migration.create_backup(self.old, self.backup, self.new)
        self.assertEqual(copied['libraries'], 2)
        files = snapshot(self.backup)
        self.assertFalse(any(path.name.startswith('.study-') or path.suffix == '.dpapi' for path in files))
        args = self.backup, self.old, self.new
        plan = migration.migrate(*args)
        self.assertEqual(before, (snapshot(self.old), snapshot(old), snapshot(self.new), snapshot(new)))
        self.assertEqual(plan, migration.migrate(*args, apply=True))
        self.assertEqual((plan['relocated_json'], plan['relocated_card_paths']), (4, 2))
        self.assertEqual((snapshot(self.old), snapshot(old), snapshot(self.backup)), (*before[:2], files))
        if new != self.new:
            self.assertEqual(snapshot(self.new), before[2])
        self.assertEqual(study_root(self.new), new)
        for key, payload in ((Path(), b'guest'), (ACCOUNT, b'account')):
            home = new / key
            self.assertEqual((home / DOWNLOAD).read_bytes(), payload)
            self.assertEqual(json.loads((home / COURSE / 'course35.json').read_bytes()),
                             dict(source=str(home / DOWNLOAD), row=5))
            self.assertEqual(json.loads((home / 'preferences353.json').read_bytes()),
                             dict(directory=str(home / DOWNLOAD.parent)))
            with closing(migration.database(home / migration.CARDS)) as db:
                self.assertEqual(db.execute('SELECT * FROM cards').fetchall(), [(str(home / DOWNLOAD), payload)])
        with self.assertRaises(migration.Unsafe):
            migration.migrate(*args, apply=True)

    def test_legacy_to_separate_library(self):
        self.upgrade(self.old, bind_study_root(self.new, self.root / '学习 2'))

    def test_separate_library_to_combined_install(self):
        self.upgrade(bind_study_root(self.old, self.root / '学习 1'), self.new)

    def test_separate_to_separate(self):
        self.upgrade(bind_study_root(self.old, self.root / '学习 1'),
                     bind_study_root(self.new, self.root / '学习 2'))

    def test_no_overlaps_ambiguity_or_existing_files(self):
        old = bind_study_root(self.old, self.root / '学习 1')
        new = bind_study_root(self.new, self.root / '学习 2')
        put(old / '自定义词库.tsv')
        for location in (old, new, self.old, self.new):
            with self.assertRaisesRegex(migration.Unsafe, '重叠'):
                migration.create_backup(self.old, location / 'backup', self.new)
        for path in (old / migration.MIGRATING, new / migration.MIGRATING, new / 'other.txt',
                     self.old / '自定义词库.tsv', self.new / 'preferences353.json'):
            put(path)
            with self.assertRaises(migration.Unsafe):
                migration.create_backup(self.old, self.backup, self.new)
            self.assertFalse(self.backup.exists())
            path.unlink()

    def test_missing_owner_does_not_fall_back(self):
        old = bind_study_root(self.old, self.root / '学习 1')
        put(old / '自定义词库.tsv')
        (old / '.study-owner').unlink()
        with self.assertRaises(migration.Unsafe):
            migration.create_backup(self.old, self.backup, self.new)
        self.assertFalse(self.backup.exists())

    def test_low_space_checked_on_library_volume_before_backup(self):
        new = bind_study_root(self.new, self.root / '学习 2')
        put(self.old / '自定义词库.tsv')
        usage = migration.shutil.disk_usage
        with patch.object(migration.shutil, 'disk_usage',
                          side_effect=lambda folder: usage(folder)._replace(free=0 if folder == new else 10**9)):
            with self.assertRaisesRegex(migration.Unsafe, '空间不足'):
                migration.create_backup(self.old, self.backup, self.new)
        self.assertFalse(self.backup.exists())

    def test_changed_pointer_while_copying_leaves_no_partial_migration(self):
        new = bind_study_root(self.new, self.root / '学习 2')
        put(self.backup / '自定义词库.tsv')
        before = snapshot(new)
        copy = migration.copy_checked

        def interrupt(source, destination):
            self.assertTrue(destination.is_relative_to(new))
            for folder in (self.new, new):
                self.assertTrue((folder / migration.MIGRATING).is_file())
            copy(source, destination)
            put(self.new / '.study-location.json', b'{}')

        with patch.object(migration, 'copy_checked', interrupt), self.assertRaises(migration.Unsafe):
            migration.migrate(self.backup, self.old, self.new, apply=True)
        self.assertEqual(snapshot(new), before)
        self.assertFalse((self.new / migration.MIGRATING).exists())

    def test_standalone_cli_preflight_no_project_import_path(self):
        new = bind_study_root(self.new, self.root / '学习 2')
        put(self.backup / '自定义词库.tsv')
        before = snapshot(new)
        result = subprocess.run([sys.executable, '-I', '-X', 'utf8', migration.__file__,
                                 '--backup', self.backup, '--original', self.old, '--target', self.new],
                                cwd=self.root, capture_output=True, encoding='utf-8', timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('仅预检', result.stdout)
        self.assertEqual(snapshot(new), before)
