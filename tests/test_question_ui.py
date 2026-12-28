"""Question switching and review keys in a real window backed by temporary cards."""
import sys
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

    def concealed(self):
        p = self.page
        self.assertTrue(p.reveal.isVisible())
        self.assertFalse(p.answer.isVisible())
        self.assertEqual(p.answer.toPlainText(), '')
        self.assertFalse(p.source.isVisible() or p.occurrence.isVisible())
        self.assertFalse(p.original.isVisible() or p.audio.isVisible())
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
                         ['默认练习', '日译中', '中译日', '读音'])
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
