"""Exercise round limits and resumption with real windows and temporary learning libraries."""
from contextlib import closing
from datetime import date, datetime
import sys
import time
import unittest
from unittest.mock import Mock, patch

import test_library as library
import test_profiles365 as profiles
import review354 as review
import today


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class RoundWindow(library.Fixtures):
    launch = profiles.Handoff.launch
    wait_for = profiles.Handoff.wait_for
    enter = profiles.Handoff.enter
    follow_switch = profiles.Handoff.follow_switch

    def setUp(self):
        super().setUp()
        from Hasu import QApplication
        self.app = QApplication.instance() or QApplication([])
        self.enterContext(patch('workspace35.HOME', self.home))
        self.enterContext(patch('Hasu.HOME', self.home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.home / 'fake.dpapi'))
        self.enterContext(patch('profiles365.protect', side_effect=profiles.fake_protect))
        self.enterContext(patch('auth365.HTTPSConnection', side_effect=AssertionError('offline test')))
        self.service = Mock(spec=profiles.AuthService, host=profiles.HOST)
        self.service.logout.return_value = None
        self.enterContext(patch.object(profiles.AuthService, 'load', return_value=self.service))
        self.w = self.launch()
        self.page = self.w.account_page

    def study(self):
        self.w.nav['review'].click()
        self.assertEqual(self.w.collection.mode, review.STUDY)
        return self.w.collection

    def reopen(self):
        self.assertTrue(self.w.close())
        self.w = self.launch()
        self.page = self.w.account_page
        return self.study()

    def seed(self):
        for word, gloss in (('駅', '车站'), ('山', '高峰'), ('空', '蓝天'), ('海', '大洋'), ('川', '河流')):
            self.w.save_card('manual', '', 0, 0, word+'が見える。', '看得见'+gloss+'。', '', b'',
                             (word, '', word, '名词', gloss))
        return self.study()

    def limits(self, daily, size, *, cancel=False):
        from PySide6.QtCore import QTimer
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QSpinBox

        ranges = []

        def edit():
            dialog = self.app.activeModalWidget()
            if not dialog:
                return
            for name, value in (('daily_new', daily), ('round_size', size)):
                box = dialog.findChild(QSpinBox, name)
                if box is None:
                    dialog.reject()
                    return
                ranges.append((box.minimum(), box.maximum()))
                box.setFocus()
                box.selectAll()
                QTest.keyClicks(box, str(value))
                box.interpretText()
            if cancel:
                dialog.reject()
            else:
                dialog.accept()

        QTimer.singleShot(0, edit)
        self.w.collection.round_settings.click()
        self.assertEqual(ranges, [(0, 999), (1, 999)])

    def rate(self, grade=2):
        p = self.w.collection
        if p.reveal.isVisible():
            p.reveal.click()
        self.assertTrue(p.grades[grade][0].isEnabled())
        p.grades[grade][0].click()

    def snapshot(self):
        p = self.w.collection
        return (p.round_state.daily, p.round_state.size, p.completed, p.round_state.learned,
                tuple(p.ids), p.selected_id, p.question_type.currentIndex(), p.question.kind)

    def test_immediate_limits_keep_grades_and_stop_at_manual_next_round(self):
        p = self.seed()
        self.assertEqual(self.snapshot()[:4], (10, 20, 0, 0))
        for label in ('新学', '到期', '重练'):
            self.assertIn(label, p.round_counts.text())
        p.reveal.click()
        self.limits(0, 1, cancel=True)
        self.assertEqual(self.snapshot()[:4], (10, 20, 0, 0))
        self.limits(3, 3)
        self.assertEqual(len(p.ids), 3)
        self.rate()
        self.assertEqual(self.snapshot()[:4], (3, 3, 1, 1))
        self.limits(3, 1)
        self.assertEqual(p.completed, 1)
        self.assertTrue(p.round_state.full)
        self.assertIsNone(p.card)
        self.assertTrue(p.next_round.isVisible())
        p = self.reopen()
        self.assertTrue(p.next_round.isVisible())
        self.assertEqual(p.completed, 1)
        p.next_round.click()
        self.assertEqual(self.snapshot()[:4], (3, 1, 0, 1))
        self.assertEqual(len(p.ids), 1)
        self.limits(3, 20)
        self.assertEqual(len(p.ids), 2)
        self.rate()
        self.rate()
        self.assertFalse(p.ids)
        self.assertEqual(p.round_state.learned, 3)
        self.assertEqual(p.round_state.blocked, 2)
        self.assertFalse(p.next_round.isVisible())
        self.assertEqual(review.stats(p.db)[2], 3)

    def test_zero_daily_new_still_allows_sentences_and_due_reviews(self):
        self.w.save_card('manual', '', 0, 0, '着いた。', '到了。', '', b'')
        p = self.seed()
        with p.db:
            p.db.execute("UPDATE cards SET days=2, due=1 WHERE word='駅'")
        p.refresh()
        self.limits(0, 999)
        self.assertEqual(len(p.ids), 2)
        self.assertEqual({p.by_id[i]['word'] for i in p.ids}, {'', '駅'})
        self.rate()
        self.rate()
        self.assertEqual(p.round_state.learned, 0)
        self.assertFalse(p.ids)
        p = self.reopen()
        self.assertEqual((p.round_state.daily, p.round_state.size), (0, 999))
        self.assertFalse(p.ids)
        self.limits(1, 5)
        self.assertEqual(len(p.ids), 1)
        self.assertEqual(review.stats(p.db)[2], 2)

    def test_dashboard_and_round_count_a_lemma_once_across_examples(self):
        for form in ('食べた', '食べます'):
            self.w.save_card('manual', '', 0, 0, 'ご飯を'+form+'。', '吃饭。', '', b'',
                             (form, '', '食べる', '动词', '吃'))
        p = self.study()
        self.limits(1, 20)
        self.assertEqual(len(p.ids), 2)
        self.rate()
        self.rate()
        summary = today.cards(self.w.db_path, int(time.time()))
        self.assertEqual((p.round_state.learned, summary['new'], summary['reviewed']), (1, 1, 2))

    def test_midnight_reopens_daily_quota_before_retry_without_replacing_the_current_card(self):
        late = int(datetime(2026, 12, 31, 23, 56).timestamp())
        with patch('review_ui.time', wraps=time) as clock, patch('review_ui.date', wraps=date) as days:
            clock.time.return_value = late
            days.today.return_value = date.fromtimestamp(late)
            p = self.seed()
            self.limits(1, 4)
            retry = p.selected_id
            self.rate(0)
            self.assertFalse(p.ids)
            self.assertEqual(p.round_state.learned, 1)
            clock.time.return_value = late + 240
            days.today.return_value = date.fromtimestamp(late + 240)
            p.check_due()
            self.assertEqual(p.round_state.learned, 0)
            self.assertEqual(len(p.ids), 1)
            current = p.selected_id
            self.assertNotEqual(current, retry)
            p.reveal.click()
            clock.time.return_value = late + 600
            p.check_due()
            self.assertEqual(p.ids, [current, retry])
            self.assertEqual(p.round_state.retry, 1)
            self.assertTrue(p.answer.isVisible())
            self.rate()
            self.rate()
            self.assertEqual((p.completed, p.round_state.learned), (3, 1))

    def test_only_a_started_round_restores_its_question_and_always_conceals_the_answer(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        p = self.seed()
        self.limits(4, 3)
        p.question_type.setCurrentIndex(1)
        p.reveal.click()
        p = self.reopen()
        self.assertEqual(self.snapshot()[:4], (4, 3, 0, 0))
        self.assertEqual(p.question_type.currentIndex(), 0)
        with patch('review_ui.choice', return_value=2):
            p.question_type.setCurrentIndex(review.MIXED)
            self.rate()
        state = self.snapshot()
        self.assertEqual(state[-2:], (review.MIXED, 2))
        self.assertEqual(len(state[4]), 2)
        p.reveal.click()
        self.w.nav['library'].click()
        with patch('review_ui.choice', return_value=1):
            p = self.study()
            self.assertEqual(self.snapshot(), state)
            self.assertTrue(p.reveal.isVisible())
            p.reveal.click()
            p = self.reopen()
        self.assertEqual(self.snapshot(), state)
        self.assertTrue(p.reveal.isVisible())
        self.assertEqual(p.answer.toPlainText(), '')
        QTest.keyClick(self.w.focusWidget(), Qt.Key_2, Qt.KeypadModifier)
        self.assertEqual(review.stats(p.db)[2], 1)
        self.assertEqual(self.snapshot(), state)

    def assert_unavailable(self, p):
        self.assertIsNone(p.card)
        self.assertFalse(p.ids or p.reveal.isVisible() or p.answer.isVisible())
        self.assertFalse(p.round_settings.isEnabled() or p.question_type.isEnabled())
        self.assertTrue(all(not button.isEnabled() for button, _ in p.grades))
        self.assertIn('重新进入', p.study_hint.text())

    def test_a_second_connection_can_grade_only_once_and_reentry_loads_the_new_progress(self):
        p = self.seed()
        card, following = p.ids[:2]
        p.reveal.click()
        with closing(self.w.connect_cards()) as other:
            review.grade_card(other, card, 3, int(time.time()), round_state=p.round_state)
        self.rate(0)
        self.assert_unavailable(p)
        self.w.nav['library'].click()
        p = self.study()
        self.assertEqual((p.selected_id, p.completed), (following, 1))
        self.assertTrue(p.round_settings.isEnabled() and p.question_type.isEnabled())
        self.assertEqual([r[1] for r in review.history(p.db, card)], [3])

    def test_damaged_round_does_not_reset_or_hide_the_collection(self):
        p = self.seed()
        self.rate()
        with p.db:
            p.db.execute("UPDATE round413 SET state='not-json'")
        self.w.nav['library'].click()
        p = self.study()
        self.assert_unavailable(p)
        self.assertIn('备份', p.study_hint.text())
        p.choose_mode(1)
        self.assertEqual(p.list.count(), 5)
        self.assertEqual(review.stats(p.db)[2], 1)
        self.assertEqual(p.db.execute('SELECT state FROM round413').fetchone()[0], 'not-json')

    def test_explicit_guest_copy_and_two_accounts_progress_independently(self):
        self.seed()
        self.limits(4, 3)
        self.rate()
        guest = self.snapshot()
        self.w.nav['account'].click()
        self.w.account_page.overview_btn.trigger()
        self.enter(profiles.session(), copy=True)
        self.study()
        self.assertEqual(self.snapshot(), guest)
        self.limits(5, 4)
        self.rate()
        first = self.snapshot()
        self.assertEqual(first[:4], (5, 4, 2, 2))

        self.w.nav['account'].click()
        self.w.account_page.overview_btn.trigger()
        self.enter(profiles.session(profiles.SECOND))
        self.seed()
        self.assertEqual(self.snapshot()[:4], (10, 20, 0, 0))
        self.limits(2, 2)
        self.rate()
        second = self.snapshot()
        for uid, state in ((profiles.FIRST, first), (profiles.SECOND, second)):
            self.w.nav['account'].click()
            self.w.account_page.overview_btn.trigger()
            self.enter(profiles.session(uid))
            self.study()
            self.assertEqual(self.snapshot(), state)
        self.w.nav['account'].click()
        self.w.account_page.overview_btn.trigger()
        self.page.sign_out()
        self.follow_switch()
        self.wait_for(lambda: not self.page.signing_out)
        self.study()
        self.assertEqual(self.snapshot(), guest)
