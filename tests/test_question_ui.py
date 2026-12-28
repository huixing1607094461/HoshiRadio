"""Question switching and review keys in a real window backed by temporary cards."""
import sys
import time
import unittest
from unittest.mock import patch

import test_library as library
import review354 as review


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class Questions(library.Fixtures):
    launch = library.Interface.launch
    wait_for = library.Interface.wait_for

    def setUp(self):
        super().setUp()
        from Hasu import QApplication
        self.app = QApplication.instance() or QApplication([])
        self.enterContext(patch('workspace35.HOME', self.home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.home / 'fake.dpapi'))
        library.update_info(self.folder, dict(title='测试来源', source=str(self.folder / 'audio.wav')))
        self.window = self.launch()
        self.page = self.window.collection

    def seed(self, count=1, *, sound=False, word=('駅', 'えき', '駅', '名词', '车站')):
        wav = self.folder / 'audio.wav'
        for i in range(count):
            self.window.save_card(self.folder.name, str(wav) if sound else '', i, i + 2,
                                  '駅に着いた。', '到车站了。', '答案专用笔记',
                                  wav.read_bytes() if sound else b'', word)
        self.window.nav['review'].click()
        self.assertEqual(self.page.mode, review.STUDY)

    def log(self):
        db = self.page.db
        if not review.log_exists(db):
            return []
        return [tuple(r) for r in db.execute('SELECT card,grade FROM reviews354 ORDER BY rowid')]

    def schedule(self):
        return ([tuple(r) for r in self.page.db.execute('SELECT id,days,due FROM cards ORDER BY id')],
                self.log())

    def concealed(self, *, listening=False):
        p = self.page
        self.assertTrue(p.reveal.isVisible())
        self.assertFalse(p.answer.isVisible())
        self.assertEqual(p.answer.toPlainText(), '')
        self.assertFalse(p.source.isVisible() or p.occurrence.isVisible())
        self.assertEqual(p.source.text() + p.source.toolTip() + p.cover_title.toolTip(), '')
        self.assertFalse(p.original.isVisible() or p.original.isEnabled())
        self.assertEqual(p.stage.currentIndex(), 0)
        for button in (p.audio, p.toggle, p.stop_button):
            self.assertEqual(button.isVisible(), listening)
            self.assertEqual(button.isEnabled(), listening)
        self.assertTrue(all(not button.isEnabled() for button, _ in p.grades))
        self.assertFalse(p.player.isPlaying() or p.buffer.isOpen())
        self.assertTrue(p.player.source().isEmpty())
        self.assertIsNone(p.pending)

    def test_switch_conceals_previous_answer_and_stops_audio_without_grading(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        self.seed(sound=True)
        p = self.page
        before, card = self.schedule(), p.selected_id
        self.assertEqual([p.question_type.itemText(i) for i in range(p.question_type.count())],
                         ['默认练习', '日译中', '中译日', '读音', '听音辨义', '挖空', '混合练习'])
        for kind, prompt, hidden in ((2, '车站', '駅'), (3, '駅', 'えき'), (1, '駅', '车站')):
            with self.subTest(kind=kind):
                p.question_type.setFocus()
                p.question_type.setCurrentIndex(kind)
                self.assertEqual(p.selected_id, card)
                self.assertEqual(p.question.kind, kind)
                self.assertIn(prompt, p.prompt.toPlainText())
                visible = p.prompt.toPlainText() + p.kind.text() + p.study_hint.text() + p.cover_title.text()
                for value in (hidden, '答案专用笔记', '测试来源'):
                    self.assertNotIn(value, visible)
                QTest.keyClick(self.window.focusWidget(), Qt.Key_Space)
                p.toggle_clip()
                p.replay(False)
                p.replay(True)
                self.concealed()
                QTest.keyClick(self.window.focusWidget(), Qt.Key_Return)
                self.assertTrue(p.answer.isVisible())
                self.assertIn(hidden, p.answer.toPlainText())
                self.assertIn('测试来源', p.source.text())
                self.assertTrue(p.audio.isVisible())
                p.audio.click()
                self.wait_for(p.player.isPlaying)
                self.assertEqual(self.schedule(), before)

    def test_listening_uses_only_the_archive_and_checks_the_sentence_on_a_word_card(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        self.seed(sound=True)
        w, p = self.window, self.page
        before = self.schedule()
        p.question_type.setCurrentIndex(4)
        self.assertEqual(p.question.kind, 4)
        front = p.prompt.toPlainText() + p.study_hint.text() + p.cover_title.text() + p.cover_hint.text()
        for hidden in ('駅', 'えき', '车站', '答案专用笔记', '测试来源'):
            self.assertNotIn(hidden, front)
        p.replay(False)
        QTest.keyClick(w.focusWidget(), Qt.Key_2, Qt.KeypadModifier)
        self.concealed(listening=True)
        QTest.keyClick(w.focusWidget(), Qt.Key_Space)
        self.wait_for(p.player.isPlaying)
        self.assertIs(p.player.sourceDevice(), p.buffer)
        QTest.keyClick(w.focusWidget(), Qt.Key_Space)
        self.assertFalse(p.player.isPlaying())
        p.stop_button.click()
        self.concealed(listening=True)
        p.audio.click()
        self.wait_for(p.player.isPlaying)
        self.assertIs(p.player.sourceDevice(), p.buffer)
        QTest.keyClick(w.focusWidget(), Qt.Key_Enter, Qt.KeypadModifier)
        lines = p.answer.toPlainText().splitlines()
        self.assertLess(lines.index('到车站了。'), lines.index('车站'))
        self.assertIn('駅に着いた。', lines)
        self.assertIn('测试来源', p.source.text())
        p.original.click()
        self.assertTrue(p.player.source().isLocalFile())
        p.question_type.setCurrentIndex(5)
        self.concealed()
        self.assertEqual(p.question.kind, 5)
        self.assertIn('＿＿＿に着いた。', p.prompt.toPlainText())
        self.assertNotIn('駅', p.prompt.toPlainText())
        p.replay(True)
        QTest.keyClick(w.focusWidget(), Qt.Key_Space)
        self.concealed()
        p.reveal.click()
        self.assertIn('駅に着いた。', p.answer.toPlainText())
        self.assertEqual(self.schedule(), before)

    def test_missing_original_and_late_audio_after_leaving_or_switching(self):
        self.seed(sound=True, word=None)
        w, p = self.window, self.page
        with p.db:
            p.db.execute('UPDATE cards SET source=?', (str(self.folder / 'missing.wav'),))
        p.refresh()
        p.question_type.setCurrentIndex(4)
        self.concealed(listening=True)
        p.audio.click()
        self.wait_for(p.player.isPlaying)
        self.assertIs(p.player.sourceDevice(), p.buffer)
        w.nav['library'].click()
        self.assertFalse(p.player.isPlaying() or p.buffer.isOpen())
        w.nav['review'].click()
        self.assertEqual(p.question.kind, 4)
        self.concealed(listening=True)
        p.audio.click()
        p.question_type.setCurrentIndex(1)
        self.app.processEvents()
        self.concealed()
        self.assertEqual(self.log(), [])

    def test_unusable_sound_translation_or_cloze_falls_back_to_text(self):
        self.seed(sound=True)
        p = self.page
        before = self.schedule()
        wav = p.card['sound']
        for kind, sound, zh, line in ((4, b'', '到车站了。', '駅に着いた。'),
                                      (4, b'RIFF', '到车站了。', '駅に着いた。'),
                                      (4, wav, '', '駅に着いた。'),
                                      (5, wav, '从车站到车站。', '駅から駅まで。'),
                                      (5, wav, '车站。', '駅。')):
            with self.subTest(kind=kind, size=len(sound), line=line):
                with p.db:
                    p.db.execute('UPDATE cards SET sound=?,zh=?,line=?', (sound, zh, line))
                p.refresh()
                p.question_type.setCurrentIndex(kind)
                self.assertEqual(p.question.kind, 0)
                self.assertIn('默认练习', p.study_hint.text() + p.kind.text())
                self.assertIn('駅', p.prompt.toPlainText())
                p.toggle_clip()
                self.concealed()
                p.reveal.click()
                self.assertIn(line, p.answer.toPlainText())
                if sound != wav:
                    self.assertFalse(p.audio.isEnabled())
                    p.original.click()
                    self.wait_for(p.player.isPlaying)
                    self.assertTrue(p.player.source().isLocalFile())
                    p.stop_button.click()
                self.assertEqual(self.schedule(), before)

    def test_mixed_without_eligible_kinds_still_allows_text_practice(self):
        self.seed(word=None)
        p = self.page
        with p.db:
            p.db.execute("UPDATE cards SET zh=''")
        p.refresh()
        with patch('review_ui.choice') as draw:
            p.question_type.setCurrentIndex(6)
            draw.assert_not_called()
        self.assertEqual(p.question.kind, 0)
        self.assertIn('駅に着いた。', p.prompt.toPlainText())
        self.assertIn('默认练习', p.study_hint.text() + p.kind.text())
        self.concealed()
        p.reveal.click()
        self.assertTrue(p.answer.isVisible())
        self.assertEqual(self.log(), [])

    def test_refresh_conceals_a_new_mixed_question_on_the_same_card(self):
        self.seed(sound=True)
        p = self.page
        card, before = p.selected_id, self.schedule()
        with patch('review_ui.choice', side_effect=[4, 2]) as draw:
            p.question_type.setCurrentIndex(6)
            p.reveal.click()
            self.assertTrue(p.answer.isVisible())
            # A data correction can make listening unavailable at the next refresh.
            with p.db:
                p.db.execute("UPDATE cards SET zh='' WHERE id=?", (card,))
            p.future = 1
            p.check_due()
            self.assertEqual(p.selected_id, card)
            self.assertNotIn(4, draw.call_args.args[0])
            self.assertEqual(p.question.kind, 2)
            self.assertEqual(p.prompt.toPlainText(), '车站')
            self.concealed()
            self.assertEqual(self.schedule(), before)

    def test_mixed_keeps_question_until_rating_and_only_grades_current_example(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        self.seed(2, sound=True)
        w, p = self.window, self.page
        first, other = p.ids
        # A second occurrence of the same word becomes due during the first question.
        with p.db:
            p.db.execute('UPDATE cards SET due=?,sound=? WHERE id=?', (int(time.time())+60, b'', other))
        p.refresh()
        with patch('review_ui.choice', side_effect=[4, 5]) as draw:
            p.question_type.setCurrentIndex(6)
            self.assertIn(4, draw.call_args.args[0])
            self.assertEqual(p.question.kind, 4)
            self.assertIn('听音辨义', p.cover_title.text())
            p.refresh()
            p.question_type.setCurrentIndex(2)
            p.question_type.setCurrentIndex(6)
            p.reveal.click()
            w.nav['library'].click()
            w.nav['review'].click()
            self.assertEqual(p.question_type.currentIndex(), 6)
            self.concealed(listening=True)
            p.reveal.click()
            with p.db:
                p.db.execute('UPDATE cards SET due=0 WHERE id=?', (other,))
            p.future = 1
            p.check_due()
            self.assertEqual(p.ids, [first, other])
            self.assertTrue(p.answer.isVisible())
            self.assertEqual(p.question.kind, 4)
            draw.assert_called_once()
            self.assertEqual(self.log(), [])
            original = tuple(p.db.execute('SELECT * FROM cards WHERE id=?', (other,)).fetchone())
            QTest.keyClick(w.focusWidget(), Qt.Key_2, Qt.KeypadModifier)
            QTest.keyClick(w.focusWidget(), Qt.Key_2, Qt.KeypadModifier)
            self.assertEqual(self.log(), [(first, 2)])
            self.assertEqual(p.selected_id, other)
            self.assertEqual(tuple(p.card), original)
            self.assertNotIn(4, draw.call_args.args[0])
            self.assertIn(5, draw.call_args.args[0])
            self.assertEqual(p.question.kind, 5)
            self.assertIn('挖空', p.cover_title.text())
            self.concealed()
            QTest.keyClick(w.focusWidget(), Qt.Key_Return)
            QTest.keyClick(w.focusWidget(), Qt.Key_1)
            self.assertEqual(self.log(), [(first, 2), (other, 3)])
            self.assertEqual(p.completed, 2)
            self.assertIsNone(p.card)

    def test_one_answer_per_key_on_both_keyboards(self):
        from PySide6.QtCore import QEvent, Qt
        from PySide6.QtGui import QKeyEvent
        from PySide6.QtTest import QTest

        self.seed(8)
        w, p = self.window, self.page
        expected = []
        for enter, mod in ((Qt.Key_Return, Qt.NoModifier), (Qt.Key_Enter, Qt.KeypadModifier)):
            for key, grade in ((Qt.Key_1, 3), (Qt.Key_2, 2), (Qt.Key_3, 1), (Qt.Key_4, 0)):
                with self.subTest(key=key, modifier=mod):
                    p.question_type.setCurrentIndex(1 + len(expected) % 3)
                    card = p.selected_id
                    self.concealed()
                    QTest.keyClick(w.focusWidget(), key, mod)
                    self.concealed()
                    self.assertEqual(p.selected_id, card)
                    self.assertEqual(self.log(), expected)
                    QTest.keyClick(w.focusWidget(), enter, mod)
                    self.assertTrue(p.answer.isVisible())
                    p.answer.setFocus()
                    self.app.sendEvent(p.answer, QKeyEvent(QEvent.KeyPress, key, mod, '', True))
                    self.assertEqual(self.log(), expected)
                    QTest.keyClick(p.answer, key, mod)
                    expected.append((card, grade))
                    QTest.keyClick(w.focusWidget(), key, mod)
                    self.assertEqual(self.log(), expected)
                    self.assertNotIn(card, p.ids)
                    self.assertEqual(p.completed, len(expected))
        self.assertIsNone(p.card)
        p.question_type.setCurrentIndex(3)
        self.assertFalse(p.reveal.isVisible())
        self.assertFalse(p.answer.toPlainText())
        self.assertEqual(self.log(), expected)

    def test_input_focus_never_rates_or_reveals(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox

        self.seed()
        p = self.page
        p.question_type.setCurrentIndex(2)
        # Use real child editors so ignored keys can propagate to the page as usual.
        for widget in (QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox):
            editor = widget(p)
            editor.show()
            editor.setFocus()
            QTest.keyClick(editor, Qt.Key_Return)
            self.assertTrue(p.reveal.isVisible())
            p.reveal.click()
            editor.setFocus()
            QTest.keyClick(editor, Qt.Key_1)
            QTest.keyClick(editor, Qt.Key_2, Qt.KeypadModifier)
            text = editor.text() if hasattr(editor, 'text') else editor.toPlainText()
            self.assertIn('12', text)
            self.assertEqual(self.log(), [])
            self.assertTrue(p.answer.isVisible())
            editor.hide()
            p.question_type.setCurrentIndex(1 if p.question_type.currentIndex() == 2 else 2)
        p.reveal.click()
        p.question_type.setFocus()
        QTest.keyClick(p.question_type, Qt.Key_2, Qt.KeypadModifier)
        self.assertEqual(self.log(), [])

    def test_sentence_fallback_and_original_listening(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        self.seed(sound=True, word=None)
        p = self.page
        self.assertEqual(p.question_type.currentIndex(), 0)
        self.assertIn('听一句原声', p.prompt.toPlainText())
        QTest.keyClick(self.window.focusWidget(), Qt.Key_Space)
        self.wait_for(p.player.isPlaying)
        p.question_type.setCurrentIndex(3)
        self.assertEqual(p.question.kind, 0)
        self.assertIn('默认练习', p.study_hint.text() + p.kind.text())
        self.assertIn('駅に着いた。', p.prompt.toPlainText())
        self.concealed()
        p.reveal.click()
        self.assertIn('到车站了。', p.answer.toPlainText())
        p.question_type.setCurrentIndex(0)
        self.assertTrue(p.reveal.isVisible())
        self.assertIn('听一句原声', p.prompt.toPlainText())
        self.assertEqual(self.log(), [])

    def test_same_window_keeps_choice_but_new_window_starts_in_original_mode(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        self.seed(word=('駅', '', '駅', '名词', '车站'))
        w, p = self.window, self.page
        p.question_type.setCurrentIndex(3)
        self.assertEqual(p.question.kind, 0)
        self.concealed()
        p.question_type.setCurrentIndex(2)
        p.reveal.click()
        p.choose_mode(1)
        self.assertFalse(p.question_type.isVisible())
        self.assertIn('车站', p.answer.toPlainText())
        p.choose_mode(review.STUDY)
        self.assertEqual(p.question_type.currentIndex(), 2)
        self.concealed()
        p.reveal.click()
        w.nav['library'].click()
        w.shelf.continue_top()
        self.wait_for(lambda: w.player.duration() > 0)
        w.lines.setFocus()
        QTest.keyClick(w.lines, Qt.Key_Right)
        self.assertEqual(w.lines.currentRow(), 1)
        self.wait_for(w.player.isPlaying)
        QTest.keyClick(w.lines, Qt.Key_Space)
        self.assertFalse(w.player.isPlaying())
        w.nav['review'].click()
        self.assertEqual(p.question_type.currentIndex(), 2)
        self.assertIn('车站', p.prompt.toPlainText())
        self.concealed()
        self.assertEqual(self.log(), [])
        self.assertTrue(w.close())
        fresh = self.launch()
        fresh.nav['review'].click()
        self.assertEqual(fresh.collection.question_type.currentIndex(), 0)
        self.assertTrue(fresh.collection.reveal.isVisible())
