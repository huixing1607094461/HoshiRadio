"""Synthetic historical archives. No installation or historical user files required."""
from contextlib import closing
from datetime import datetime
import json
import sqlite3
from types import SimpleNamespace
from unittest.mock import patch
import zipfile

import test_library as library
import ai_usage362
import archive35
import listening423
import review354
import rounds413
import sentences
import today


NOW = int(datetime(2026, 1, 16, 12).timestamp())
DAY = datetime.fromtimestamp(NOW).date()
KEY = '0|こんにちは。'


class LegacyArchives(library.Fixtures):
    def setUp(self):
        super().setUp()
        self.target = self.home / 'target'
        self.target.mkdir()
        self.old = self.home / '3.6.5.2.zip'
        self.sound = sentences.clip(self.folder / 'audio.wav', 0, 3, padding=False)
        library.write(self.folder / 'course35.json',
                      dict(title='课前练习', position=4200, row=1, learned=[KEY], audio=True))
        library.write(self.folder / 'notebook35.json', {KEY: dict(zh='你好', notes={'こんにちは！': '问候'})})
        library.write(self.folder / 'questions362.json', {KEY: [dict(question='语气？', answer='亲切')]})
        (self.home / '自定义词库.tsv').write_text('駅\tえき\t车站', encoding='utf8')
        # 3.6.5.2 (b2ee969): practice.connect_cards, review354.grade_card,
        # sentences.schema and today.Activity.flush, before round413/listening423.
        with closing(sqlite3.connect(self.home / '收藏.sqlite3')) as db, db:
            db.executescript("""
                CREATE TABLE cards(id INTEGER PRIMARY KEY, lesson TEXT, source TEXT, a REAL, b REAL,
                    line TEXT, zh TEXT, note TEXT, word TEXT, kana TEXT, base TEXT, pos TEXT, meaning TEXT,
                    sound BLOB, due INTEGER DEFAULT 0, days INTEGER DEFAULT 0, UNIQUE(lesson,a,b,line,word,base));
                CREATE TABLE reviews354(card INTEGER, at INTEGER NOT NULL, grade INTEGER NOT NULL,
                    previous INTEGER NOT NULL, days INTEGER NOT NULL);
                CREATE INDEX history354 ON reviews354(card,at);
                CREATE TABLE ranges361(card INTEGER PRIMARY KEY, anchor TEXT NOT NULL DEFAULT '',
                    memo TEXT NOT NULL DEFAULT '', hard INTEGER NOT NULL DEFAULT 0 CHECK(hard IN (0,1)));
                CREATE TABLE drills361(card INTEGER NOT NULL, day TEXT NOT NULL, PRIMARY KEY(card,day));
            """)
            db.execute("""INSERT INTO cards VALUES(1,?,'',0,3,'こんにちは！','你好','问候',
                         '','','','','',?,?,1)""", (self.folder.name, self.sound, NOW + 43200))
            db.execute("INSERT INTO reviews354 VALUES(1,?,2,0,1)", (NOW,))
            db.execute("INSERT INTO ranges361 VALUES(1,?,'听句尾',1)", (json.dumps([[KEY, 'こんにちは！']]),))
            db.execute("INSERT INTO drills361 VALUES(1,?)", (DAY.isoformat(),))
            db.executemany("""INSERT INTO cards(lesson,word,base,pos,meaning) VALUES('manual',?,?,'名词',?)""",
                           [(word, word, meaning) for word, meaning in zip('駅山海', ('车站', '山', '海'))])
        with closing(sqlite3.connect(self.home / 'today360.sqlite3')) as db, db:
            db.executescript("""
                CREATE TABLE periods(day TEXT,start REAL,end REAL,PRIMARY KEY(day,start));
                CREATE TABLE marks(day TEXT,key TEXT,PRIMARY KEY(day,key));
                CREATE TABLE goals(id INTEGER PRIMARY KEY,value INTEGER);
                PRAGMA user_version=1;
                INSERT INTO goals VALUES(0,15);
            """)
            db.execute("INSERT INTO periods VALUES(?,?,?)", (DAY.isoformat(), NOW - 120, NOW))
            db.execute("INSERT INTO marks VALUES(?,?)", (DAY.isoformat(), 'a' * 64))
        # UsageStore's schema and writer have not changed since 3.6.5.2.
        ai_usage362.UsageStore(self.home).record('单句', '课前练习', 27, at=NOW)
        # Emit the original wire format independently of the current backup writer.
        with zipfile.ZipFile(self.old, 'w', zipfile.ZIP_DEFLATED) as archive:
            archive.writestr('HoshiRadio.txt', b'HoshiRadio-learning-3.5')
            for name in ('收藏.sqlite3', 'today360.sqlite3', 'ai_usage362.sqlite3', '自定义词库.tsv'):
                archive.write(self.home / name, name)
            for path in self.folder.iterdir():
                archive.write(path, path.relative_to(self.home).as_posix())

    def test_legacy_preview_exact_scope_and_restored_material_is_usable(self):
        vocab = self.target / archive35.VOCAB
        vocab.write_bytes(b'current')
        unrelated = self.target / 'lessons' / ('2' * 20) / 'edits.json'
        unrelated.parent.mkdir(parents=True)
        unrelated.write_bytes(b'{}')
        plan = archive35.preview(self.target, self.old)
        with zipfile.ZipFile(self.old) as archive:
            names = set(archive.namelist()) - {'HoshiRadio.txt'}
            self.assertEqual(set(plan.names), names)
            self.assertEqual(plan.size, sum(archive.getinfo(name).file_size for name in names))
        self.assertEqual(plan.replaced, (vocab.name,))
        self.assertEqual(set(plan.added), names - {vocab.name})
        self.assertEqual(vocab.read_bytes(), b'current')
        self.assertFalse((self.target / archive35.DB).exists())
        safety = archive35.restore(self.target, self.old, plan=plan)
        self.assertEqual(unrelated.read_bytes(), b'{}')
        self.assertEqual(vocab.read_bytes(), (self.home / vocab.name).read_bytes())
        with zipfile.ZipFile(safety) as archive:
            self.assertEqual(archive.read(vocab.name), b'current')
        entries, skipped = library.scan(self.target)
        self.assertEqual((len(entries), skipped, entries[0]['position']), (1, 0, 4200))
        folder = entries[0]['folder']
        self.assertEqual(library.read(folder / 'notebook35.json', {})[KEY]['notes']['こんにちは！'], '问候')
        self.assertEqual(library.read(folder / 'questions362.json', {})[KEY][0]['answer'], '亲切')
        self.assertEqual(ai_usage362.UsageStore(self.target).report(NOW)['day_tokens'], 27)
        self.assert_old_state()

    def test_old_cards_only_archive_does_not_invent_missing_history(self):
        with closing(sqlite3.connect(self.home / archive35.DB)) as db, db:
            db.executescript("DROP TABLE ranges361; DROP TABLE drills361; DROP TABLE reviews354;")
        sparse = self.home / 'cards-only.zip'
        with zipfile.ZipFile(sparse, 'w') as archive:
            archive.writestr('HoshiRadio.txt', b'HoshiRadio-learning-3.5')
            archive.write(self.home / archive35.DB, archive35.DB)
        plan = archive35.preview(self.target, sparse)
        self.assertEqual((plan.added, plan.replaced), ((archive35.DB,), ()))
        archive35.restore(self.target, sparse, plan=plan)
        report = today.summary_range(self.target, DAY, DAY)
        self.assertFalse(report.has_activity or report.has_reviews)
        self.assertEqual((report.total.seconds, report.total.attempts, report.total.new), (None, 0, 0))
        self.assertFalse((self.target / archive35.ACTIVITY).exists())
        with closing(sqlite3.connect(self.target / archive35.DB)) as db:
            self.assertEqual(rounds413.load(db), rounds413.Round())
            self.assertEqual(db.execute('SELECT due,days FROM cards WHERE id=1').fetchone(), (NOW + 43200, 1))

    def assert_old_state(self):
        w = SimpleNamespace(study_home=self.target, lesson_dir=self.target / 'lessons' / self.folder.name)
        first = listening423.items(w)[0]
        self.assertEqual((first.text, first.hard, first.grade), ('こんにちは！', True, None))
        self.assertEqual(listening423.audio(w, first), self.sound)
        self.assertEqual(listening423.history(w, first), ())
        with closing(sqlite3.connect(self.target / archive35.DB)) as db:
            self.assertEqual(rounds413.load(db), rounds413.Round())
            self.assertEqual(sentences.details(db, 1)[1:], ('听句尾', 1))
            self.assertEqual(db.execute('SELECT sound,due,days FROM cards WHERE id=1').fetchone(),
                             (self.sound, NOW + 43200, 1))
        total = today.summary_range(self.target, DAY, DAY).total
        self.assertEqual((total.seconds, total.marks, total.reviewed, total.attempts, total.practiced),
                         (120, 1, 1, 1, 1))

    def test_return_to_safety_snapshot_recovers_current_round_and_listening_history(self):
        archive35.restore(self.target, self.old)
        w = SimpleNamespace(study_home=self.target, lesson_dir=self.target / 'lessons' / self.folder.name)
        with closing(sqlite3.connect(self.target / archive35.DB)) as db:
            db.row_factory = sqlite3.Row
            state = rounds413.prepare(db, NOW, daily=3, size=3)
            state = rounds413.remember(db, state, 1)
            review354.grade_card(db, state.ids[0], 2, NOW, round_state=state)
            saved = rounds413.load(db)
            self.assertEqual((saved.completed, saved.kind, len(saved.ids)), (1, 1, 2))
        with patch('listening423.time.time', return_value=NOW):
            first = listening423.items(w)[0]
            listening423.rate(w, first, 0)
            listening423.rate(w, first, 3)
        current = today.summary_range(self.target, DAY, DAY).total
        self.assertEqual((current.attempts, current.new), (2, 1))
        plan = archive35.preview(self.target, self.old)
        self.assertEqual(set(plan.replaced), set(plan.names))
        self.assertFalse(plan.added)
        safety = archive35.restore(self.target, self.old, plan=plan)
        self.assert_old_state()
        archive35.restore(self.target, safety, plan=archive35.preview(self.target, safety))
        with closing(sqlite3.connect(self.target / archive35.DB)) as db:
            self.assertEqual(rounds413.load(db), saved)
        first = listening423.items(w)[0]
        self.assertEqual(listening423.history(w, first), ((NOW, 3), (NOW, 0)))
        self.assertEqual(today.summary_range(self.target, DAY, DAY).total, current)
