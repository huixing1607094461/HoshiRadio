"""Synthetic old collections and local clocks for resumable practice rounds."""
from contextlib import closing
from datetime import datetime
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import review354 as review
import rounds413 as rounds


NOW = int(datetime(2026, 12, 31, 23, 56).timestamp())


class Practice(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / 'fake.db'
        self.db = self.enterContext(closing(sqlite3.connect(self.path)))
        self.db.execute('CREATE TABLE cards(id INTEGER PRIMARY KEY,word,base,pos,days,due)')
        self.shuffle = self.enterContext(patch.object(review, 'shuffle', side_effect=list.sort))

    def add(self, i, word, *, base='', pos='名词', days=0, due=0):
        with self.db:
            self.db.execute('INSERT INTO cards VALUES(?,?,?,?,?,?)', (i, word, base, pos, days, due))

    def answer(self, state, grade=2, now=NOW):
        review.grade_card(self.db, state.ids[0], grade, now, round_state=state)
        return rounds.prepare(self.db, now)

    def test_legacy_and_idle_refresh_never_write(self):
        rounds.validate(self.db)
        self.assertEqual(rounds.prepare(self.db, NOW), rounds.Round())
        self.assertFalse(self.db.execute("SELECT 1 FROM sqlite_master WHERE name='round413'").fetchone())
        self.add(1, '晴れ')
        state = rounds.prepare(self.db, NOW)
        changes = self.db.total_changes
        self.assertEqual(rounds.prepare(self.db, NOW + 1), state)
        self.assertEqual(rounds.remember(self.db, state, 0), state)
        self.assertEqual(self.db.total_changes, changes)
        self.shuffle.assert_called_once()
        self.assertFalse(review.log_exists(self.db))

    def test_limits_validate_before_writing_and_preserve_scheduled_cards(self):
        self.add(1, '駅')
        original = rounds.prepare(self.db, NOW, size=999, daily=999)
        for setting in (dict(daily=True), dict(daily=-1), dict(daily=1000), dict(size=1.5),
                        dict(size=0), dict(size=1000), dict(next_round=True)):
            with self.subTest(setting=setting), self.assertRaises(ValueError):
                rounds.prepare(self.db, NOW, expected=original, **setting)
        self.assertEqual(rounds.prepare(self.db, NOW), original)
        state = rounds.prepare(self.db, NOW, daily=0, size=1, expected=original)
        self.assertEqual((state.ids, state.blocked), ((), 1))
        self.assertEqual(self.db.execute('SELECT days,due FROM cards').fetchone(), (0, 0))

    def test_reserve_by_lemma_without_limiting_sentences_or_grammar(self):
        self.add(1, '食べた', base='食べる', pos='动词')
        self.add(2, '食べる', pos='动词')
        self.add(3, '雨')
        self.add(4, '風')
        self.add(5, '')
        self.add(6, 'そうだ', pos='语法')
        self.add(7, '駅', days=2)
        state = rounds.prepare(self.db, NOW, daily=1)
        self.assertEqual(state.ids, (1, 2, 5, 6, 7))
        self.assertEqual((state.new, state.due, state.retry, state.blocked), (4, 1, 0, 2))
        state = self.answer(state, 0)
        self.assertEqual((state.learned, state.ids), (1, (2, 5, 6, 7)))
        for i in (2, 5, 6, 7):
            self.assertEqual(state.current, 'due' if i == 7 else 'new')
            state = self.answer(state)
            self.assertEqual(state.learned, 1)
        self.assertEqual((state.ids, state.current, state.blocked), ((), '', 2))

    def test_history_sorted_by_time_then_rowid_ignores_old_and_deleted_cards(self):
        self.add(1, '雨')
        self.add(2, '海', days=4)
        self.add(3, '花')
        review.grade_card(self.db, 1, 0, NOW)
        review.grade_card(self.db, 1, 0, NOW - 86400)
        review.grade_card(self.db, 2, 0, NOW)
        review.grade_card(self.db, 2, 2, NOW)
        review.grade_card(self.db, 3, 0, NOW)
        self.assertEqual(rounds.prepare(self.db, NOW).learned, 1)
        review.remove_card(self.db, 3)
        self.assertEqual(rounds.prepare(self.db, NOW).learned, 0)

    def test_manual_practice_counts_but_does_not_consume_a_round_slot(self):
        self.add(1, '朝', due=NOW - 1)
        self.add(2, '夜')
        state = rounds.prepare(self.db, NOW, daily=0)
        self.assertEqual((state.blocked, state.retry), (2, 0))
        review.grade_card(self.db, 1, 1, NOW)
        state = rounds.prepare(self.db, NOW, daily=1)
        self.assertEqual((state.ids, state.completed, state.learned), ((), 0, 1))
        self.assertEqual((state.future, state.short), (NOW + 1800, True))
        state = rounds.prepare(self.db, NOW, daily=2)
        self.assertEqual(state.ids, (2,))
        review.grade_card(self.db, 2, 2, NOW)
        state = rounds.prepare(self.db, NOW + 1800, daily=0)
        # The second card's ordinary one-day interval ended at local midnight.
        self.assertEqual((state.ids, state.current, state.completed), ((1, 2), 'retry', 0))
        self.assertEqual((state.due, state.retry, state.new), (1, 1, 0))

    def test_midnight_releases_quota_and_ten_minute_retry_joins_the_tail(self):
        self.add(1, '空', due=NOW)
        self.add(2, '雨')
        self.add(3, '波', due=NOW + 100)
        state = rounds.prepare(self.db, NOW, daily=1)
        self.assertEqual((state.current, state.short), ('new', False))
        state = self.answer(state, 0)
        self.assertEqual((state.ids, state.learned, state.blocked), ((), 1, 1))
        state = rounds.prepare(self.db, NOW + 240)
        self.assertEqual((state.ids, state.learned, state.completed), ((2,), 0, 1))
        self.assertEqual((state.future, state.short), (NOW + 600, True))
        state = rounds.prepare(self.db, NOW + 600)
        self.assertEqual((state.ids, state.retry), ((2, 1), 1))
        state = self.answer(state, now=NOW + 600)
        self.assertEqual((state.current, state.learned), ('retry', 1))
        state = self.answer(state, now=NOW + 600)
        self.assertEqual((state.completed, state.learned, state.blocked), (3, 1, 1))

    def test_newly_due_cards_do_not_reorder_or_extend_a_finished_round(self):
        for i, word in enumerate('火水木金土', 1):
            self.add(i, word, due=NOW + 1 if i == 1 else NOW)
        state = rounds.prepare(self.db, NOW, size=3)
        self.assertEqual(state.ids, (2, 3, 4))
        state = rounds.prepare(self.db, NOW + 1, size=4)
        self.assertEqual(state.ids, (2, 3, 4, 1))
        state = self.answer(self.answer(state, now=NOW + 1), now=NOW + 1)
        state = rounds.prepare(self.db, NOW + 1, size=1, expected=state)
        self.assertEqual((state.completed, state.ids, state.waiting), (2, (), 3))
        self.assertTrue(state.full)
        self.assertEqual(rounds.prepare(self.db, NOW + 1), state)
        state = rounds.prepare(self.db, NOW + 1, size=3)
        self.assertEqual((state.completed, state.ids), (2, (1,)))
        state = self.answer(state, now=NOW + 1)
        self.assertTrue(state.full)
        self.assertEqual(rounds.prepare(self.db, NOW + 1).ids, ())
        state = rounds.prepare(self.db, NOW + 1, next_round=True, expected=state)
        self.assertEqual((state.completed, state.ids, state.learned), (0, (4, 5), 3))

    def test_resume_mixed_only_after_a_grade_and_drop_it_if_the_head_changes(self):
        for i, word in enumerate('山川海', 1):
            self.add(i, word)
        state = rounds.prepare(self.db, NOW)
        state = rounds.remember(self.db, state, review.MIXED, 5)
        with closing(sqlite3.connect(self.path)) as other:
            self.assertEqual(rounds.prepare(other, NOW).kind, 0)
            state = self.answer(state)
            self.assertEqual((state.kind, state.mixed), (review.MIXED, 0))
            state = rounds.remember(self.db, state, review.MIXED, 3)
            self.assertEqual(rounds.prepare(other, NOW), state)
            changes = other.total_changes
            self.assertEqual(rounds.remember(other, state, review.MIXED, 3), state)
            self.assertEqual(other.total_changes, changes)
            with other:
                other.execute('UPDATE cards SET due=? WHERE id=2', (NOW + 60,))
            changed = rounds.prepare(other, NOW)
            self.assertEqual((changed.ids, changed.kind, changed.mixed), ((3,), review.MIXED, 0))
            with self.assertRaises(ValueError):
                rounds.remember(self.db, state, 1)

    def test_stale_grade_wrong_head_and_reused_id_do_not_write_history(self):
        self.add(1, '駅')
        self.add(2, '花')
        old = rounds.prepare(self.db, NOW)
        with self.assertRaises(ValueError):
            review.grade_card(self.db, 2, 0, NOW, round_state=old)
        review.remove_card(self.db, 1)
        self.add(1, '海')
        current = rounds.prepare(self.db, NOW)
        self.assertEqual(current.ids, (2, 1))
        with self.assertRaises(ValueError):
            rounds.prepare(self.db, NOW, expected=old, size=10)
        state = self.answer(current)
        self.assertEqual(state.ids, (1,))
        for stale in (old, current):
            with self.assertRaises(ValueError):
                self.answer(stale)
        self.assertEqual(rounds.prepare(self.db, NOW), state)
        self.assertEqual(self.db.execute('SELECT card FROM reviews354').fetchall(), [(2,)])

    def test_failed_grade_rolls_back_round_history_and_schedule_together(self):
        self.add(1, '魚')
        state = rounds.prepare(self.db, NOW)
        self.db.execute("""CREATE TRIGGER fail BEFORE UPDATE ON cards
                           BEGIN SELECT RAISE(ABORT,'blocked'); END""")
        with self.assertRaises(sqlite3.Error):
            self.answer(state)
        self.assertEqual(rounds.prepare(self.db, NOW), state)
        self.assertFalse(review.log_exists(self.db))
        self.assertEqual(self.db.execute('SELECT days,due FROM cards').fetchone(), (0, 0))

    def test_restore_rejects_corrupt_progress_without_echoing_it(self):
        self.add(1, '雪')
        rounds.prepare(self.db, NOW)
        rounds.validate(self.db)
        raw, = self.db.execute('SELECT state FROM round413').fetchone()
        invalid = ['broken', '{}', raw.replace('{', '{"size":1,'), '[]']
        for changes in (dict(daily=True), dict(ids=[1, 1]), dict(ids=[2]), dict(ids=[False]),
                        dict(ids=['1']), dict(ids=[0]), dict(ids=1), dict(completed=-1),
                        dict(completed=20), dict(kind=7), dict(mixed=1), dict(extra='broken')):
            invalid.append(json.dumps({**json.loads(raw), **changes}))
        for value in invalid:
            self.db.execute('UPDATE round413 SET state=?', (value,))
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, '^学习轮次数据无效$'):
                rounds.validate(self.db)
        self.db.execute('DELETE FROM round413')
        rounds.validate(self.db)
        self.db.execute('ALTER TABLE round413 ADD COLUMN unexpected TEXT')
        with self.assertRaises(ValueError):
            rounds.validate(self.db)
