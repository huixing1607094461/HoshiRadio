"""Daily, range and desktop counts in temporary learning libraries."""
from contextlib import closing
from datetime import date, timedelta
from functools import partial
import sqlite3
import sys
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import test_library as library
import test_playlist424 as clips
import listening423
import review354 as review
import rounds413
import sentences
import today


DAY = timedelta(days=1)


def logged(home, start, seconds, *marks):
    now = start
    activity = today.Activity(home, lambda: now)
    for folder, key in marks:
        activity.mark(folder, key)
    activity.tick(playing=True)
    while seconds > 0:
        step = min(20, seconds)
        now += step
        seconds -= step
        activity.tick()
    activity.flush()


def counts(totals):
    return totals.new, totals.reviewed, totals.attempts


class Statistics(library.Fixtures):
    def setUp(self):
        super().setUp()
        self.day = date(2024, 3, 1)
        self.at = int(today.midnight(self.day))
        self.path = self.home/'收藏.sqlite3'

    def cards(self):
        db = self.enterContext(closing(sqlite3.connect(self.path)))
        with db:
            db.execute('CREATE TABLE cards(id INTEGER PRIMARY KEY,word,base,pos,days,due DEFAULT 0)')
            db.executemany('INSERT INTO cards VALUES(?,?,?,?,?,0)', [
                (1, '食べて', '食べる', '动词', 0), (2, '食べた', '食べる', '动词', 0),
                (3, '', '', '', 0), (4, '買い物', '', '语块', 0), (5, 'てもいい', '', '语法', 0),
                (6, 'ただいま', '', '表达', 0), (7, '朝', '朝', '名词', 8), (8, '朝', '朝', '名词', 0)])
        return db

    def one(self):
        report = today.summary_range(self.home, self.day, self.day)
        self.assertEqual(report.total, report.days[self.day])
        return report.total

    def test_same_second_repeat_then_undo_keeps_both_cards_and_one_new_lemma(self):
        db = self.cards()
        logged(self.home, self.at, 7.5)
        for card in (1, 2):
            review.grade_card(db, card, 2, self.at)
        _, receipt = review.grade_with_undo(db, 1, 1, self.at)
        self.assertEqual(counts(self.one()), (1, 2, 3))
        review.undo_grade(db, receipt)
        totals = self.one()
        self.assertEqual((counts(totals), totals.seconds), ((1, 2, 2), 7.5))
        home = today.cards(self.path, self.at)
        self.assertEqual(counts(totals), (home['new'], home['reviewed'], home['attempts']))
        self.assertEqual(rounds413.prepare(db, self.at).learned, totals.new)

    def test_full_history_first_grade_precedes_date_filter_and_excludes_nonwords(self):
        db = self.cards()
        review.grade_card(db, 1, 0, self.at-1)
        for card in (2, 3, 4, 5, 6, 7, 8):
            review.grade_card(db, card, 2, self.at)
        self.assertEqual(counts(self.one()), (0, 7, 7))
        report = today.summary_range(self.home, self.day-DAY, self.day)
        self.assertEqual(counts(report.days[self.day-DAY]), (1, 1, 1))
        self.assertEqual(counts(report.total), (1, 8, 8))
        self.assertIsNone(report.total.seconds)

    def test_reused_card_number_does_not_recover_the_deleted_cards_history(self):
        db = self.cards()
        review.grade_card(db, 1, 0, self.at)
        review.remove_card(db, 1)
        with db:
            db.execute("INSERT INTO cards VALUES(1,'川','川','名词',0,0)")
        self.assertEqual(counts(self.one()), (0, 0, 1))
        review.grade_card(db, 1, 2, self.at)
        self.assertEqual(counts(self.one()), (1, 1, 2))

    def test_midnight_overlap_range_deduplication_and_streak_before_start(self):
        db = self.cards()
        mark = self.folder, 'same-key'
        other = self.folder.with_name('2'*20), 'same-key'
        logged(self.home, self.at-5, 13, mark, mark)
        logged(self.home, self.at, 10, mark, other)
        for at in (self.at-1, self.at, int(today.midnight(self.day+DAY))):
            review.grade_card(db, 1, 2, at)
        report = today.summary_range(self.home, self.day-DAY, self.day+DAY)
        self.assertEqual(set(report.days), {self.day-DAY, self.day, self.day+DAY})
        self.assertEqual([(report.days[d].seconds, report.days[d].marks) for d in sorted(report.days)],
                         [(5, 1), (10, 2), (None, 0)])
        self.assertEqual((report.total.seconds, report.total.marks), (15, 2))
        self.assertEqual(counts(report.total), (1, 1, 3))
        end = self.day+DAY
        self.assertEqual(today.summary_range(self.home, end, end).streak, 3)
        self.assertEqual(today.summary_range(self.home, end, end+DAY).streak, 0)

    def test_overlap_in_saved_periods_is_counted_once_without_rewriting_the_ledger(self):
        path = self.home/today.FILE
        periods = [(1, 8), (2, 4), (6, 9), (9, 11), (15, 18)]
        with closing(sqlite3.connect(path)) as db, db:
            today.ensure_schema(db)
            db.executemany('INSERT INTO periods VALUES(?,?,?)',
                           [(self.day.isoformat(), self.at+a, self.at+b) for a, b in periods])
        before = path.read_bytes()
        covered = {s for a, b in periods for s in range(a, b)}
        self.assertEqual(self.one().seconds, len(covered))
        self.assertEqual(today.Activity(self.home).summary(self.day)[0], {self.day: len(covered)})
        self.assertEqual(path.read_bytes(), before)
        with closing(sqlite3.connect(path)) as db, self.assertRaises(ValueError):
            today.validate_activity(db)

    def test_undo_only_grade_removes_streak_but_keeps_the_empty_review_table(self):
        db = self.cards()
        _, receipt = review.grade_with_undo(db, 1, 0, self.at)
        self.assertEqual(today.summary_range(self.home, self.day, self.day).streak, 1)
        review.undo_grade(db, receipt)
        report = today.summary_range(self.home, self.day, self.day)
        self.assertTrue(report.has_reviews)
        self.assertFalse(report.has_activity)
        self.assertEqual((report.streak, counts(report.total)), (0, (0, 0, 0)))

    def test_sentence_practice_deduplicates_low_ratings_and_manual_marks(self):
        db = self.cards()
        review.grade_card(db, 3, 0, self.at-1)
        _, receipt = review.grade_with_undo(db, 3, 2, self.at)
        self.assertEqual(self.one().practiced, 1)
        review.undo_grade(db, receipt)
        self.assertEqual(self.one().practiced, 0)
        with db:
            sentences.change(db, 3, toggle=True)
        for at in (self.at, self.at, int(today.midnight(self.day+DAY))):
            review.grade_card(db, 3, 2, at)
        report = today.summary_range(self.home, self.day, self.day+DAY)
        self.assertEqual([day.practiced for day in report.days.values()], [1, 1])
        self.assertEqual((report.total.practiced, counts(report.total)), (1, (0, 1, 3)))

    def test_empty_legacy_and_self_rating_only_libraries_do_not_invent_duration_or_grades(self):
        empty = today.summary_range(self.home, self.day, self.day+DAY)
        self.assertFalse(empty.has_activity or empty.has_reviews)
        self.assertEqual(len(empty.days), 2)
        self.assertFalse(self.path.exists() or (self.home/today.FILE).exists())
        self.cards()
        w = SimpleNamespace(lesson_dir=self.folder, study_home=self.home)
        with patch('listening423.time.time', return_value=self.at):
            listening423.rate(w, listening423.items(w)[0], 3)
        logged(self.home, self.at, 0, (self.folder, 'key'))
        report = today.summary_range(self.home, self.day, self.day)
        self.assertTrue(report.has_activity)
        self.assertFalse(report.has_reviews)
        self.assertEqual((report.total.seconds, report.total.marks, report.streak), (None, 1, 0))
        self.assertEqual(counts(report.total), (0, 0, 0))

    def test_invalid_dates_foreign_database_and_damaged_activity_are_rejected_read_only(self):
        self.cards()
        with self.assertRaises(ValueError):
            today.summary_range(self.home, self.day, self.day-DAY)
        other = self.home/'other'
        other.mkdir()
        with self.assertRaises(ValueError):
            today.summary_range(other, self.day, self.day, db_path=self.path)
        logged(self.home, self.at, 8)
        activity = self.home/today.FILE
        with closing(sqlite3.connect(activity)) as db, db:
            db.execute('UPDATE periods SET end=start-1')
        before = [p.read_bytes() for p in (self.path, activity)]
        with self.assertRaises(ValueError):
            self.one()
        self.assertEqual(before, [p.read_bytes() for p in (self.path, activity)])


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class Dashboard(library.Fixtures):
    wait_for = library.Interface.wait_for

    def setUp(self):
        super().setUp()
        import test_profiles365 as profiles
        from Hasu import QApplication
        self.app = QApplication.instance() or QApplication([])
        self.enterContext(patch('workspace35.HOME', self.home))
        self.enterContext(patch('Hasu.HOME', self.home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.home/'fake.dpapi'))
        self.enterContext(patch('profiles365.protect', side_effect=profiles.fake_protect))
        self.enterContext(patch('auth365.HTTPSConnection', side_effect=AssertionError('offline test')))
        service = Mock(spec=profiles.AuthService, host=profiles.HOST)
        service.logout.return_value = None
        self.enterContext(patch.object(profiles.AuthService, 'load', return_value=service))
        self.addCleanup(clips.Playlist.check_callbacks, self, self.enterContext(patch('sys.excepthook')))
        self.w = profiles.Handoff.launch(self)
        self.day = date.today()

    def open_stats(self):
        page = self.w.today
        self.assertTrue(page.stats_btn.isVisible() and page.stats_btn.isEnabled())
        page.stats_btn.click()
        d = page.stats_dialog
        self.assertTrue(d and d.isVisible())
        self.assertEqual(d.day.date().toPython(), self.day)
        return d

    def values(self, d):
        return tuple(''.join(v.text().split()) for v in d.values)

    def test_grade_and_undo_in_review_then_check_home_and_stats(self):
        from test_round_ui import RoundWindow
        w = self.w
        for form in ('食べて', '食べた'):
            w.save_card('manual', '', 0, 0, form+'。', '', '', b'', (form, '', '食べる', '动词', '吃'))
        p = RoundWindow.study(self)
        RoundWindow.rate(self)
        RoundWindow.rate(self)
        p.choose_mode(0)
        RoundWindow.rate(self)
        self.assertEqual(counts(today.summary_range(self.home, self.day, self.day).total), (1, 2, 3))
        p.undo_button.click()
        w.nav['home'].click()
        self.assertEqual((w.today.values[1:3], w.today.info['attempts']), ((1, 2), 2))
        d = self.open_stats()
        self.assertEqual(self.values(d)[2:], ('2张', '2次', '1词'))
        d.reject()
        self.assertIsNone(w.today.stats_dialog)

    def test_pending_mark_is_saved_and_date_controls_read_each_day(self):
        yesterday = self.day-DAY
        logged(self.home, today.midnight(yesterday)+120, 65, (self.folder, 'old'))
        self.w.today.activity.mark(self.folder, 'new')
        d = self.open_stats()
        self.assertEqual(self.values(d)[1], '1句')
        self.assertFalse(d.next_day.isEnabled() or d.today_btn.isEnabled())
        d.previous.click()
        self.assertEqual(d.day.date().toPython(), yesterday)
        self.assertEqual(self.values(d), ('01:05', '1句', '0张', '0次', '0词'))
        d.day.setDate(d.day.date().addDays(-1))
        self.assertEqual(self.values(d), ('—', '0句', '0张', '0次', '0词'))
        d.next_day.click()
        self.assertEqual(self.values(d)[0], '01:05')
        d.today_btn.click()
        self.assertEqual(d.day.date().toPython(), self.day)
        d.reject()

    def test_locked_review_database_clears_all_values_and_refresh_recovers(self):
        w = self.w
        w.save_card('manual', '', 0, 0, '晴れ。', '', '', b'')
        with closing(w.connect_cards()) as db:
            review.grade_card(db, 1, 2, int(time.time()))
            d = self.open_stats()
            self.assertEqual(self.values(d), ('—', '0句', '1张', '1次', '0词'))
            db.execute('BEGIN EXCLUSIVE')
            try:
                d.refresh_btn.click()
                self.assertEqual(self.values(d), ('—',)*5)
                self.assertIn('无法读取', d.message.text())
                self.assertNotIn(str(self.home), d.message.text())
            finally:
                db.rollback()
        d.refresh_btn.click()
        self.assertEqual(self.values(d)[2:4], ('1张', '1次'))
        d.reject()

    def test_open_dialog_follows_today_across_midnight_but_keeps_a_chosen_past_day(self):
        from PySide6.QtCore import QDate
        d = self.open_stats()
        selected = d.day.date()
        with patch('stats_ui.QDate', wraps=QDate) as clock:
            clock.currentDate.return_value = selected.addDays(1)
            d.check_date()
            self.assertEqual(d.day.date(), selected.addDays(1))
            d.previous.click()
            clock.currentDate.return_value = selected.addDays(2)
            d.check_date()
            self.assertEqual(d.day.date(), selected)
            self.assertEqual(d.day.maximumDate(), selected.addDays(2))
        d.reject()

    def test_new_account_does_not_show_the_previous_library(self):
        import test_profiles365 as profiles
        self.w.today.activity.mark(self.folder, 'guest')
        guest = self.open_stats()
        self.assertEqual(self.values(guest)[1], '1句')
        guest.reject()
        self.w.switch('account')
        self.follow_switch = partial(profiles.Handoff.follow_switch, self)
        self.page = self.w.account_page
        profiles.Handoff.enter(self, profiles.session())
        self.w.switch('home')
        own = self.open_stats()
        self.assertEqual(self.values(own), ('—', '0句', '0张', '0次', '0词'))
        self.assertIn('暂无学习记录', own.message.text())
        own.reject()
