"""Calendar weeks, distinct totals and navigation in isolated learning libraries."""
from datetime import date, timedelta
import sys
from threading import Event, current_thread
import unittest
from unittest.mock import patch

import test_library as library
import test_playlist424 as clips
import test_stats440 as daily
import test_stats442 as previous
import review354 as review
import today
import weekly443 as weekly


DAY = timedelta(days=1)
MONDAY = date(2024, 12, 30)
WEDNESDAY = date(2025, 1, 1)
SUNDAY = date(2025, 1, 5)


def midnight(day):
    return int(today.midnight(day))


class Weeks(previous.Samples):
    def test_current_week_ends_today_and_completed_week_includes_the_sunday_after_selection(self):
        leap = date(2024, 2, 29)
        for selected, now, start, end in (
                (MONDAY, MONDAY, MONDAY, MONDAY),
                (MONDAY, WEDNESDAY, MONDAY, WEDNESDAY),
                (WEDNESDAY, SUNDAY, MONDAY, SUNDAY),
                (WEDNESDAY, SUNDAY+DAY, MONDAY, SUNDAY),
                (leap, WEDNESDAY, date(2024, 2, 26), date(2024, 3, 3))):
            with self.subTest(selected=selected, now=now):
                report = weekly.summary(self.home, selected, now)
                self.assertEqual((report.start, report.end, report.today), (start, end, now))
                days = [start+i*DAY for i in range((end-start).days+1)]
                self.assertEqual(list(report.activity.days), days)
                self.assertEqual(list(report.trends.days), days)
                self.assertTrue(report.empty)
        self.assertFalse((self.home/today.FILE).exists())

    def test_week_edges_and_cross_day_deduplication_are_independent_of_day_totals(self):
        start, stop = midnight(MONDAY), midnight(SUNDAY+DAY)
        mark = self.folder, 'same'
        daily.logged(self.home, start-5, 12, mark)
        daily.logged(self.home, start, 7, mark)
        daily.logged(self.home, stop-10, 15, mark, (self.second, 'same'))
        for card, at in ((self.line, start-1), (self.first, start), (self.first, stop-2),
                         (self.other, stop-1), (self.line, stop)):
            review.grade_card(self.db, card, 1, at)
        files = self.db_path, self.home/today.FILE
        before = [p.read_bytes() for p in files]
        report = weekly.summary(self.home, WEDNESDAY, SUNDAY+DAY)
        activity, trends = report.activity, report.trends
        self.assertEqual((activity.total.seconds, activity.total.marks, report.active_days), (17, 2, 2))
        self.assertEqual(daily.counts(activity.total), (1, 2, 3))
        self.assertEqual(sum(d.reviewed for d in activity.days.values()), 3)
        self.assertEqual(sum(d.marks for d in activity.days.values()), 3)
        self.assertEqual((trends.total.low_words, trends.total.low_sentences), (1, 0))
        self.assertEqual(sum(d.low_words for d in trends.days.values()), 2)
        word, = trends.words
        self.assertIs(report.target, word)
        self.assertEqual((word.card, word.difficult), (self.other, True))
        self.assertEqual(before, [p.read_bytes() for p in files])

    def test_current_week_excludes_future_grades_and_respects_earlier_lemma_history_and_undo(self):
        review.grade_card(self.db, self.first, 2, midnight(MONDAY)-1)
        _, receipt = review.grade_with_undo(self.db, self.other, 1, midnight(WEDNESDAY))
        current = weekly.summary(self.home, MONDAY, WEDNESDAY)
        self.assertEqual(daily.counts(current.activity.total), (0, 1, 1))
        self.assertEqual(current.active_days, 1)
        self.assertIsNone(current.activity.total.seconds)
        review.undo_grade(self.db, receipt)
        review.grade_card(self.db, self.line, 0, midnight(WEDNESDAY+DAY))
        self.rate(self.second, 1, at=midnight(WEDNESDAY+DAY))
        current = weekly.summary(self.home, MONDAY, WEDNESDAY)
        self.assertTrue(current.empty)
        self.assertFalse(current.trends.sentences or current.target)

    def test_self_ratings_only_use_the_last_in_week_per_sentence_and_do_not_invent_study_time(self):
        self.rate(self.folder, 0, at=midnight(MONDAY))
        self.rate(self.folder, 1, 3, at=midnight(SUNDAY))
        self.rate(self.second, 1, at=midnight(SUNDAY))
        self.rate(self.second, 3, at=midnight(SUNDAY+DAY))
        report = weekly.summary(self.home, MONDAY, SUNDAY+DAY)
        self.assertFalse(report.empty)
        self.assertEqual(report.active_days, 0)
        self.assertIsNone(report.activity.total.seconds)
        self.assertFalse(report.activity.has_reviews)
        counts = report.trends.total
        self.assertEqual((counts.understood, counts.rated, counts.rate), (1, 2, .5))
        self.assertEqual(report.trends.days[MONDAY].rate, 0)
        only, = report.trends.sentences
        self.assertEqual((only.lesson, only.grade, only.item.grade), (self.second.name, 1, 3))
        self.assertIs(report.target, only)

    def test_old_schedule_and_undated_manual_marks_do_not_supply_historical_weaknesses(self):
        self.mark()
        with self.db:
            self.db.execute('UPDATE cards SET days=4,due=?', (midnight(MONDAY),))
        report = weekly.summary(self.home, WEDNESDAY, SUNDAY)
        self.assertTrue(report.empty)
        self.assertFalse(report.activity.has_reviews or report.activity.has_activity)
        self.assertFalse(report.trends.sentences or report.target)
        self.assertIsNone(report.trends.total.rate)
        self.rate(self.folder, 3, at=midnight(MONDAY))
        self.assertFalse(weekly.summary(self.home, MONDAY, SUNDAY).trends.sentences)
        review.grade_card(self.db, self.line, 1, midnight(WEDNESDAY))
        target, = weekly.summary(self.home, MONDAY, SUNDAY).trends.sentences
        self.assertEqual((target.grade, target.low, target.manual), (3, True, True))

    def test_a_mark_without_duration_is_a_record_but_not_an_active_day(self):
        daily.logged(self.home, midnight(MONDAY), 0, (self.folder, 'first'))
        report = weekly.summary(self.home, MONDAY, MONDAY)
        self.assertFalse(report.empty)
        self.assertEqual((report.activity.total.marks, report.active_days), (1, 0))
        self.assertIsNone(report.activity.total.seconds)

    def test_invalid_dates_cross_library_and_cancelled_reads_never_supply_a_report(self):
        with self.assertRaises(ValueError):
            weekly.summary(self.home, SUNDAY, WEDNESDAY)
        with self.assertRaises(ValueError):
            weekly.summary(self.folder, MONDAY, WEDNESDAY, db_path=self.db_path)
        stop = Event()
        stop.set()
        self.assertIsNone(weekly.summary(self.home, MONDAY, WEDNESDAY, cancel=stop))


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class WeekWindow(previous.Samples):
    launch = library.Interface.launch
    wait_for = library.Interface.wait_for
    open_stats = daily.Dashboard.open_stats
    values = daily.Dashboard.values
    schedule = previous.TrendWindow.schedule

    def setUp(self):
        super().setUp()
        from Hasu import QApplication
        from PySide6.QtCore import QDate
        self.app = QApplication.instance() or QApplication([])
        self.enterContext(patch('workspace35.HOME', self.home))
        self.enterContext(patch('Hasu.HOME', self.home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.home/'fake.dpapi'))
        self.addCleanup(clips.Playlist.check_callbacks, self, self.enterContext(patch('sys.excepthook')))
        self.w = self.launch()
        self.day = WEDNESDAY
        self.at = midnight(self.day)
        self.clock = self.enterContext(patch('stats_ui.QDate', wraps=QDate))
        self.clock.currentDate.return_value = QDate(2025, 1, 1)

    def show_week(self):
        d = self.open_stats()
        self.assertIsNone(d.weekly.report)
        d.tabs.setCurrentIndex(2)
        self.wait_for(lambda: d.weekly.report is not None)
        return d

    def test_separate_daily_weekly_and_trailing_seven_day_figures_in_the_same_window(self):
        mark = self.folder, 'jp'
        daily.logged(self.home, midnight(MONDAY), 55, mark)
        daily.logged(self.home, self.at, 10, mark)
        review.grade_card(self.db, self.first, 2, midnight(MONDAY))
        review.grade_card(self.db, self.first, 3, self.at)
        self.rate(self.second, 0, at=midnight(MONDAY)-1)
        self.rate(self.folder, 2)
        with patch('weekly443.summary', wraps=weekly.summary) as summary:
            d = self.open_stats()
            summary.assert_not_called()
            d.tabs.setCurrentIndex(2)
            v = d.weekly
            self.wait_for(lambda: v.report is not None)
            self.assertEqual(summary.call_count, 1)
        self.assertEqual(self.values(d), ('00:10', '1句', '1张', '1次', '0词'))
        self.assertEqual(self.values(v), ('01:05', '1句', '1张', '2次', '1词'))
        self.assertIn(MONDAY.isoformat(), v.dates.text())
        self.assertIn(WEDNESDAY.isoformat(), v.dates.text())
        self.assertIn('100%', v.listening.text())
        self.assertIn('1/1', v.listening.text())
        self.assertFalse(v.next_week.isEnabled())
        d.tabs.setCurrentIndex(1)
        self.wait_for(lambda: d.trends.report is not None)
        self.assertEqual(d.trends.report.total.rate, .5)
        self.assertIsNone(v.report)
        d.reject()

    def test_shift_preserves_weekday_clamps_to_today_and_follows_midnight(self):
        from PySide6.QtCore import QDate
        d = self.show_week()
        v = d.weekly
        v.previous.click()
        self.wait_for(lambda: v.report is not None)
        self.assertEqual(d.day.date().toPython(), WEDNESDAY-7*DAY)
        self.assertEqual(v.report.end, MONDAY-DAY)
        d.day.setDate(QDate(2024, 12, 29))
        self.wait_for(lambda: v.report is not None)
        v.next_week.click()
        self.wait_for(lambda: v.report is not None)
        self.assertEqual(d.day.date().toPython(), WEDNESDAY)
        v.previous.click()
        self.wait_for(lambda: v.report is not None)
        v.this_week.click()
        self.wait_for(lambda: v.report is not None)
        self.assertEqual(d.day.date().toPython(), WEDNESDAY)
        for now in (SUNDAY, SUNDAY+DAY):
            self.clock.currentDate.return_value = QDate(now.year, now.month, now.day)
            d.check_date()
            self.wait_for(lambda: v.report is not None)
            self.assertEqual((d.day.date().toPython(), v.report.end), (now, now))
        self.assertEqual(v.report.start, SUNDAY+DAY)
        d.reject()

    def test_empty_week_then_low_self_rating_offers_only_its_original_episode(self):
        self.mark()
        d = self.show_week()
        v = d.weekly
        self.assertTrue(v.report.empty)
        self.assertIn('暂无', v.message.text())
        self.assertIn('—', v.listening.text())
        self.assertFalse(v.open_btn.isVisible())
        item = self.rate(self.second, 1)
        before = self.schedule()
        d.refresh_btn.click()
        self.wait_for(lambda: v.report is not None)
        self.assertIn('0/1', v.listening.text())
        self.assertEqual(self.values(v)[2:], ('—',)*3)
        self.assertTrue(v.open_btn.isVisible())
        self.assertEqual(v.target.item, item)
        v.open_btn.click()
        self.wait_for(lambda: self.w.listening_dialog is not None)
        listener = self.w.listening_dialog
        self.assertEqual(listener.items, (item,))
        self.assertEqual(listener.reference.toPlainText(), '')
        listener.reject()
        self.assertEqual(self.schedule(), before)

    def test_recommended_word_opens_the_existing_card_without_grading(self):
        review.grade_card(self.db, self.first, 1, midnight(MONDAY))
        review.grade_card(self.db, self.other, 0, self.at)
        before = self.schedule()
        v = self.show_week().weekly
        self.assertIs(v.target, v.report.trends.words[0])
        self.assertTrue(1 <= len(v.report.suggestions) <= 2)
        for suggestion in v.report.suggestions:
            self.assertIn(suggestion, v.advice.text())
        v.open_btn.click()
        self.wait_for(lambda: self.w.current_page() == 'review')
        self.assertEqual((self.w.collection.mode, self.w.collection.selected_id), (0, self.other))
        self.assertEqual(self.schedule(), before)

    def test_lock_clears_old_advice_and_a_deleted_recommendation_cannot_jump(self):
        review.grade_card(self.db, self.first, 1, self.at)
        d = self.show_week()
        v = d.weekly
        self.assertTrue(v.open_btn.isEnabled())
        self.db.execute('BEGIN EXCLUSIVE')
        try:
            d.refresh_btn.click()
            self.wait_for(lambda: '刷新' in v.message.text())
            self.assertFalse(v.report or v.target or v.advice.text() or v.open_btn.isEnabled())
            self.assertNotIn(str(self.home), v.message.text())
        finally:
            self.db.rollback()
        d.refresh_btn.click()
        self.wait_for(lambda: v.report is not None)
        review.remove_card(self.db, self.first)
        v.open_btn.click()
        self.assertIsNone(v.report)
        self.assertIn('刷新', v.message.text())
        self.assertEqual(self.w.current_page(), 'home')
        d.reject()

    def test_switching_libraries_invalidates_the_shortcut_and_in_flight_report(self):
        review.grade_card(self.db, self.first, 1, self.at)
        d = self.show_week()
        target = d.weekly.target
        self.assertEqual(target.card, self.first)
        other = self.home/'other'
        other.mkdir()
        with patch.object(self.w, 'study_home', other):
            d.weekly.open_btn.click()
            self.assertEqual(self.w.current_page(), 'home')
            self.assertTrue(d.isVisible())
        d.refresh_btn.click()
        self.assertIsNone(d.weekly.report)
        with patch.object(self.w, 'study_home', other):
            self.wait_for(lambda: self.w.today.stats_dialog is None)
        self.assertFalse(list(other.iterdir()))

    def test_late_result_cannot_replace_previous_week_or_reactivate_its_shortcut(self):
        review.grade_card(self.db, self.first, 1, self.at)
        d = self.show_week()
        v = d.weekly
        stale = v.report
        started, release = Event(), Event()
        workers = []
        original = weekly.summary

        def delayed(home, selected, now, **kwargs):
            if selected != self.day:
                return original(home, selected, now, **kwargs)
            workers.append(current_thread())
            started.set()
            release.wait(10)
            return stale

        with patch('weekly443.summary', side_effect=delayed):
            d.refresh_btn.click()
            try:
                self.wait_for(started.is_set)
                token = d.task
                d.day.setDate(d.day.date().addDays(-7))
                self.assertTrue(token.is_set())
                self.wait_for(lambda: v.report is not None)
                d.show_result(token, stale)
                v.jump.emit(stale.target)
            finally:
                release.set()
                self.wait_for(lambda: not any(worker.is_alive() for worker in workers))
                self.app.processEvents()
        self.assertEqual(v.report.end, MONDAY-DAY)
        self.assertFalse(v.target or v.open_btn.isEnabled())
        self.assertEqual(self.w.current_page(), 'home')
        d.reject()
