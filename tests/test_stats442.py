"""Seven-day trends over synthetic courses, manual marks and independent self-ratings."""
from datetime import date, timedelta
import json
import shutil
import sys
from threading import Event, current_thread
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import test_library as library
import test_knowledge430 as unified
import test_playlist424 as clips
import test_stats440 as daily
import listening423 as listening
import review354 as review
import sentences
import today
import trends442 as trends


DAY = timedelta(days=1)


class Samples(unified.Catalog):
    def setUp(self):
        super().setUp()
        self.day = date.today()
        self.at = int(today.midnight(self.day))
        self.first, self.other = [r[0] for r in self.db.execute(
            "SELECT id FROM cards WHERE base='食べる' ORDER BY lesson")]
        self.line = self.db.execute("SELECT id FROM cards WHERE word=''").fetchone()[0]
        with self.db:
            self.db.execute("UPDATE cards SET word='食べて' WHERE id=?", (self.other,))

    def mark(self):
        with self.db:
            sentences.change(self.db, self.line, memo='手写笔记', toggle=True)

    def rate(self, folder, *grades, index=1, at=None):
        w = SimpleNamespace(lesson_dir=folder, study_home=self.home)
        item = listening.items(w)[index]
        with patch('listening423.time.time', return_value=self.at if at is None else at):
            for grade in grades:
                item = listening.rate(w, item, grade)
        return item

    def report(self, **kwargs):
        return trends.summary(self.home, self.day, **kwargs)


