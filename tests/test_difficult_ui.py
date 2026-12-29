"""Difficult words, example playback and one-card practice in temporary Windows libraries."""
from contextlib import closing
import sys
import time
import unittest
from unittest.mock import Mock, patch
import wave

import test_library as library
import test_profiles365 as profiles
import test_scene_ui as scenes
import review354 as review
import rounds413 as rounds


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class DifficultWords(library.Fixtures):
    launch = profiles.Handoff.launch
    wait_for = profiles.Handoff.wait_for
    enter = profiles.Handoff.enter
    follow_switch = profiles.Handoff.follow_switch
    pair = scenes.ScenePage.pair
    check_scene = scenes.ScenePage.check_scene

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
        self.other = self.folder.parent / ('2' * 20)
        self.other.mkdir()
        with wave.open(str(self.other / 'audio.wav'), 'wb') as audio:
            audio.setparams((1, 2, 16000, 0, 'NONE', ''))
            audio.writeframes(b'\x01\x00' * (16000 * 7))
        library.write(self.other / 'turbo10.json', [[1, 5, 'パンを食べます。', False]])
        for folder, title in ((self.folder, '测试甲'), (self.other, '测试乙')):
            library.update_info(folder, dict(title=title, source=str(folder / 'audio.wav')))
        self.w = self.launch()
        self.page = self.w.account_page
        self.p = self.w.collection

    def manual(self, word, kana, meaning, grades=()):
        self.w.save_card('manual', '', 0, 0, word+'。', '', '', b'', (word, kana, word, '名词', meaning))
        with closing(self.w.connect_cards()) as db:
            card = db.execute('SELECT id FROM cards WHERE word=?', (word,)).fetchone()[0]
            now = int(time.time())
            for grade in grades:
                review.grade_card(db, card, grade, now)
        return card

    def book(self):
        self.w.nav['review'].click()
        p = self.w.collection
        p.choose_mode(1)
        self.assertTrue(p.difficult_only.isVisible())
        self.assertIn('只看常忘词', p.difficult_only.text())
        p.difficult_only.click()
        self.assertTrue(p.difficult_only.isChecked())
        return p

    def difficult_pair(self):
        self.pair()
        p = self.p
        now = int(time.time())
        # The two low grades belong to different saved forms of 食べる.
        review.grade_card(p.db, self.first, 0, now)
        review.grade_card(p.db, self.second, 1, now)
        p.refresh()
        p.difficult_only.click()
        self.assertEqual(set(p.difficult_words), {'食べる'})
        self.assertEqual(p.difficult_words['食べる'].grades, (1, 0, 2))
        return p

    def records(self):
        with closing(self.w.connect_cards()) as db:
            return (db.execute('SELECT id,days,due FROM cards ORDER BY id').fetchall(),
                    db.execute('SELECT * FROM reviews354 ORDER BY rowid').fetchall(), rounds.load(db))

    def test_hints_and_switching_follow_the_selected_recording_without_grading(self):
        from PySide6.QtCore import QUrl

        p = self.difficult_pair()
        before = self.records()
        changes = p.db.total_changes
        self.assertEqual(p.ids, [self.second])
        self.assertEqual(p.occurrence.count(), 2)
        for label in ('最近 3 次', '低分 2 次', '记忆提示'):
            self.assertIn(label, p.answer.toPlainText())
        self.check_scene(self.second, self.other, '测试乙', '00:01', 'パンを食べます', '吃面包', 0)
        p.random_example.click()
        self.assertFalse(p.player.isPlaying() or p.buffer.isOpen())
        self.check_scene(self.first, self.folder, '测试甲', '00:04', 'ご飯を食べた', '吃饭', 1)
        p.search.setText('パン')
        p.refresh(self.first)
        p.choose_random()
        self.assertEqual(p.ids, [self.second])
        self.assertFalse(p.occurrence.isVisible() or p.random_example.isVisible())
        self.assertNotIn('ご飯', p.answer.toPlainText())
        self.assertTrue(all(not b.isEnabled() for b, _ in p.grades))
        self.assertEqual(p.db.total_changes, changes)
        self.assertEqual(self.records(), before)
        p.answer.anchorClicked.emit(QUrl('lesson'))
        self.wait_for(lambda: self.w.current_page() == 'studio' and self.w.player.duration() > 0)
        self.assertEqual(self.w.lesson_dir, self.other)
        self.assertEqual(self.w.lines.currentRow(), 0)
        self.assertEqual(self.w.edit.text(), 'パンを食べます。')
        self.assertEqual(self.records(), before)

    def test_missing_source_and_changed_caption_do_not_jump_to_another_example(self):
        p = self.difficult_pair()
        with p.db:
            p.db.execute('UPDATE cards SET source=?,line=? WHERE id=?',
                         (str(self.home / 'missing.mp4'), '昨日、ご飯を食べた。', self.first))
        p.search.setText('ご飯')
        p.refresh()
        before = self.records()
        self.assertEqual(p.selected_id, self.first)
        self.assertIsNone(p.target)
        self.assertNotIn('到精听室查看原句', p.answer.toPlainText())
        p.original.click()
        self.wait_for(p.player.isPlaying)
        self.assertTrue(p.archived)
        self.assertEqual(bytes(p.buffer.data()), (self.folder / 'audio.wav').read_bytes())
        p.practice_button.click()
        self.assertFalse(p.player.isPlaying() or p.buffer.isOpen())
        self.assertEqual(p.ids, [self.first])
        p.audio.click()
        self.wait_for(p.player.isPlaying)
        self.assertEqual(bytes(p.buffer.data()), (self.folder / 'audio.wav').read_bytes())
        self.assertEqual(self.records(), before)

    def test_same_reading_is_a_comparison_not_a_second_scene(self):
        bridge = self.manual('橋', 'はし', '桥梁', (0, 1))
        wav = self.other / 'audio.wav'
        example = '<b>箸</b>を使う。'
        self.w.save_card(self.other.name, str(wav), 1, 5, example, '', '', wav.read_bytes(),
                         ('箸', 'ハシ', '箸', '名词', '筷子'))
        self.manual('猫', 'ねこ', '小猫', (0, 1, 2, 2))
        self.manual('山', 'やま', '山峰', (0, 2, 2, 2, 2, 1))
        p = self.book()
        self.assertEqual(p.ids, [bridge])
        self.assertFalse(p.occurrence.isVisible() or p.random_example.isVisible())
        text = p.answer.toPlainText()
        for value in ('橋', '桥梁', '易混对照', '假名相同', '筷子', '记忆提示', '对照原句', '测试乙', example):
            self.assertIn(value, text)
        self.assertNotIn('小猫', text)
        self.assertEqual(p.source.text(), '手动讲解')
        self.assertIsNone(p.target)
        self.assertFalse(p.audio.isEnabled() or p.original.isEnabled())
        p.search.setText('箸')
        self.assertEqual(p.ids, [])
        self.assertFalse(p.practice_button.isVisible())
        self.assertNotIn('筷子', p.answer.toPlainText())
        p.search.clear()
        before = self.records()
        p.practice_button.click()
        self.assertEqual(p.selected_id, bridge)
        p.reveal.click()
        self.assertNotIn('筷子', p.answer.toPlainText())
        p.grades[2][0].click()
        cards, history, _ = self.records()
        self.assertEqual(history[-1][0], bridge)
        self.assertEqual(len(history), len(before[1])+1)
        self.assertEqual(cards[1:], before[0][1:])

    def test_missing_reading_or_gloss_keeps_the_saved_word_available(self):
        self.manual('雲', '', '云朵', (0, 1))
        self.manual('雨', 'あめ', '', (1, 0))
        p = self.book()
        before = self.records()
        for word in ('雲', '雨'):
            p.search.setText(word)
            self.assertEqual(p.card['word'], word)
            text = p.answer.toPlainText()
            for value in (word, '暂无可靠对照', '暂无可靠搭配', '记忆提示'):
                self.assertIn(value, text)
            self.assertTrue(p.practice_button.isEnabled())
        self.assertEqual(self.records(), before)

    def test_one_filtered_example_leaves_the_list_on_success_and_undo_restores_it(self):
        p = self.difficult_pair()
        review.grade_card(p.db, self.second, 2, int(time.time()))
        p.refresh()
        p.search.setText('ご飯')
        self.assertEqual(p.ids, [self.first])
        before = self.records()
        other = review.history(p.db, self.second)
        p.practice_button.click()
        self.assertEqual((p.ids, p.selected_id), ([self.first], self.first))
        self.assertTrue(p.back_to_book.isVisible())
        self.assertFalse(p.search.isVisible() or p.difficult_only.isVisible())
        self.assertTrue(p.reveal.isVisible())
        self.assertFalse(p.occurrence.isVisible() or p.random_example.isVisible())
        self.assertEqual(p.answer.toPlainText(), '')
        self.assertEqual(self.records(), before)
        p.reveal.click()
        self.assertIn('ご飯を食べた。', p.answer.toPlainText())
        p.grades[2][0].click()
        self.assertNotIn('食べる', p.difficult_words)
        self.assertTrue(p.difficult_only.text().endswith('0'))
        self.assertEqual(review.history(p.db, self.second), other)
        self.assertEqual(self.records()[0][1], before[0][1])
        self.assertEqual(review.history(p.db, self.first)[0][1], 2)
        self.assertEqual(review.stats(p.db)[2], len(before[1])+1)
        p.undo_button.click()
        self.assertEqual(p.selected_id, self.first)
        self.assertTrue(p.reveal.isVisible())
        self.assertIn('食べる', p.difficult_words)
        self.assertTrue(p.difficult_only.text().endswith('1'))
        self.assertEqual(self.records()[:2], before[:2])
        p.back_to_book.click()
        self.assertEqual(p.mode, 1)
        self.assertTrue(p.difficult_only.isChecked())
        self.assertEqual(p.selected_id, self.first)
        p.practice_button.click()
        p.reveal.click()
        p.grades[2][0].click()
        p.back_to_book.click()
        self.assertTrue(p.difficult_only.isChecked())
        self.assertFalse(p.ids)
        self.assertFalse(p.undo_button.isEnabled())

    def test_undo_of_a_low_grade_removes_a_newly_flagged_lemma(self):
        card = self.manual('橋', 'はし', '桥梁', (1,))
        p = self.book()
        self.assertFalse(p.ids)
        p.choose_mode(0)
        self.assertEqual(p.selected_id, card)
        p.reveal.click()
        p.grades[0][0].click()
        self.assertIn('橋', p.difficult_words)
        p.undo_button.click()
        self.assertNotIn('橋', p.difficult_words)
        self.assertEqual([r[1] for r in review.history(p.db, card)], [1])
        p.choose_mode(1)
        self.assertFalse(p.ids)

    def test_account_with_matching_card_ids_never_sees_guest_hints_or_grades(self):
        self.manual('橋', 'はし', '桥梁', (0, 1))
        self.manual('箸', 'はし', '筷子')
        self.assertIn('筷子', self.book().answer.toPlainText())
        self.w.nav['account'].click()
        self.w.account_page.overview_btn.trigger()
        self.enter(profiles.session())
        self.manual('橋', 'はし', '大桥', (1, 0))
        self.manual('山', 'やま', '山峰')
        p = self.book()
        self.assertEqual(p.difficult_words['橋'].grades, (0, 1))
        self.assertIn('大桥', p.answer.toPlainText())
        self.assertNotIn('筷子', p.answer.toPlainText())
        self.w.nav['account'].click()
        self.w.account_page.overview_btn.trigger()
        self.page.sign_out()
        self.follow_switch()
        self.wait_for(lambda: not self.page.signing_out)
        p = self.book()
        self.assertEqual(p.difficult_words['橋'].grades, (1, 0))
        self.assertIn('筷子', p.answer.toPlainText())
