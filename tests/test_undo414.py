"""Single-step undo in synthetic collection files, with real local SQLite transactions."""
from contextlib import closing
from dataclasses import replace
from datetime import datetime
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import review354 as review
import rounds413 as rounds
import sentences
import today


NOW = int(datetime(2027, 1, 1, 12).timestamp())


class Undo(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / 'fake.db'
        self.db = self.enterContext(closing(sqlite3.connect(self.path)))
        self.db.row_factory = sqlite3.Row
        self.db.execute('CREATE TABLE cards(id INTEGER PRIMARY KEY,word,base,pos,days,due)')
        self.enterContext(patch.object(review, 'shuffle', side_effect=list.sort))

    def add(self, i, word, *, base='', days=0, due=0):
        with self.db:
            self.db.execute("INSERT INTO cards VALUES(?,?,?,'名词',?,?)", (i, word, base, days, due))

    def snapshot(self):
        def rows(table):
            return [tuple(row) for row in self.db.execute(f'SELECT rowid,* FROM {table} ORDER BY rowid')]

        return (rows('cards'), rows('reviews354') if review.log_exists(self.db) else [],
                rows('drills361') if sentences.exists(self.db) else [],
                replace(rounds.load(self.db), revision=0), today.cards(self.path, NOW))

    def reject(self, receipt):
        before = self.snapshot()
        self.assertFalse(review.can_undo(self.db, receipt))
        with self.assertRaises(ValueError):
            review.undo_grade(self.db, receipt)
        self.assertEqual(self.snapshot(), before)

    def test_new_card_first_round_and_regrading_survive_reopen(self):
        self.add(1, '雨')
        self.add(2, '海')
        state = rounds.prepare(self.db, NOW, size=1, daily=1)
        before = self.snapshot()
        state = rounds.remember(self.db, state, review.MIXED, 3)
        delay, receipt = review.grade_with_undo(self.db, 1, 0, NOW, round_state=state)
        self.assertEqual((delay, receipt.card, receipt.round_state), ('10 分钟', 1, state))
        full = rounds.prepare(self.db, NOW, undo=receipt)
        self.assertTrue(full.full)
        self.assertEqual((full.completed, full.learned, full.blocked), (1, 1, 1))
        review.undo_grade(self.db, receipt)
        self.assertEqual(self.snapshot(), before)
        self.reject(receipt)
        with closing(sqlite3.connect(self.path)) as other:
            current = rounds.prepare(other, NOW)
            self.assertEqual((current.ids, current.kind, current.completed), ((1,), 0, 0))
            with self.assertRaises(ValueError):
                review.grade_card(other, 1, 2, NOW, round_state=state)
            review.grade_card(other, 1, 2, NOW, round_state=current)
        self.assertEqual(len(review.history(self.db, 1)), 1)
        self.assertEqual(rounds.load(self.db).completed, 1)
        self.assertEqual(today.cards(self.path, NOW)['new'], 1)

    def test_mixed_due_card_restores_exact_queue_despite_automatic_refill(self):
        self.add(1, '空')
        self.add(2, '朝', days=8, due=NOW - 100)
        self.add(3, '海')
        self.add(4, '雪', due=NOW + 1)
        start = rounds.prepare(self.db, NOW)
        review.grade_card(self.db, 1, 2, NOW, round_state=start)
        state = rounds.remember(self.db, rounds.prepare(self.db, NOW), review.MIXED, 5)
        before = self.snapshot()
        _, receipt = review.grade_with_undo(self.db, 2, 1, NOW, round_state=state)
        after = rounds.prepare(self.db, NOW + 1, undo=receipt)
        self.assertEqual(after.ids, (3, 4))
        rounds.remember(self.db, after, review.MIXED, 2, undo=receipt)
        self.assertTrue(review.can_undo(self.db, receipt))
        review.undo_grade(self.db, receipt)
        self.assertEqual(self.snapshot(), before)
        restored = rounds.prepare(self.db, NOW + 1)
        self.assertEqual((restored.ids, restored.mixed, restored.completed), ((2, 3, 4), 5, 1))

    def test_short_retry_and_manual_grade_for_another_example_share_one_lemma(self):
        self.add(1, '食べた', base='食べる')
        self.add(2, '食べる', due=NOW + 86400)
        review.grade_card(self.db, 1, 0, NOW - 600)
        state = rounds.prepare(self.db, NOW, daily=0)
        self.assertEqual((state.current, state.learned), ('retry', 1))
        before = self.snapshot()
        _, retry = review.grade_with_undo(self.db, 1, 3, NOW, round_state=state)
        review.undo_grade(self.db, retry)
        self.assertEqual(self.snapshot(), before)
        _, manual = review.grade_with_undo(self.db, 2, 1, NOW)
        self.assertIsNone(manual.round_state)
        self.assertEqual(today.cards(self.path, NOW)['new'], 1)
        review.undo_grade(self.db, manual)
        self.assertEqual(self.snapshot(), before)

    def test_manual_grade_returns_queued_card_and_does_not_erase_prior_manual_grade(self):
        self.add(1, '川')
        self.add(2, '山')
        rounds.prepare(self.db, NOW)
        _, prior = review.grade_with_undo(self.db, 1, 2, NOW)
        before = self.snapshot()
        _, last = review.grade_with_undo(self.db, 2, 2, NOW)
        self.assertEqual(rounds.load(self.db).ids, ())
        self.reject(prior)
        review.undo_grade(self.db, last)
        self.assertEqual(self.snapshot(), before)
        self.reject(prior)

    def test_same_second_and_same_card_only_last_insert_is_undone(self):
        self.add(1, '歌')
        _, first = review.grade_with_undo(self.db, 1, 0, NOW)
        before = self.snapshot()
        _, second = review.grade_with_undo(self.db, 1, 0, NOW)
        self.reject(first)
        review.undo_grade(self.db, second)
        self.assertEqual(self.snapshot(), before)
        self.reject(first)
        self.assertFalse(self.db.execute("SELECT 1 FROM sqlite_master WHERE name='round413'").fetchone())

    def test_drill_marker_is_removed_only_if_inserted_by_this_grade(self):
        self.add(1, '')
        with self.db:
            sentences.change(self.db, 1, memo='test', toggle=True)
        before = self.snapshot()
        _, first = review.grade_with_undo(self.db, 1, 0, NOW)
        self.assertEqual(today.cards(self.path, NOW)['practiced'], 1)
        review.undo_grade(self.db, first)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(sentences.details(self.db, 1), ('', 'test', 1))
        review.grade_card(self.db, 1, 0, NOW)
        before = self.snapshot()
        _, next_grade = review.grade_with_undo(self.db, 1, 1, NOW)
        review.undo_grade(self.db, next_grade)
        self.assertEqual(self.snapshot(), before)

    def test_other_connection_and_deleted_reused_card_are_rejected(self):
        self.add(1, '花')
        _, receipt = review.grade_with_undo(self.db, 1, 2, NOW)
        with closing(sqlite3.connect(self.path)) as other:
            self.assertFalse(review.can_undo(other, receipt))
            with self.assertRaises(ValueError):
                review.undo_grade(other, receipt)
            self.assertTrue(review.can_undo(self.db, receipt))
            with other:
                other.execute('UPDATE cards SET due=due+1 WHERE id=1')
            with other:
                other.execute('UPDATE cards SET due=due-1 WHERE id=1')
        self.reject(receipt)
        _, receipt = review.grade_with_undo(self.db, 1, 0, NOW)
        review.remove_card(self.db, 1)
        self.add(1, '草', due=NOW + 600)
        self.reject(receipt)

    def test_settings_or_starting_a_new_round_expire_the_receipt(self):
        self.add(1, '春')
        self.add(2, '夏')
        state = rounds.prepare(self.db, NOW, size=1)
        _, receipt = review.grade_with_undo(self.db, 1, 2, NOW, round_state=state)
        state = rounds.prepare(self.db, NOW, next_round=True, undo=receipt)
        self.reject(receipt)
        _, receipt = review.grade_with_undo(self.db, 2, 2, NOW, round_state=state)
        rounds.prepare(self.db, NOW, size=4, undo=receipt)
        self.reject(receipt)
        self.assertFalse(review.can_undo(self.db, None))

    def test_refill_cannot_revive_a_receipt_after_another_window_writes(self):
        self.add(1, '夏')
        self.add(2, '冬', due=NOW + 1)
        state = rounds.prepare(self.db, NOW)
        _, receipt = review.grade_with_undo(self.db, 1, 2, NOW, round_state=state)
        with closing(sqlite3.connect(self.path)) as other, other:
            other.execute("UPDATE cards SET word='春' WHERE id=2")
        after = rounds.prepare(self.db, NOW + 1, undo=receipt)
        self.assertEqual(after.ids, (2,))
        rounds.remember(self.db, after, 1, undo=receipt)
        self.reject(receipt)

    def test_midnight_refill_does_not_move_yesterdays_drill_into_today(self):
        late = int(datetime(2026, 12, 31, 23, 59).timestamp())
        self.add(1, '')
        with self.db:
            sentences.change(self.db, 1, toggle=True)
        state = rounds.prepare(self.db, late)
        before = self.snapshot()
        _, receipt = review.grade_with_undo(self.db, 1, 2, late, round_state=state)
        after = rounds.prepare(self.db, late + 60, undo=receipt)
        self.assertEqual((after.ids, after.current), ((1,), 'due'))
        self.assertEqual(today.cards(self.path, late)['practiced'], 1)
        review.undo_grade(self.db, receipt)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(today.cards(self.path, late)['practiced'], 0)

    def test_failure_during_undo_does_not_partially_restore_any_table(self):
        self.add(1, '')
        with self.db:
            sentences.change(self.db, 1, toggle=True)
        state = rounds.prepare(self.db, NOW)
        _, receipt = review.grade_with_undo(self.db, 1, 2, NOW, round_state=state)
        self.db.execute("""CREATE TRIGGER reject BEFORE UPDATE ON round413
                           BEGIN SELECT RAISE(ABORT,'blocked'); END""")
        after = self.snapshot()
        with self.assertRaises(sqlite3.Error):
            review.undo_grade(self.db, receipt)
        self.assertEqual(self.snapshot(), after)