class Counts(Samples):
    def test_shared_lemma_weekly_and_daily_counts_follow_undo_and_cutoff(self):
        start = self.day-6*DAY
        review.grade_card(self.db, self.first, 0, int(today.midnight(start)))
        review.grade_card(self.db, self.other, 1, self.at)
        for card, in self.db.execute("SELECT id FROM cards WHERE pos IN ('语块','表达','语法')").fetchall():
            review.grade_card(self.db, card, 0, self.at)
        report = self.report()
        self.assertEqual(list(report.days), [start+i*DAY for i in range(7)])
        self.assertEqual([r.low_words for r in report.days.values()], [1, 0, 0, 0, 0, 0, 1])
        self.assertEqual(report.total.low_words, 1)
        word, = report.words
        self.assertEqual((word.card, word.base, word.difficult), (self.other, '食べる', True))
        review.grade_card(self.db, self.other, 3, self.at)
        _, receipt = review.grade_with_undo(self.db, self.first, 2, self.at)
        self.assertFalse(self.report().words[0].difficult)
        review.undo_grade(self.db, receipt)
        self.assertTrue(self.report().words[0].difficult)
        review.grade_card(self.db, self.first, 3, int(today.midnight(self.day+DAY)))
        self.assertTrue(self.report(start=self.day).words[0].difficult)

    def test_merged_sentence_keeps_every_reason_and_distinguishes_identical_other_episode(self):
        self.mark()
        review.grade_card(self.db, self.line, 0, self.at)
        review.grade_card(self.db, self.line, 1, self.at)
        self.rate(self.folder, 0, at=self.at-1)
        self.rate(self.folder, 1, 3)
        self.rate(self.second, 1)
        before = (self.db_path.read_bytes(), (self.home/today.FILE).read_bytes())
        report = self.report()
        self.assertEqual(report.total.low_sentences, 1)
        self.assertEqual(report.days[self.day].low_sentences, 1)
        self.assertEqual((report.total.understood, report.total.rated, report.total.rate), (1, 2, .5))
        self.assertEqual(report.days[self.day-DAY].rate, 0)
        self.assertIsNone(report.days[self.day-2*DAY].rate)
        self.assertEqual(len(report.sentences), 2)
        items = {s.lesson: s for s in report.sentences}
        first, second = items[self.folder.name], items[self.second.name]
        self.assertEqual((first.card, first.manual, first.low, first.grade), (self.line, True, True, 3))
        self.assertEqual((second.card, second.manual, second.low, second.grade), (0, False, False, 1))
        self.assertEqual(first.text, second.text)
        self.assertEqual(second.item.lesson, self.second.name)
        self.assertEqual(before, (self.db_path.read_bytes(), (self.home/today.FILE).read_bytes()))

    def test_playback_and_manual_status_never_supply_an_implicit_rating(self):
        self.mark()
        w = SimpleNamespace(lesson_dir=self.folder, study_home=self.home)
        self.assertTrue(listening.audio(w, listening.items(w)[1]))
        daily.logged(self.home, self.at, 10)
        report = self.report()
        self.assertEqual((report.total.low_sentences, report.total.rated, report.total.rate), (0, 0, None))
        self.assertTrue(all(day.low_sentences == 0 for day in report.days.values()))
        only, = report.sentences
        self.assertTrue(only.manual)
        self.assertIsNone(only.grade)
        self.rate(self.second, 0, 2)
        self.assertEqual(self.report().total.rate, 1)
        self.assertEqual(len(self.report().sentences), 1)

    def test_multi_sentence_card_is_one_graded_item_and_not_two_self_ratings(self):
        anchor = json.dumps([['0|こんにちは。', 'こんにちは！'], ['4|'+unified.LINE, unified.LINE]],
                            ensure_ascii=False)
        card, _ = sentences.save(self.db, self.folder.name, '', 0, 8, 'こんにちは！\n'+unified.LINE,
                                 '', '', self.audio, anchor, 'hard')
        review.grade_card(self.db, card, 0, self.at)
        self.rate(self.folder, 0, index=0)
        report = self.report()
        self.assertEqual((report.total.low_sentences, report.total.rated), (1, 1))
        self.assertCountEqual([s.card for s in report.sentences], [card, 0])

    def test_past_period_uses_only_its_own_ratings_and_keeps_unlinked_history(self):
        self.rate(self.second, 0, at=self.at-1)
        self.rate(self.second, 3)
        yesterday = self.day-DAY
        old = trends.summary(self.home, yesterday)
        only, = old.sentences
        self.assertEqual((only.grade, only.item.grade, old.total.rate), (0, 3, 0))
        self.assertFalse(self.report().sentences)
        library.write(self.second/'edits.json', {'4|'+unified.LINE: '変更後。'})
        old = trends.summary(self.home, yesterday)
        self.assertEqual((old.total.rated, old.total.rate), (1, 0))
        only, = old.sentences
        self.assertFalse(only.card or only.item)

    def test_old_targets_cannot_be_reused_after_switching_libraries_or_changing_content(self):
        review.grade_card(self.db, self.first, 0, self.at)
        target, = self.report().words
        self.assertTrue(trends.valid_card(self.db_path, target))
        other = self.home/'other'
        other.mkdir()
        copy = other/self.db_path.name
        shutil.copy2(self.db_path, copy)
        self.assertFalse(trends.valid_card(copy, target))
        review.remove_card(self.db, self.first)
        with self.db:
            self.db.execute("INSERT INTO cards(id,word,base,line) VALUES(?,'雨','雨','雨です。')",
                            (self.first,))
        self.assertFalse(trends.valid_card(self.db_path, target))
        self.assertFalse(self.report().words)
        cancel = Event()
        cancel.set()
        self.assertIsNone(self.report(cancel=cancel))

    def test_earliest_desktop_date_is_empty_even_when_the_library_has_newer_scores(self):
        review.grade_card(self.db, self.first, 0, self.at)
        self.rate(self.second, 2)
        old = trends.summary(self.home, date(1753, 1, 1))
        self.assertEqual(len(old.days), 7)
        self.assertFalse(old.words or old.sentences or old.total.rated)
        self.assertIsNone(old.total.rate)


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class TrendWindow(Samples):
    launch = library.Interface.launch
    wait_for = library.Interface.wait_for
    open_stats = daily.Dashboard.open_stats

    def setUp(self):
        super().setUp()
        from Hasu import QApplication
        self.app = QApplication.instance() or QApplication([])
        self.enterContext(patch('workspace35.HOME', self.home))
        self.enterContext(patch('Hasu.HOME', self.home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.home/'fake.dpapi'))
        self.addCleanup(clips.Playlist.check_callbacks, self, self.enterContext(patch('sys.excepthook')))
        self.w = self.launch()

    def show_trends(self):
        d = self.open_stats()
        self.assertIsNone(d.trends.report)
        d.tabs.setCurrentIndex(1)
        self.wait_for(lambda: d.trends.report is not None)
        return d

    def schedule(self):
        return self.db.execute('SELECT id,days,due FROM cards ORDER BY id').fetchall(), review.stats(self.db)

    def test_lazy_table_distinguishes_zero_no_ratings_and_last_rating_per_sentence(self):
        self.rate(self.folder, 0, at=self.at-1)
        self.rate(self.folder, 3)
        self.rate(self.second, 1)
        with patch('trends442.summary', wraps=trends.summary) as read:
            d = self.open_stats()
            read.assert_not_called()
            d.tabs.setCurrentIndex(1)
            t = d.trends
            self.wait_for(lambda: t.report is not None)
            self.assertEqual(read.call_count, 1)
        self.assertEqual((t.table.rowCount(), t.table.columnCount()), (3, 8))
        percentages = [''.join(t.table.item(2, i).text().split()) for i in range(8)]
        self.assertEqual(percentages[:5], ['—']*5)
        self.assertIn('0%', percentages[5])
        self.assertIn('0/1', percentages[5])
        for value in percentages[-2:]:
            self.assertIn('50%', value)
            self.assertIn('1/2', value)
        d.reject()

    def test_open_low_word_selects_its_last_low_card_without_grading(self):
        from PySide6.QtCore import Qt
        review.grade_card(self.db, self.first, 0, self.at)
        review.grade_card(self.db, self.other, 1, self.at)
        before = self.schedule()
        t = self.show_trends().trends
        self.assertIn('暂无听懂自评', t.message.text())
        t.kind.setCurrentIndex(0)
        self.assertEqual(t.list.count(), 1)
        self.assertEqual(t.list.item(0).data(Qt.UserRole).card, self.other)
        t.open_btn.click()
        self.wait_for(lambda: self.w.current_page() == 'review')
        self.assertIsNone(self.w.today.stats_dialog)
        self.assertEqual((self.w.collection.mode, self.w.collection.selected_id), (0, self.other))
        self.assertEqual(self.schedule(), before)

    def test_enter_on_unbookmarked_rating_opens_only_that_episode_without_writing(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        item = self.rate(self.second, 1)
        before = self.schedule()
        t = self.show_trends().trends
        t.kind.setCurrentIndex(1)
        self.assertEqual(t.list.count(), 1)
        QTest.keyClick(t.list, Qt.Key_Return)
        self.wait_for(lambda: self.w.listening_dialog is not None)
        listener = self.w.listening_dialog
        self.assertEqual(self.w.current_page(), 'home')
        self.assertEqual(listener.items, (item,))
        self.assertEqual(listener.item.lesson, self.second.name)
        self.assertEqual(listener.reference.toPlainText(), '')
        listener.replay.click()
        self.wait_for(listener.player.isPlaying)
        listener.reject()
        self.assertEqual(self.schedule(), before)
        self.assertEqual(self.report().total.rated, 1)

    def test_changed_subtitle_and_deleted_card_refuse_stale_jumps(self):
        review.grade_card(self.db, self.first, 0, self.at)
        self.rate(self.second, 1)
        d = self.show_trends()
        t = d.trends
        t.kind.setCurrentIndex(1)
        library.write(self.second/'edits.json', {'4|'+unified.LINE: '別の文。'})
        t.open_btn.click()
        self.assertIsNone(self.w.listening_dialog)
        self.assertIsNone(t.report)
        self.assertIn('刷新', t.message.text())
        d.refresh_btn.click()
        self.wait_for(lambda: t.report is not None)
        t.kind.setCurrentIndex(0)
        review.remove_card(self.db, self.first)
        t.open_btn.click()
        self.assertIsNone(t.report)
        self.assertIn('刷新', t.message.text())
        self.assertTrue(d.isVisible())
        self.assertEqual(self.w.current_page(), 'home')
        d.reject()

    def test_identical_titles_and_sentences_remain_distinct_and_an_old_script_is_disabled(self):
        from PySide6.QtCore import Qt
        for folder in (self.folder, self.second):
            self.rate(folder, 0, index=0)
        d = self.show_trends()
        t = d.trends
        self.assertEqual(t.kind.currentIndex(), 1)
        self.assertEqual(t.list.count(), 2)
        self.assertNotEqual(t.list.item(0).text(), t.list.item(1).text())
        library.write(self.second/'edits.json', {'0|こんにちは。': '別の文。'})
        d.refresh_btn.click()
        self.wait_for(lambda: t.report is not None)
        for i in range(2):
            t.list.setCurrentRow(i)
            item = t.list.item(i)
            linked = item.data(Qt.UserRole).lesson == self.folder.name
            self.assertEqual(t.open_btn.isEnabled(), linked)
            if not linked:
                self.assertIn('原句', item.text())
        d.reject()

    def test_lock_clears_stale_buttons_and_successful_refresh_restores_them(self):
        review.grade_card(self.db, self.first, 1, self.at)
        d = self.show_trends()
        t = d.trends
        self.assertTrue(t.open_btn.isEnabled())
        self.db.execute('BEGIN EXCLUSIVE')
        try:
            d.refresh_btn.click()
            self.wait_for(lambda: '刷新' in t.message.text())
            self.assertIsNone(t.report)
            self.assertFalse(t.list.count() or t.open_btn.isEnabled())
            self.assertNotIn(str(self.home), t.message.text())
        finally:
            self.db.rollback()
        d.refresh_btn.click()
        self.wait_for(lambda: t.report is not None)
        self.assertTrue(t.open_btn.isEnabled())
        d.reject()

    def test_date_change_cancels_late_worker_and_rejects_its_queued_result(self):
        review.grade_card(self.db, self.first, 1, self.at)
        d = self.open_stats()
        stale = self.report()
        started, release = Event(), Event()
        workers = []
        original = trends.summary

        def delayed(home, end, **kwargs):
            if end != self.day:
                return original(home, end, **kwargs)
            workers.append(current_thread())
            started.set()
            release.wait(10)
            return stale

        with patch('trends442.summary', side_effect=delayed):
            d.tabs.setCurrentIndex(1)
            try:
                self.wait_for(started.is_set)
                token = d.task
                d.previous.click()
                self.assertTrue(token.is_set())
                d.show_result(token, stale)
                self.wait_for(lambda: d.trends.report is not None)
            finally:
                release.set()
                self.wait_for(lambda: not any(worker.is_alive() for worker in workers))
                self.app.processEvents()
        self.assertEqual(d.trends.report.total.low_words, 0)
        self.assertFalse(d.trends.list.count())
        d.reject()
