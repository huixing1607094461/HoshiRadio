"""Japanese dictation hints with synthetic text and the offline Windows dialog."""
import sys
import unittest
from unittest.mock import patch

import test_dictation421 as previous
import test_library as library
from dictation_diff import Hint, compare


class JapaneseHints(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import sudachipy
        cls.tokenizer = sudachipy.Dictionary().tokenizer()

    def check(self, typed, expected, *kinds):
        hints = compare(typed, expected, self.tokenizer)
        self.assertIsInstance(hints, tuple)
        self.assertEqual({h.kind for h in hints}, set(kinds), hints)
        for h in hints:
            self.assertIsInstance(h, Hint)
            for value in (h.kind, h.typed, h.expected, h.tip):
                self.assertIsInstance(value, str)
            self.assertTrue(h.tip.strip())
        return hints

    def test_empty_width_script_and_combining_marks(self):
        self.check(' \n　', 'きって', '未输入')
        for typed, expected in (
                ('食べる', '食べる'), (' きっ\nて。', 'キッテ！'),
                ('ｺｰﾋｰ', 'コーヒー'), ('か\u3099っこう', 'がっこう')):
            with self.subTest(typed=typed):
                self.check(typed, expected, '一致')

    def test_same_reading_with_and_without_kanji(self):
        for typed, expected in (
                ('たべる', '食べる'), ('食べる', 'たべる'), ('ごはんをたべた。', 'ご飯を食べた。')):
            with self.subTest(typed=typed):
                self.check(typed, expected, '合理异写')

    def test_homophones_ambiguous_readings_and_unknown_characters(self):
        for typed, expected in (
                ('橋', '箸'), ('言った', '行った'), ('わたし', '私'), ('あした', '明日'),
                ('𠮷㐂', 'よしき'), ('食べた', '食べる')):
            with self.subTest(typed=typed):
                self.check(typed, expected, '自行核对')

    def test_particles_need_word_boundaries(self):
        for typed, expected in (
                ('学校に行く', '学校へ行く'), ('学校え行く', '学校へ行く'),
                ('私は行く', '私が行く'), ('本お読む', '本を読む'),
                ('学校行く', '学校へ行く'), ('学校へ行く', '学校行く')):
            with self.subTest(typed=typed, expected=expected):
                self.check(typed, expected, '助词')
        self.check('こんにちわ', 'こんにちは', '自行核对')

    def test_direction_of_missing_and_extra_small_tsu(self):
        missing, = self.check('きて', 'きって', '促音')
        extra, = self.check('きって', 'きて', '促音')
        self.assertEqual((missing.typed, missing.expected), ('', 'っ'))
        self.assertEqual((extra.typed, extra.expected), ('っ', ''))

    def test_vowel_length_and_small_kana(self):
        for typed, expected, kind in (
                ('コヒー', 'コーヒー', '长音'), ('おばさん', 'おばあさん', '长音'),
                ('おきい', 'おおきい', '长音'), ('きつて', 'きって', '促音'),
                ('き', 'きょ', '拗音'), ('りゆう', 'りゅう', '拗音'),
                ('きやく', 'きゃく', '拗音'), ('びよういん', 'びょういん', '拗音')):
            with self.subTest(typed=typed):
                self.check(typed, expected, kind)
                self.check(expected, typed, kind)

    def test_independent_differences_in_one_utterance(self):
        self.check('コヒーがきようかてきて', 'コーヒーをきょうかってきて', '长音', '助词', '拗音', '促音')
        self.check('学校に行く', 'がっこうへいく', '合理异写', '助词')

    def test_adjacent_yoon_and_sokuon(self):
        for typed, expected in (('ちよと', 'ちょっと'), ('ちょっと', 'ちよと')):
            with self.subTest(typed=typed):
                self.check(typed, expected, '拗音', '促音')

    def test_adjacent_unconfirmed_reading_does_not_hide_particle(self):
        for typed, expected, pair in (
                ('みずおのむ', '水を飲む', ('お', 'を')), ('とうきょうえいこう', '東京へ行こう', ('え', 'へ'))):
            with self.subTest(typed=typed):
                hints = compare(typed, expected, self.tokenizer)
                self.assertEqual([(h.typed, h.expected) for h in hints if h.kind == '助词'], [pair])
                self.assertNotIn('一致', [h.kind for h in hints])

    def test_no_dictionary_or_excessive_length(self):
        class Unavailable:
            def tokenize(self, text):
                raise OSError('offline dictionary not available')

        self.assertEqual([h.kind for h in compare('たべる', '食べる', Unavailable())], ['自行核对'])
        self.assertEqual([h.kind for h in compare('たべる', '食べる')], ['自行核对'])
        self.assertEqual([h.kind for h in compare('きて', 'きって')], ['促音'])
        self.check('き'*385, 'き', '自行核对')
        self.check('き', 'き'*385, '自行核对')
        self.check('㌕'*180, 'き', '自行核对')


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class HintDialog(library.Fixtures):
    launch = library.Interface.launch
    wait_for = library.Interface.wait_for
    start = previous.Dictation.start
    close_dialog = previous.Dictation.close_dialog

    def setUp(self):
        super().setUp()
        from Hasu import QApplication
        self.app = QApplication.instance() or QApplication([])
        self.enterContext(patch('workspace35.HOME', self.home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.home/'fake.dpapi'))
        library.write(self.folder/'edits.json', {'0|こんにちは。': 'きって', '4|ご飯を食べた。': '食べる'})
        self.w = self.launch()
        self.addCleanup(self.close_dialog)
        self.w.shelf.continue_top()
        self.wait_for(lambda: self.w.player.duration() > 0)

    def assert_hidden(self, d):
        self.assertEqual(d.reference.toPlainText(), '')
        self.assertEqual(d.hints.toPlainText(), '')
        self.assertFalse(d.hints.isVisible())
        self.assertFalse(d.hint_title.isVisible())

    def test_reveal_direction_and_ime_refresh_leave_saved_text_untouched(self):
        from PySide6.QtGui import QInputMethodEvent
        path = self.folder/'edits.json'
        edits = path.read_bytes()
        self.assertFalse(self.w.db_path.exists())
        d = self.start()
        d.input.setPlainText('きて')
        self.assert_hidden(d)
        d.reveal.click()
        self.assertTrue(d.hints.isVisible() and d.hints.isReadOnly())
        self.assertIn('不计分', d.hint_title.text())
        hint = d.hints.toPlainText()
        self.assertIn('促音', hint)
        self.assertIn('我的「未写」', hint)
        self.assertIn('原句「っ」', hint)
        cursor = d.input.textCursor()
        cursor.setPosition(1)
        d.input.setTextCursor(cursor)
        self.app.sendEvent(d.input, QInputMethodEvent('っ', []))
        self.assertEqual(d.input.toPlainText(), 'きて')
        event = QInputMethodEvent()
        event.setCommitString('っ')
        self.app.sendEvent(d.input, event)
        self.assertEqual(d.hints.toPlainText(), '')
        self.wait_for(lambda: '一致' in d.hints.toPlainText())
        self.assertNotIn('促音', d.hints.toPlainText())
        self.assertEqual((d.input.toPlainText(), d.reference.toPlainText()), ('きって', 'きって'))
        d.close()
        self.assertEqual(d.hints.toPlainText(), '')
        self.assertEqual(path.read_bytes(), edits)
        self.assertFalse(self.w.db_path.exists())

    def test_pending_input_cannot_reveal_hidden_or_next_line(self):
        from PySide6.QtTest import QTest
        d = self.start()
        d.reveal.click()
        self.assertIn('未输入', d.hints.toPlainText())
        d.input.setPlainText('きて')
        d.reveal.click()
        self.assert_hidden(d)
        QTest.qWait(260)
        self.assert_hidden(d)
        d.reveal.click()
        self.assertIn('促音', d.hints.toPlainText())
        d.input.setPlainText('きって')
        d.next.click()
        self.assert_hidden(d)
        QTest.qWait(260)
        self.assert_hidden(d)
        d.input.setPlainText('たべる')
        d.reveal.click()
        self.assertIn('合理异写', d.hints.toPlainText())
        self.assertEqual(d.reference.toPlainText(), '食べる')
        d.previous.click()
        self.assertEqual(d.input.toPlainText(), 'きって')
        self.assert_hidden(d)

    def test_source_change_discards_hints_even_if_refresh_is_pending(self):
        d = self.start()
        d.input.setPlainText('きて')
        d.reveal.click()
        self.assertIn('促音', d.hints.toPlainText())
        d.input.setPlainText('きって')
        shown = []
        d.hints.textChanged.connect(lambda: shown.append(d.hints.toPlainText()))
        self.w.edit.setText('変更後')
        self.w.correct()
        self.wait_for(lambda: not d.input.isEnabled())
        self.assertFalse(any(shown))
        self.assert_hidden(d)

    def test_missing_audio_and_long_input_allow_manual_comparison(self):
        with patch.object(self.w, 'wav', self.folder/'missing.wav'):
            d = self.start()
            draft = '<例>'*200
            d.input.setPlainText(draft)
            d.reveal.click()
            self.assertIn('音频', d.message.text())
            self.assertIn('自行核对', d.hints.toPlainText())
            self.assertEqual((d.input.toPlainText(), d.reference.toPlainText()), (draft, 'きって'))
            d.close()
