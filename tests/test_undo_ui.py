"""Single-step undo in real Qt windows over isolated, synthetic collections."""
import sys
import time
import unittest
from unittest.mock import Mock, patch

import test_library as library
import test_profiles365 as profiles
import test_round_ui as rounds_ui
import review354 as review
import today


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class UndoWindow(library.Fixtures):
    launch = profiles.Handoff.launch
    wait_for = profiles.Handoff.wait_for
    enter = profiles.Handoff.enter
    follow_switch = profiles.Handoff.follow_switch
    seed = rounds_ui.RoundWindow.seed
    study = rounds_ui.RoundWindow.study
    reopen = rounds_ui.RoundWindow.reopen
    limits = rounds_ui.RoundWindow.limits
    rate = rounds_ui.RoundWindow.rate
    snapshot = rounds_ui.RoundWindow.snapshot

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

    def shortcut(self, widget):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        widget.setFocus()
        QTest.keyClick(widget, Qt.Key_Z, Qt.ControlModifier)

    def unavailable(self, p):
        self.assertIsNone(p.undo_receipt)
        self.assertFalse(p.undo_button.isEnabled())

    def returned(self, p, card):
        self.unavailable(p)
        self.assertEqual(p.selected_id, card)
        self.assertTrue(p.reveal.isVisible())
        self.assertFalse(p.answer.isVisible())
        self.assertEqual(p.answer.toPlainText(), '')
        self.assertTrue(all(not button.isEnabled() for button, _ in p.grades))

    def test_full_round_button_same_second_regrade_and_reopen(self):
        p = self.seed()
        self.limits(2, 1)
        self.unavailable(p)
        card, state = p.selected_id, self.snapshot()
        now = int(time.time())
        before = today.cards(self.w.db_path, now)
        with patch('review_ui.time', wraps=time) as clock:
            clock.time.return_value = now
            self.rate(0)
            self.assertTrue(p.round_state.full and p.next_round.isVisible())
            self.assertTrue(p.undo_button.isVisible() and p.undo_button.isEnabled())
            self.assertIn('撤销评分', p.undo_button.text())
            p.undo_button.click()
            self.returned(p, card)
            self.assertEqual(self.snapshot(), state)
            self.assertEqual(today.cards(self.w.db_path, now), before)
            self.assertFalse(p.next_round.isVisible())
            self.shortcut(p)
            self.assertEqual(self.snapshot(), state)
            self.rate(3)
        p = self.reopen()
        self.unavailable(p)
        self.shortcut(p)
        self.assertEqual(p.completed, 1)
        self.assertEqual([tuple(r) for r in review.history(p.db, card)], [(now, 3, 2)])
        self.assertEqual(today.cards(self.w.db_path, now)['attempts'], 1)

    def test_ctrl_z_restores_original_mixed_question_and_stops_next_recording(self):
        wav = self.folder / 'audio.wav'
        for i in range(3):
            self.w.save_card(self.folder.name, str(wav), i, i+1, '駅が見える。', '看得见车站。', '',
                             wav.read_bytes(), ('駅', 'えき', '駅', '名词', '车站'))
        p = self.study()
        card = p.selected_id
        with patch('review_ui.choice', return_value=2):
            p.question_type.setCurrentIndex(review.MIXED)
        state = self.snapshot()
        with patch('review_ui.choice', return_value=review.LISTENING):
            self.rate()
            self.assertEqual(p.question.kind, review.LISTENING)
            p.audio.click()
            self.wait_for(p.player.isPlaying)
            self.shortcut(p)
        self.returned(p, card)
        self.assertEqual(self.snapshot(), state)
        self.assertIn('车站', p.prompt.toPlainText())
        self.assertNotIn('駅', p.prompt.toPlainText())
        self.assertFalse(p.player.isPlaying() or p.buffer.isOpen() or p.audio.isVisible())
        self.assertIsNone(p.pending)
        self.assertEqual(review.stats(p.db)[2], 0)

    def test_retry_goes_back_to_its_original_due_time_and_prior_grade(self):
        self.w.save_card('manual', '', 0, 0, '着いた。', '到了。', '', b'')
        now = int(time.time())
        with patch('review_ui.time', wraps=time) as clock:
            clock.time.return_value = now
            p = self.study()
            card = p.selected_id
            self.rate(0)
            clock.time.return_value = now + 600
            p.check_due()
            self.assertEqual(p.round_state.retry, 1)
            self.rate(2)
            self.assertIsNone(p.card)
            self.shortcut(p)
            self.returned(p, card)
            self.assertEqual((p.completed, p.round_state.retry, p.card['due']), (1, 1, now + 600))
            self.assertEqual([tuple(r) for r in review.history(p.db, card)], [(now, 0, 0)])

    def test_due_schedule_survives_a_question_switch_undo_and_restart_before_regrading(self):
        p = self.seed()
        due = int(time.time()) - 7200
        with p.db:
            p.db.execute('UPDATE cards SET days=4,due=?', (due,))
        p.refresh()
        p.question_type.setCurrentIndex(1)
        card, state = p.selected_id, self.snapshot()
        self.rate(0)
        p.question_type.setCurrentIndex(2)
        self.assertTrue(p.undo_button.isEnabled())
        self.shortcut(p)
        self.returned(p, card)
        self.assertEqual(self.snapshot(), state)
        p = self.reopen()
        self.returned(p, card)
        self.assertEqual((p.card['days'], p.card['due']), (4, due))
        self.assertEqual((p.round_state.due, p.completed), (5, 0))
        self.assertEqual(review.history(p.db, card), [])

    def test_manual_early_rating_preserves_original_schedule_and_editor_undo(self):
        from PySide6.QtTest import QTest

        p = self.seed()
        card, later = p.selected_id, int(time.time()) + 3600
        with p.db:
            p.db.execute("UPDATE cards SET days=4,due=? WHERE id=?", (later, card))
        p.refresh()
        self.assertNotIn(card, p.ids)
        p.choose_mode(0)
        p.list.setCurrentRow(p.ids.index(card))
        self.rate(0)
        p.search.setFocus()
        QTest.keyClicks(p.search, 'xyz')
        self.assertEqual(p.search.text(), 'xyz')
        self.shortcut(p.search)
        self.assertEqual(p.search.text(), '')
        self.assertTrue(p.undo_button.isEnabled())
        self.assertEqual(review.stats(p.db)[2], 1)
        p.undo_button.click()
        self.returned(p, card)
        self.assertEqual((p.mode, p.card['days'], p.card['due']), (0, 4, later))
        self.assertEqual(review.stats(p.db)[2], 0)
        p.choose_mode(review.STUDY)
        self.assertNotIn(card, p.ids)

    def test_manual_sentence_conceals_before_regrading(self):
        self.w.save_card('manual', '', 0, 0, '海が見える。', '看得见大海。', '', b'')
        p = self.study()
        p.choose_mode(0)
        card = p.selected_id
        self.rate()
        self.shortcut(p.list)
        self.returned(p, card)
        self.assertEqual(p.mode, 0)
        self.rate(3)
        self.assertEqual([r[1] for r in review.history(p.db, card)], [3])

    def test_last_card_returns_to_the_original_self_test_group(self):
        p = self.seed()
        card = p.selected_id
        p.practice_group('今日自测', {card})
        self.rate()
        self.assertEqual(p.ids, [])
        p.undo_button.click()
        self.returned(p, card)
        self.assertEqual(p.ids, [card])
        self.assertEqual(p.focus_group, ('今日自测', {card}))

    def test_editors_combo_box_modified_keys_and_repeat_do_not_consume_rating_undo(self):
        from PySide6.QtCore import QEvent, Qt
        from PySide6.QtGui import QKeyEvent
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QPlainTextEdit, QTextEdit

        p = self.seed()
        card = p.selected_id
        self.rate()
        for cls in (QPlainTextEdit, QTextEdit):
            editor = cls(p)
            editor.show()
            editor.setFocus()
            QTest.keyClicks(editor, 'abc')
            self.shortcut(editor)
            self.assertEqual(editor.toPlainText(), '')
            editor.hide()
        self.shortcut(p.question_type)
        p.setFocus()
        QTest.keyClick(p, Qt.Key_Z, Qt.ControlModifier | Qt.ShiftModifier)
        self.app.sendEvent(p, QKeyEvent(QEvent.KeyPress, Qt.Key_Z, Qt.ControlModifier, '', True))
        self.assertTrue(p.undo_button.isEnabled())
        self.assertEqual(review.stats(p.db)[2], 1)
        self.shortcut(p)
        self.returned(p, card)

    def test_round_settings_next_round_and_leaving_invalidate_undo(self):
        p = self.seed()
        self.limits(5, 1)
        self.rate()
        self.assertTrue(p.undo_button.isEnabled())
        p.next_round.click()
        self.unavailable(p)
        self.rate()
        self.assertTrue(p.undo_button.isEnabled())
        self.limits(4, 3)
        self.unavailable(p)
        self.rate()
        self.assertTrue(p.undo_button.isEnabled())
        self.w.nav['library'].click()
        self.unavailable(p)
        p = self.study()
        self.shortcut(p)
        self.assertEqual(review.stats(p.db)[2], 3)

    def test_changing_mode_or_removing_an_example_discards_the_receipt(self):
        from PySide6.QtWidgets import QMessageBox

        p = self.seed()
        self.rate()
        p.choose_mode(0)
        self.unavailable(p)
        self.rate()
        self.assertTrue(p.undo_button.isEnabled())
        removed = p.selected_id
        p.reveal.click()
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.Yes):
            p.delete.click()
        self.assertNotIn(removed, p.ids)
        self.unavailable(p)
        self.assertEqual(review.stats(p.db)[2], 2)

    def test_second_window_rating_blocks_stale_undo_and_preserves_both_grades(self):
        p = self.seed()
        first, second = p.ids[:2]
        self.rate(2)
        other = library.Interface.launch(self)
        other.nav['review'].click()
        next_page = other.collection
        self.assertEqual(next_page.selected_id, second)
        self.unavailable(next_page)
        next_page.reveal.click()
        next_page.grades[3][0].click()
        p.undo_button.click()
        self.unavailable(p)
        self.assertIn('无法撤销', self.w.status.text())
        self.assertEqual([r[1] for r in review.history(p.db, first)], [2])
        self.assertEqual([r[1] for r in review.history(p.db, second)], [3])
        self.assertEqual(review.stats(p.db)[2], 2)

    def test_guest_copy_and_account_handoff_never_transfer_undo(self):
        p = self.seed()
        self.rate(3)
        self.w.nav['account'].click()
        self.w.account_page.overview_btn.trigger()
        self.enter(profiles.session(), copy=True)
        p = self.study()
        self.unavailable(p)
        self.shortcut(p)
        self.assertEqual(p.completed, 1)
        self.rate(2)
        self.w.nav['account'].click()
        self.w.account_page.overview_btn.trigger()
        self.page.sign_out()
        self.follow_switch()
        self.wait_for(lambda: not self.page.signing_out)
        p = self.study()
        self.unavailable(p)
        self.shortcut(p)
        self.assertEqual((p.completed, review.stats(p.db)[2]), (1, 1))
