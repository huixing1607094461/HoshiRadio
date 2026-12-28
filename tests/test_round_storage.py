"""Round progress follows the owning collection through local restores and upgrades."""
from contextlib import closing
from datetime import datetime
from pathlib import Path
import sqlite3
import unittest

import test_library as library
import test_migrate_install as install
import archive35
import review354 as review
import rounds413 as rounds


NOW = int(datetime(2026, 12, 31, 12).timestamp())


def connect(home):
    db = sqlite3.connect(home / archive35.DB)
    db.row_factory = sqlite3.Row
    return db


def seed(home, source=''):
    # A pre-round collection with no settings or review history.
    with closing(connect(home)) as db, db:
        db.execute("""CREATE TABLE cards(id INTEGER PRIMARY KEY,lesson,source,a,b,line,zh,
                      note,word,kana,base,pos,meaning,sound,due,days)""")
        db.executemany("""INSERT INTO cards VALUES(NULL,'manual',?,0,1,?,'译文','笔记',
                          ?,'',?,'名词','释义',X'',0,0)""",
                       [(source, word+'。', word, word) for word in '駅空山海'])


def rate(home, *, daily=None, size=None, kind=None):
    with closing(connect(home)) as db:
        state = rounds.prepare(db, NOW)
        if daily is not None:
            state = rounds.prepare(db, NOW, daily=daily, size=size, expected=state)
        if kind is not None:
            state = rounds.remember(db, state, kind)
        review.grade_card(db, state.ids[0], 2, NOW, round_state=state)


def progress(home):
    with closing(connect(home)) as db:
        rounds.validate(db)
        state = rounds.prepare(db, NOW)
        return (state.daily, state.size, state.completed, state.kind, state.learned, state.ids,
                db.execute('SELECT id,days,due FROM cards ORDER BY id').fetchall(),
                db.execute('SELECT * FROM reviews354 ORDER BY rowid').fetchall())


class RoundArchives(library.Fixtures):
    def test_restore_and_rollback_recover_matching_round_history_and_limits(self):
        seed(self.home)
        old = self.home / 'old.zip'
        mid = self.home / 'mid.zip'
        archive35.backup(self.home, old)
        rate(self.home, daily=4, size=3, kind=2)
        first = progress(self.home)
        self.assertEqual(first[:5], (4, 3, 1, 2, 1))
        self.assertEqual(len(first[5]), 2)
        archive35.backup(self.home, mid)
        rate(self.home)
        second = progress(self.home)
        self.assertEqual(second[2], 2)
        self.assertEqual(second[5], first[5][1:])

        safety = archive35.restore(self.home, mid)
        self.assertEqual(progress(self.home), first)
        archive35.restore(self.home, safety)
        self.assertEqual(progress(self.home), second)
        archive35.restore(self.home, old)
        with closing(connect(self.home)) as db:
            restored = rounds.prepare(db, NOW)
            self.assertEqual((restored.daily, restored.size, restored.completed), (10, 20, 0))
            self.assertEqual(set(restored.ids), {1, 2, 3, 4})
            self.assertEqual(review.stats(db)[2], 0)

    def test_invalid_round_in_a_well_formed_zip_leaves_the_active_library_untouched(self):
        seed(self.home)
        rate(self.home, daily=4, size=3, kind=1)
        before = progress(self.home)
        damaged = self.home / 'damaged'
        damaged.mkdir()
        with closing(connect(self.home)) as src, closing(connect(damaged)) as dest, dest:
            src.backup(dest)
            self.assertEqual(dest.execute("UPDATE round413 SET state='not-json'").rowcount, 1)
        path = self.home / 'invalid.zip'
        archive35.backup(damaged, path)
        with self.assertRaises(ValueError):
            archive35.restore(self.home, path)
        self.assertEqual(progress(self.home), before)


class RoundMigration(unittest.TestCase):
    # Creates two fake installation roots and replaces process enumeration.
    setUp = install.Migration.setUp

    def test_guest_and_profile_rounds_survive_offline_migration_with_relocated_sources(self):
        install.put(self.original / 'HoshiRadio.exe')
        expected = {}
        for key, daily, size, kind in ((Path(), 3, 3, 1), (install.ACCOUNT, 4, 4, 2)):
            home = self.original / key
            media = home / install.DOWNLOAD
            install.put(media)
            seed(home, str(media))
            rate(home, daily=daily, size=size, kind=kind)
            expected[key] = progress(home)
        snapshot = self.home / 'independent'
        install.migration.create_backup(self.original, snapshot, self.target)
        install.migration.migrate(snapshot, self.original, self.target, apply=True)
        for key, state in expected.items():
            for root in (self.original, snapshot, self.target):
                self.assertEqual(progress(root / key), state)
            with closing(connect(self.target / key)) as db:
                entries = db.execute('SELECT DISTINCT source FROM cards').fetchall()
                self.assertEqual(len(entries), 1)
                self.assertTrue(Path(entries[0][0]) == self.target / key / install.DOWNLOAD)
        rate(self.target)
        self.assertEqual(progress(self.target)[2], 2)
        self.assertEqual(progress(self.target / install.ACCOUNT), expected[install.ACCOUNT])
        self.assertEqual(progress(self.original), expected[Path()])
