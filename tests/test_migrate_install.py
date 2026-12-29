"""Exercise version migration against isolated synthetic data, never an installed library."""
from contextlib import closing, redirect_stderr, redirect_stdout
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
import zipfile


path = Path(__file__).resolve().parents[1] / 'scripts/migrate_install.py'
spec = importlib.util.spec_from_file_location('migrate_install', path)
migration = importlib.util.module_from_spec(spec)
spec.loader.exec_module(migration)
COURSE = Path('lessons') / ('a' * 20)
DOWNLOAD = Path('下载视频/demo.mp4')
ACCOUNT = Path('profiles365') / ('b' * 32)


def put(path, data=b'fixture'):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def snapshot(home):
    return {p.relative_to(home): (p.read_bytes(), p.stat().st_mtime_ns)
            for p in home.rglob('*') if p.is_file()}


class Migration(unittest.TestCase):
    def setUp(self):
        self.process = self.enterContext(patch.object(migration, 'check_processes'))
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.backup, self.original, self.target = (self.home / p for p in ('snapshot', 'old', 'new'))
        for folder in (self.backup, self.original, self.target):
            folder.mkdir()
        put(self.original / '自定义词库.tsv', b'live copy')
        put(self.target / 'HoshiRadio.exe')
        put(self.target / 'base_library.zip')
        put(self.target / 'assets/terms.json', b'[]')
        self.args = (self.backup, self.original, self.target)

    def library(self, key, value, base=None):
        src = (base or self.backup) / key
        origin = self.original / key
        put(src / DOWNLOAD, value)
        put(src / DOWNLOAD.with_suffix('.srt'))
        put(src / '下载视频' / ('.hoshi-part-' + '4' * 24) / 'video.resume')
        put(src / '自定义词库.tsv', value)
        put(src / 'preferences353.json', json.dumps(
            dict(quality=80, directory=str(origin / DOWNLOAD.parent))).encode())
        for name in ('audio.wav', 'asr353.json', 'ocr353.json', 'lines.json',
                     'ocr-precise-0.8.json', 'questions362.json', 'offset32.txt', 'notebook35.json'):
            put(src / COURSE / name, value)
        put(src / COURSE / 'course35.json', json.dumps(
            dict(source=str(origin / DOWNLOAD), row=12, learned=['one'])).encode())
        put(src / 'avatar365.png', value)
        (src / '学习备份').mkdir()
        with zipfile.ZipFile(src / '学习备份/test.zip', 'w') as archive:
            archive.writestr('HoshiRadio.txt', b'HoshiRadio-learning-3.5')
            archive.writestr('自定义词库.tsv', value)
        for name in migration.DATABASES:
            with closing(sqlite3.connect(src / name)) as db, db:
                db.execute('CREATE TABLE history(k INTEGER PRIMARY KEY, a BLOB)')
                db.execute('INSERT INTO history VALUES(1, ?)', (value,))
                if name == migration.CARDS:
                    db.execute('CREATE TABLE cards(id INTEGER PRIMARY KEY, source TEXT, sound BLOB)')
                    db.executemany('INSERT INTO cards(source,sound) VALUES(?,?)',
                                   [(str(origin / DOWNLOAD), value), ('', value), (None, value)])

    def installed(self):
        put(self.original / 'HoshiRadio.exe')
        return self.home / 'independent'

    def test_offline_backup_precedes_migration_preserving_both_libraries(self):
        backup = self.installed()
        self.library(Path(), b'guest', self.original)
        self.library(ACCOUNT, b'signed-in', self.original)
        (self.original / '学习备份/test.zip').rename(self.original / '学习备份-demo.zip')
        expected = snapshot(self.original)
        del expected[Path('HoshiRadio.exe')]
        for excluded in ('Browser/Default/Cookies', 'profiles365/account365.dpapi',
                         'profiles365/login-method365.txt', 'account-service.json', 'teaching.dpapi',
                         'assets/terms.json', 'pyd.dll', 'base_library.zip', 'unrelated/private.json',
                         ACCOUNT / 'Browser/session', ACCOUNT / 'teaching.dpapi'):
            put(self.original / excluded)
        old, clean = snapshot(self.original), snapshot(self.target)
        result = migration.create_backup(self.original, backup, self.target)
        self.assertEqual((result['libraries'], result['files']), (2, len(expected)))
        self.assertEqual(self.process.call_count, 2)
        self.assertEqual(snapshot(self.original), old)
        self.assertEqual(snapshot(backup), expected)
        self.assertEqual(snapshot(self.target), clean)
        self.assertTrue((backup / '学习备份').is_dir())
        self.assertFalse(os.path.samefile(self.original / DOWNLOAD, backup / DOWNLOAD))
        migrated = migration.migrate(backup, self.original, self.target, apply=True)
        self.assertEqual(migrated['databases'], 6)
        self.assertEqual(snapshot(backup), expected)
        for key in (Path(), ACCOUNT):
            home = self.target / key
            self.assertEqual(json.loads((home / COURSE / 'course35.json').read_bytes())['source'],
                             str(home / DOWNLOAD))

    def test_recovery_hints_and_preserved_checkpoints_stay_in_their_own_library(self):
        backup = self.installed()
        for key, value in ((Path(), b'guest'), (ACCOUNT, b'profile')):
            root = self.original / key
            put(root / 'tasks465.json', value)
            for kind in ('asr', 'ocr'):
                name = kind + '353-' + hashlib.sha256(value).hexdigest() + '.json'
                put(root / '中断任务备份' / name, value)
        before = snapshot(self.original)
        migration.create_backup(self.original, backup, self.target)
        migration.migrate(backup, self.original, self.target, apply=True)
        self.assertEqual(snapshot(self.original), before)
        for copy in (backup, self.target):
            for path, (value, *_) in before.items():
                if path.name == 'tasks465.json' or '中断任务备份' in path.parts:
                    self.assertEqual((copy / path).read_bytes(), value)
                    self.assertFalse(os.path.samefile(copy / path, self.original / path))
        put(self.original / '中断任务备份' / 'other.json')
        with self.assertRaises(migration.Unsafe):
            migration.inventory(self.original, guest=True, installed=True)

    def test_upgrade_copies_rolling_ownership_and_same_named_archives_only_within_their_library(self):
        backup = self.installed()
        name = '自动-20260101-120000-' + 'd' * 32 + '.zip'
        legacy = Path('profiles365') / ('c' * 32)
        put(self.original / legacy / '自定义词库.tsv', b'older profile')
        for key, days, value in ((Path(), 1, b'guest'), (ACCOUNT, 7, b'account')):
            home = self.original / key
            auto = home / '学习备份' / name
            auto.parent.mkdir(parents=True)
            with zipfile.ZipFile(auto, 'w') as archive:
                archive.comment = b'HoshiRadio:rolling460:' + name.encode()
                archive.writestr('HoshiRadio.txt', b'HoshiRadio-learning-3.5')
                archive.writestr('自定义词库.tsv', value)
            owned = [[name, hashlib.sha256(auto.read_bytes()).hexdigest()]]
            put(home / 'rolling460.json', json.dumps(
                dict(v=1, days=days, keep=3, last=1767240000, owned=owned)).encode())
        before = snapshot(self.original)
        migration.create_backup(self.original, backup, self.target)
        migration.migrate(backup, self.original, self.target, apply=True)
        self.assertEqual(snapshot(self.original), before)
        for copy in (backup, self.target):
            for key in (Path(), ACCOUNT):
                for relative in ('rolling460.json', '学习备份/' + name):
                    path = key / relative
                    self.assertEqual((copy / path).read_bytes(), before[path][0])
                    self.assertFalse(os.path.samefile(copy / path, self.original / path))
            self.assertFalse((copy / legacy / 'rolling460.json').exists())

    def test_rolling_config_is_neither_overwritten_nor_accepted_inside_a_learning_zip(self):
        config = self.target / 'rolling460.json'
        put(config, b'existing')
        with self.assertRaisesRegex(migration.Unsafe, '拒绝覆盖'):
            migration.migrate(*self.args, apply=True)
        self.assertEqual(config.read_bytes(), b'existing')
        config.unlink()
        before = snapshot(self.target)
        path = self.backup / ACCOUNT / '学习备份' / '自动-test.zip'
        path.parent.mkdir(parents=True)
        for name in ('rolling460.json', 'HoshiRadio.txt'):
            with zipfile.ZipFile(path, 'w') as archive:
                archive.writestr('HoshiRadio.txt', b'HoshiRadio-learning-3.5')
                if name == 'HoshiRadio.txt':
                    with self.assertWarns(UserWarning):
                        archive.writestr(name, b'HoshiRadio-learning-3.5')
                else:
                    archive.writestr(name, b'{}')
            with self.assertRaises(migration.Unsafe):
                migration.migrate(*self.args, apply=True)
            self.assertEqual(snapshot(self.target), before)

    def test_no_executable_no_learning_data_unknown_file_or_busy_database(self):
        backup = self.installed()
        (self.original / 'HoshiRadio.exe').unlink()
        with self.assertRaisesRegex(migration.Unsafe, '旧版目录'):
            migration.create_backup(self.original, backup, self.target)
        put(self.original / 'HoshiRadio.exe')
        (self.original / '自定义词库.tsv').unlink()
        put(self.original / 'profiles365/account365.dpapi')
        with self.assertRaisesRegex(migration.Unsafe, '没有可迁移'):
            migration.create_backup(self.original, backup, self.target)
        put(self.original / ACCOUNT / '自定义词库.tsv')
        for path in ('收藏.sqlite3-wal', 'other.sqlite3', ACCOUNT / 'today360.sqlite3-shm',
                     COURSE / 'other.json', ACCOUNT / '下载视频/unknown.bin'):
            put(self.original / path)
            with self.assertRaises(migration.Unsafe):
                migration.create_backup(self.original, backup, self.target)
            self.assertFalse(backup.exists())
            (self.original / path).unlink()
        migration.create_backup(self.original, backup, self.target)
        self.assertTrue((backup / ACCOUNT / '自定义词库.tsv').is_file())

    def test_backup_location_install_presence_and_space_must_be_safe(self):
        backup = self.installed()
        for path in (self.backup, self.original / 'inside', self.target / 'inside', Path('relative')):
            with self.assertRaises(migration.Unsafe):
                migration.create_backup(self.original, path, self.target)
        with patch.object(migration.shutil, 'disk_usage') as usage:
            for free in (0, 10000):  # A single small file fits in 10 KB, two staged copies do not.
                usage.return_value.free = free
                with self.assertRaisesRegex(migration.Unsafe, '空间不足'):
                    migration.create_backup(self.original, backup, self.target)
        put(self.target / '自定义词库.tsv', b'existing')
        with self.assertRaisesRegex(migration.Unsafe, '拒绝覆盖'):
            migration.create_backup(self.original, backup, self.target)
        self.assertEqual((self.target / '自定义词库.tsv').read_bytes(), b'existing')
        self.assertFalse(backup.exists())

    def test_changed_case_of_learning_root_never_silently_skips_data(self):
        backup = self.installed()
        for path in ('Lessons', 'Profiles365', 'TODAY360.sqlite3', 'Preferences353.json', 'Rolling460.json'):
            item = self.original / path
            if item.suffix:
                put(item)
            else:
                item.mkdir()
            with self.assertRaisesRegex(migration.Unsafe, '大小写'):
                migration.create_backup(self.original, backup, self.target)
            self.assertFalse(backup.exists())
            if item.is_file():
                item.unlink()
            else:
                item.rmdir()

    def test_process_identity_and_concurrent_start(self):
        current = f'"HoshiRadio.exe","{os.getpid()}","Console"'.encode()
        migration.check_listing(b'"another.exe","12","Console"\r\n' + current)
        other = f'"HOSHIRADIO.EXE","{os.getpid()+1}","Console"'.encode()
        for output in (b'', b'process error', current + b'\n' + other, b'"HoshiRadio.exe","?","Console"'):
            with self.assertRaises(migration.Unsafe):
                migration.check_listing(output)
        backup = self.installed()
        self.process.side_effect = [None, migration.Unsafe('busy')]
        with self.assertRaisesRegex(migration.Unsafe, 'busy'):
            migration.create_backup(self.original, backup, self.target)
        self.assertFalse(backup.exists())

    def test_source_change_and_broken_database_never_publish_partial_backups(self):
        backup = self.installed()
        copy = migration.copy_checked

        def change(source, destination):
            copy(source, destination)
            put(source, b'modified while copying')

        with patch.object(migration, 'copy_checked', change), self.assertRaisesRegex(migration.Unsafe, '变化'):
            migration.create_backup(self.original, backup, self.target)
        put(self.original / migration.CARDS, b'invalid')
        with self.assertRaises(sqlite3.DatabaseError):
            migration.create_backup(self.original, backup, self.target)
        self.assertEqual(set(self.home.iterdir()), set(self.args))

    def test_target_marker_excludes_concurrent_migration_and_is_removed_after_success(self):
        marker = self.target / migration.MIGRATING
        put(self.backup / '自定义词库.tsv')
        copy = migration.copy_checked

        def competing_copy(source, destination):
            self.assertTrue(os.path.lexists(marker))
            with self.assertRaisesRegex(migration.Unsafe, '正在迁移'):
                migration.migrate(*self.args, apply=True)
            copy(source, destination)

        with patch.object(migration, 'copy_checked', competing_copy):
            migration.migrate(*self.args, apply=True)
        self.assertFalse(os.path.lexists(marker))

    @unittest.skipUnless(os.name == 'nt', 'Windows process check')
    def test_existing_backup_checks_processes_before_writing_and_before_publish(self):
        put(self.backup / '自定义词库.tsv')
        clean = set(self.target.iterdir())
        marker = self.target / migration.MIGRATING
        busy = migration.Unsafe('busy')
        self.process.side_effect = [busy, None, busy]
        for _ in range(2):
            with self.assertRaisesRegex(migration.Unsafe, 'busy'):
                migration.migrate(*self.args, apply=True)
            self.assertEqual(set(self.target.iterdir()), clean)
            self.assertFalse(os.path.lexists(marker))
        put(marker, b'other owner')
        with self.assertRaisesRegex(migration.Unsafe, '正在迁移'):
            migration.migrate(*self.args, apply=True)
        self.assertEqual(marker.read_bytes(), b'other owner')

    def test_missing_download_folders_allowed_but_cross_account_preferences_rejected(self):
        prefs = Path('preferences353.json')
        external = self.home / 'removed'
        for key, folder in ((Path(), self.original / ACCOUNT / 'removed'), (ACCOUNT, self.original / 'removed')):
            put(self.backup / key / prefs, json.dumps(dict(directory=str(folder))).encode())
            with self.assertRaisesRegex(migration.Unsafe, '其他账号'):
                migration.migrate(*self.args, apply=True)
            (self.backup / key / prefs).unlink()
        put(self.backup / prefs, json.dumps(dict(directory=str(external), quality=80)).encode())
        put(self.backup / ACCOUNT / prefs, json.dumps(dict(directory=str(self.original / ACCOUNT / 'gone'))).encode())
        migration.migrate(*self.args, apply=True)
        self.assertEqual(json.loads((self.target / prefs).read_bytes()), dict(directory=str(external), quality=80))
        self.assertEqual(json.loads((self.target / ACCOUNT / prefs).read_bytes())['directory'],
                         str(self.target / ACCOUNT / '下载视频'))

    def test_create_backup_requires_apply_and_completed_copy_survives_migration_error(self):
        backup = self.installed()
        put(self.original / COURSE / 'course35.json', b'{"source":"missing.mp4"}')
        args = ['--original', str(self.original), '--backup', str(backup),
                '--target', str(self.target), '--create-backup']
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
            migration.main(args)
        self.assertEqual(error.exception.code, 2)
        self.assertFalse(backup.exists())
        clean = snapshot(self.target)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(migration.main(args + ['--apply']), 2)
        self.assertTrue((backup / COURSE / 'course35.json').exists())
        self.assertEqual(snapshot(self.target), clean)

    def test_two_accounts_and_guest_copy_preserving_histories_and_excluding_login(self):
        accounts = {Path(): b'guest', ACCOUNT: b'first', Path('profiles365') / ('c' * 32): b'second'}
        for key, value in accounts.items():
            self.library(key, value)
            put(self.backup / key / 'appearance450.json',
                json.dumps(dict(v=1, folder='synthetic', name=value.decode()+'.jpg')).encode())
        private = ['profiles365/account365.dpapi', 'profiles365/login-method365.txt',
                   'teaching.dpapi', 'account-service.json', 'Browser/Default/Cookies']
        for item in private:
            put(self.backup / item, b'excluded')
        old, backup, target = map(snapshot, (self.original, self.backup, self.target))
        plan = migration.migrate(*self.args)
        self.assertEqual(snapshot(self.target), target)
        self.assertEqual(migration.migrate(*self.args, apply=True), plan)
        self.assertEqual((plan['libraries'], plan['databases']), (3, 9))
        self.assertEqual(snapshot(self.original), old)
        self.assertEqual(snapshot(self.backup), backup)
        self.assertTrue(all(not (self.target / item).exists() for item in private))
        for key, value in accounts.items():
            copied = self.target / key
            self.assertEqual((copied / 'appearance450.json').read_bytes(),
                             (self.backup / key / 'appearance450.json').read_bytes())
            self.assertEqual(json.loads((copied / COURSE / 'course35.json').read_text('utf8')),
                             dict(source=str(copied / DOWNLOAD), row=12, learned=['one']))
            self.assertEqual(json.loads((copied / 'preferences353.json').read_text('utf8')),
                             dict(quality=80, directory=str(copied / DOWNLOAD.parent)))
            self.assertEqual((copied / '自定义词库.tsv').read_bytes(), value)
            with closing(migration.database(copied / migration.CARDS)) as db:
                self.assertEqual(db.execute('SELECT source,sound FROM cards ORDER BY id').fetchall(),
                                 [(str(copied / DOWNLOAD), value), ('', value), (None, value)])
            for name, info in snapshot(self.backup / key).items():
                if name.parts[0] not in ('profiles365', 'Browser', *private) and name.name not in (
                        'course35.json', 'preferences353.json', migration.CARDS):
                    dest = copied / name
                    self.assertEqual((dest.read_bytes(), dest.stat().st_mtime_ns), info)

    def test_empty_guest_preserves_empty_account_and_no_login(self):
        (self.backup / ACCOUNT).mkdir(parents=True)
        put(self.backup / 'profiles365/account365.dpapi')
        migration.migrate(*self.args, apply=True)
        self.assertTrue((self.target / ACCOUNT).is_dir())
        self.assertFalse((self.target / 'profiles365/account365.dpapi').exists())

    def test_external_media_audio_only_and_pre_metadata_keys(self):
        media = self.home / 'external.mp4'
        put(media)
        put(self.backup / DOWNLOAD)
        info = (self.backup / DOWNLOAD).stat()
        seed = f'{self.original / DOWNLOAD}{info.st_mtime_ns}{info.st_size}0v3voc'
        older = Path('lessons') / hashlib.sha256(seed.encode()).hexdigest()[:20]
        put(self.backup / older / 'turbo10.json', b'[]')
        put(self.backup / COURSE / 'course35.json', json.dumps({'source': str(media)}).encode())
        audio = Path('lessons') / ('b' * 20) / 'course35.json'
        put(self.backup / audio, b'{"audio":true}')
        migration.migrate(*self.args, apply=True)
        self.assertEqual((self.target / audio).read_bytes(), b'{"audio":true}')
        self.assertEqual((self.target / COURSE / 'course35.json').read_bytes(),
                         (self.backup / COURSE / 'course35.json').read_bytes())
        self.assertEqual(json.loads((self.target / older / 'course35.json').read_text('utf8')),
                         dict(source=str(self.target / DOWNLOAD), clean=True))

    def test_existing_target_and_overlaps_never_merge(self):
        self.library(Path(), b'new')
        put(self.target / '自定义词库.tsv', b'existing')
        before = snapshot(self.target)
        for target in (self.target, self.original, self.backup, self.backup / 'lessons'):
            with self.assertRaises(migration.Unsafe):
                migration.migrate(self.backup, self.original, target, apply=True)
        self.assertEqual(snapshot(self.target), before)

    def test_missing_or_cross_library_media_never_publishes_partial_data(self):
        self.library(Path(), b'guest')
        self.library(ACCOUNT, b'account')
        before = snapshot(self.target)
        for other in (self.original / DOWNLOAD, self.original / ACCOUNT / '下载视频/missing.mp4'):
            put(self.backup / ACCOUNT / COURSE / 'course35.json', json.dumps(dict(source=str(other))).encode())
            with self.assertRaises(migration.Unsafe):
                migration.migrate(*self.args, apply=True)
            self.assertEqual(snapshot(self.target), before)

    def test_refuse_unknown_names_links_and_database_sidecars_without_disclosing_them(self):
        before = snapshot(self.target)
        for relative in ('收藏.sqlite3-wal', 'profiles365/unknown', COURSE / 'private.json'):
            put(self.backup / relative)
            out = io.StringIO()
            with redirect_stdout(out):
                code = migration.main(['--backup', str(self.backup), '--original', str(self.original),
                                       '--target', str(self.target), '--apply'])
            self.assertEqual(code, 2)
            self.assertNotIn(str(relative), out.getvalue())
            (self.backup / relative).unlink()
        os.link(self.original / '自定义词库.tsv', self.backup / '自定义词库.tsv')
        with self.assertRaises(migration.Unsafe):
            migration.migrate(*self.args, apply=True)
        self.assertEqual(snapshot(self.target), before)

    def test_corrupt_database_and_unrelated_row_change_abort(self):
        before = snapshot(self.target)
        put(self.backup / migration.CARDS, b'bad')
        with self.assertRaises(sqlite3.DatabaseError):
            migration.migrate(*self.args, apply=True)
        (self.backup / migration.CARDS).unlink()
        self.library(Path(), b'guest')
        compare = migration.compare_rows

        def tamper(source, dest, entries, updates):
            with closing(sqlite3.connect(':memory:')) as different:
                dest.backup(different)
                different.execute('UPDATE history SET a=?', (b'changed',))
                compare(source, different, entries, updates)

        with patch.object(migration, 'compare_rows', tamper), self.assertRaises(migration.Unsafe):
            migration.migrate(*self.args, apply=True)
        self.assertEqual(snapshot(self.target), before)
