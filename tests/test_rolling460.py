"""Opt-in backups against generated, disposable study libraries only."""
from datetime import datetime
import hashlib
import json
import os
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

import test_library as library
import archive35


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class Rolling(library.Fixtures):
    def setUp(self):
        super().setUp()
        import rolling460
        self.auto = rolling460
        self.path = self.home / 'rolling460.json'
        self.root = self.home / '学习备份'

    def test_off_until_enabled_and_due_by_elapsed_days(self):
        a = self.auto
        self.assertEqual(a.directory(self.home), self.root)
        self.assertEqual(a.load(self.home), a.Settings())
        self.assertFalse(a.due(a.Settings(), 1000000))
        with self.assertRaises(ValueError):
            a.run(self.home)
        self.assertFalse(self.path.exists() or self.root.exists())
        for days in (1, 3, 7):
            self.assertTrue(a.due(a.save(self.home, days, 10), 1000))
            s = a.Settings(days, 1, 1000)
            self.assertFalse(a.due(s, 999))
            self.assertFalse(a.due(s, 999 + days * 86400))
            self.assertTrue(a.due(s, 1000 + days * 86400))
        for args in ((True, 3), (3.0, 1), (2, 3), (0, True), (7, 0), (7, 11)):
            with self.assertRaises(ValueError):
                a.save(self.home, *args)
        self.assertEqual(a.load(self.home), a.Settings(7, 10))

    def test_invalid_configuration_does_not_grant_deletion(self):
        a = self.auto
        a.save(self.home, 1, 1)
        saved = a.run(self.home)
        raw = json.loads(self.path.read_text('utf8'))
        bad = [[f'../{saved.name}', raw['owned'][0][1]]]
        for data in ('{', '[]', json.dumps(dict(raw, owned=bad)), json.dumps(dict(raw, last=True)),
                     json.dumps(dict(raw, owned=raw['owned'] * 2)), '[' * 2000 + ']' * 2000):
            self.path.write_text(data, 'utf8')
            self.assertEqual(a.load(self.home), a.Settings())
            with self.assertRaises(ValueError):
                a.save(self.home, 1, 1)
            with self.assertRaises(ValueError):
                a.run(self.home)
            self.assertEqual(self.path.read_text('utf8'), data)
            self.assertTrue(saved.exists())

    def test_restore_and_keep_latest_including_same_second(self):
        a = self.auto
        a.save(self.home, 7, 2)
        (self.home / 'account.json').write_bytes(b'private')
        with patch.object(a, 'datetime') as clock:
            clock.now.return_value = datetime(2026, 12, 29)
            one, two, three = [a.run(self.home) for _ in range(3)]
        self.assertEqual(set(self.root.iterdir()), {two, three})
        self.assertFalse(one.exists())
        settings = a.load(self.home)
        self.assertGreater(settings.last, 0)
        self.assertEqual(settings.owned, tuple((p.name, hashlib.sha256(p.read_bytes()).hexdigest())
                                              for p in (three, two)))
        self.assertEqual(a.save(self.home, 0, 1).last, settings.last)
        self.assertEqual(a.save(self.home, 3, 1).owned, settings.owned)
        with zipfile.ZipFile(three) as z:
            self.assertEqual(z.comment, b'HoshiRadio:rolling460:' + three.name.encode())
            self.assertEqual(set(z.namelist()), {archive35.META} | {
                p.relative_to(self.home).as_posix() for p in self.folder.iterdir()})
        restored = self.home / 'restore'
        restored.mkdir()
        archive35.restore(restored, three)
        for p in self.folder.iterdir():
            self.assertEqual((restored / p.relative_to(self.home)).read_bytes(), p.read_bytes())
        self.assertEqual(set(self.root.iterdir()), {two, three})
        latest = a.run(self.home)
        self.assertEqual(list(self.root.iterdir()), [latest])

    def test_distinct_profile_manual_and_safety_archives(self):
        a = self.auto
        a.save(self.home, 1, 1)
        original = a.run(self.home)
        profile = self.home / 'profiles365' / ('b' * 32)
        profile.mkdir(parents=True)
        (profile / archive35.VOCAB).write_text('example', 'utf8')
        self.assertEqual(a.load(profile), a.Settings())
        a.save(profile, 7, 1)
        first = a.run(profile)
        root = first.parent
        other = root / original.name
        other.write_bytes(original.read_bytes())
        manual, safety = root / '自动-手动.zip', root / '恢复前-示例.zip'
        for path in (manual, safety):
            archive35.backup(profile, path)
        latest = a.run(profile)
        self.assertEqual(set(root.iterdir()), {manual, safety, other, latest})
        self.assertEqual(list(self.root.iterdir()), [original])
        self.assertEqual(a.load(self.home).days, 1)

    def test_modified_and_replaced_packages_never_rotated(self):
        a = self.auto
        a.save(self.home, 1, 1)
        modified = a.run(self.home)
        with zipfile.ZipFile(modified, 'a') as z:
            z.writestr('other.txt', b'changed')
        replaced = a.run(self.home)
        archive35.backup(self.home, replaced)
        # Even a matching recorded digest is insufficient without the ZIP marker.
        raw = json.loads(self.path.read_text('utf8'))
        raw['owned'][0][1] = hashlib.sha256(replaced.read_bytes()).hexdigest()
        self.path.write_text(json.dumps(raw), 'utf8')
        third = a.run(self.home)
        self.assertEqual(set(self.root.iterdir()), {modified, replaced, third})

    def test_collision_never_overwrites(self):
        a = self.auto
        a.save(self.home, 1, 1)
        with patch.object(a, 'datetime') as clock, patch.object(a.secrets, 'token_hex', return_value='a' * 32):
            clock.now.return_value = datetime(2026, 12, 29)
            first = a.run(self.home)
            saved = first.read_bytes(), self.path.read_bytes()
            with self.assertRaises(FileExistsError):
                a.run(self.home)
            self.assertEqual(saved, (first.read_bytes(), self.path.read_bytes()))

    def test_rollback_on_full_disk_interruption_and_bad_payload(self):
        a = self.auto
        a.save(self.home, 1, 1)
        first = a.run(self.home)
        saved = first.read_bytes(), self.path.read_bytes()

        def interrupted(home, stage):
            stage.write_bytes(b'partial')
            raise OSError('interrupted')

        for failure in (patch.object(a.shutil, 'disk_usage', return_value=SimpleNamespace(free=0)),
                        patch.object(archive35, 'backup', side_effect=interrupted),
                        patch.object(a.QSaveFile, 'commit', return_value=False)):
            with failure, self.assertRaises(OSError):
                a.run(self.home)
            self.assertEqual(list(self.root.iterdir()), [first])
            self.assertEqual(saved, (first.read_bytes(), self.path.read_bytes()))
        (self.folder / 'edits.json').write_bytes(b'[]')
        with self.assertRaises(ValueError):
            a.run(self.home)
        self.assertEqual(list(self.root.iterdir()), [first])
        self.assertEqual(saved, (first.read_bytes(), self.path.read_bytes()))

    def test_links_and_concurrent_writes(self):
        a = self.auto
        a.save(self.home, 1, 1)
        with a._locked(self.home):
            with self.assertRaises(OSError):
                a.save(self.home, 0, 1)
            with self.assertRaises(OSError):
                a.run(self.home)
        first = a.run(self.home)
        os.link(first, self.home / 'alias.zip')
        latest = a.run(self.home)
        os.link(self.folder / 'edits.json', self.home / 'copied.json')
        with self.assertRaises(ValueError):
            a.run(self.home)
        self.assertEqual(set(self.root.iterdir()), {first, latest})
        os.link(self.path, self.home / 'other.json')
        self.assertEqual(a.load(self.home), a.Settings())
        with self.assertRaises(ValueError):
            a.save(self.home, 1, 3)
