"""Synthetic card fronts, in-memory clips and the local tokenizer, no study library."""
from contextlib import closing
import io
from pathlib import Path
import sqlite3
import sys
import unittest
from unittest.mock import patch
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import review354 as review


def recording(frames=800, channels=1):
    buffer = io.BytesIO()
    with wave.open(buffer, 'wb') as stream:
        stream.setparams((channels, 2, 16000, 0, 'NONE', ''))
        stream.writeframes(b'\x00\x00' * frames * channels)
    return buffer.getvalue()


class QuestionTypes(unittest.TestCase):
    def setUp(self):
        self.word = dict(word='食べた', kana='たべた', base='食べる', meaning='吃了',
                         line='ご飯を食べた。', zh='我吃了饭。', note='解说', days=7, due=42)
        self.sentence = dict(word='', line='明日は晴れる。', zh='明天会放晴。', sound=b'clip')

    def fallback(self, card, kind):
        front = review.question(card, kind)
        self.assertEqual((front.kind, front.prompt), (0, ''))
        self.assertTrue(front.hint)
        self.assertFalse(review.available(card, kind))

    def test_default_keeps_original_word_sentence_and_audio_behavior(self):
        self.assertEqual(review.QUESTION_TYPES,
                         ('默认练习', '日译中', '中译日', '读音', '听音辨义', '挖空', '混合练习'))
        for card in (self.word, self.sentence, dict(word='', line='明日は晴れる。')):
            self.assertEqual(review.question(card), review.Question(0, '', ''))
            self.assertTrue(review.available(card, 0))
        for kind in (-1, 7, None, '中译日', True, False, 0.0):
            self.fallback(self.word, kind)

    def test_front_contains_only_the_selected_saved_side(self):
        for card, kind, prompt, hidden in (
                (self.word, 1, '食べた', ('たべた', '食べる', '吃了', 'ご飯', '我吃了饭', '解说')),
                (self.word, 2, '吃了', ('食べた', 'たべた', '食べる', 'ご飯', '我吃了饭', '解说')),
                (self.word, 3, '食べた', ('たべた', '食べる', '吃了', 'ご飯', '我吃了饭', '解说')),
                (self.sentence, 1, '明日は晴れる。', ('明天会放晴',)),
                (self.sentence, 2, '明天会放晴。', ('明日は晴れる',))):
            with self.subTest(kind=kind, prompt=prompt):
                front = review.question(card, kind)
                self.assertEqual((front.kind, front.prompt), (kind, prompt))
                self.assertTrue(front.hint)
                self.assertTrue(review.available(card, kind))
                for answer in hidden:
                    self.assertNotIn(answer, front.prompt + front.hint)

    def test_reverse_refuses_annotated_answers_base_forms_and_bilingual_examples(self):
        for gloss in ('吃了（食べた）', '吃了\n例 ご飯を食べた。', '吃了，たべた', '吃了，ﾀﾍﾞﾀ',
                      '吃饭，原形 食べる', '食べる'):
            self.fallback(self.word | dict(meaning=gloss), 2)
        for gloss in ('去学校', '学 校', '学・校', '学\u200b校', '校园（學校）学校'):
            self.fallback(dict(word='学校', meaning=gloss), 2)
        self.fallback(dict(word='生徒', base='学生', meaning='中学生'), 2)
        self.fallback(dict(word='', line='東京。', zh='今天去東 京！'), 2)
        self.fallback(dict(word='猫', meaning='猫。'), 1)
        self.assertEqual(review.question(dict(word='学校', meaning='学习场所'), 2).prompt, '学习场所')

    def test_reading_requires_a_hidden_kana_answer_for_a_word(self):
        self.fallback(self.sentence | dict(kana='あしたははれる'), 3)
        for word, kana in (('食べた', ''), ('食べた', '   '), ('食べた', '读音待核'),
                           ('食べた', '食べた'), ('食べた', 'tabeta'), ('食べた', 'たべた？'),
                           ('学校', 'ー'), ('学校', 'がっこう／がくえん'), ('学校（がっこう）', 'がっこう'),
                           ('学校ガッコウ', 'がっこう'), ('学校', None), ('カメラ', 'かめら'),
                           ('は', 'わ'), ('かな', 'かな'), ('かな', 'カナ')):
            with self.subTest(word=word, kana=kana):
                self.fallback(dict(word=word, kana=kana), 3)
        for word, kana in (('学校', 'がっこう'), ('大丈夫', 'ダイジョウブ'), ('飲んだ', 'のんだ')):
            self.assertEqual(review.question(dict(word=word, kana=kana), 3).prompt, word)

    def test_missing_answers_do_not_borrow_a_sentence_or_another_field(self):
        for card in (None, {}, {'word': ''}, self.word | dict(meaning=''), self.word | dict(meaning=7),
                     self.sentence | dict(zh='', meaning='另一个词义'), self.sentence | dict(zh='待核对'),
                     self.sentence | dict(line='…'), dict(word='犬', meaning='dog'),
                     dict(word='犬', meaning='   '), dict(word='犬', meaning='…')):
            for kind in (1, 2):
                self.fallback(card, kind)
        self.assertFalse(review.available(None, 0))

    def test_sqlite_rows_stay_read_only_and_do_not_need_scheduling_or_a_dictionary(self):
        with closing(sqlite3.connect(':memory:')) as db:
            db.row_factory = sqlite3.Row
            card = db.execute("SELECT ' 食べた ' word,'たべた' kana,' 吃了 ' meaning, 7 days,42 due").fetchone()
            before = dict(card)
            with patch.object(review, '_dictionary', side_effect=AssertionError), \
                    patch.object(review, 'grade_card', side_effect=AssertionError):
                self.assertEqual([review.question(card, k).prompt for k in (1, 2, 3, 2, 0)],
                                 ['食べた', '吃了', '食べた', '吃了', ''])
                self.assertEqual(dict(card), before)
                self.assertEqual(db.total_changes, 0)

    def test_listening_uses_whole_clip_translation_and_never_shows_it_on_front(self):
        for card in (self.word, self.sentence, dict(zh='听懂了。')):
            card = card | dict(sound=recording(channels=2), source='hidden.mp4')
            self.assertTrue(review.has_audio(card))
            self.assertEqual(review.listening_answer(card), card['zh'])
            front = review.question(card, review.LISTENING)
            self.assertEqual(front.kind, 4)
            self.assertIn('空格', front.hint)
            for name in ('word', 'kana', 'meaning', 'line', 'zh', 'source'):
                if card.get(name):
                    self.assertNotIn(card[name], front.prompt + front.hint)

    def test_word_translation_does_not_describe_an_entire_sentence(self):
        card = self.word | dict(sound=recording())
        for zh in ('', None, '待核对…', '暂无中文字幕', '...!', 'not translated', 'ご飯を食べた。', '吃了ご飯'):
            self.fallback(card | dict(zh=zh), review.LISTENING)
        for line in ('食べた', '食べた。'):
            only_word = card | dict(line=line, zh='')
            self.assertEqual(review.listening_answer(only_word), '吃了')
            self.assertTrue(review.available(only_word, review.LISTENING))
        self.fallback(card | dict(line='', zh=''), review.LISTENING)
        self.fallback(card | dict(line='食べたよ。', zh=''), review.LISTENING)

    def test_missing_empty_or_corrupt_clip_does_not_disable_text_questions(self):
        wav = recording()
        for blob in (None, '', b'', b'RIFF' + b'0' * 128, recording(0), wav[:12], wav[:-1],
                     wav[:24] + bytes(4) + wav[28:], wav[:40] + (1610).to_bytes(4, 'little') + wav[44:]):
            card = self.word | dict(sound=blob, source='unread.wav')
            self.assertFalse(review.has_audio(card))
            self.fallback(card, review.LISTENING)
            self.assertEqual(review.available_kinds(card), (1, 2, 3, 5))

    def test_cloze_only_replaces_the_exact_saved_surface(self):
        for word, line, expected in (
                ('駅', '駅に着いた。', '＿＿＿に着いた。'),
                ('食べた', '昨日、ご飯を食べたよ。', '昨日、ご飯を＿＿＿よ。'),
                ('食べ', 'ご飯を食べた。', 'ご飯を＿＿＿た。'),
                ('飲んでいます', 'お茶を飲んでいます。', 'お茶を＿＿＿。'),
                ('東京', '  東京に行きました！', '  ＿＿＿に行きました！')):
            card = dict(word=word, line=line, meaning='隐藏的释义', zh='隐藏的译文')
            with self.subTest(word=word):
                front = review.question(card, review.CLOZE)
                self.assertEqual((front.kind, front.prompt), (5, expected))
                self.assertEqual(front.prompt.replace('＿＿＿', word), line)
                for secret in (word, '隐藏的释义', '隐藏的译文'):
                    self.assertNotIn(secret, front.prompt + front.hint)

    def test_cloze_declines_ambiguous_or_disclosed_answers(self):
        for word, line in (
                ('食べる', 'ご飯を食べた。'), ('食べた', '食べた。'), ('食べ', '食べている。'),
                ('た', 'ご飯を食べた。'), ('東京', '東京大学に行った。'), ('食', 'パンを食べた。'),
                ('駅', '駅。次の文です。'), ('駅', '駅\n着いた。'), ('駅', '駅から駅まで歩いた。'),
                ('駅', '駅（えき）に着いた。'), ('猫', '猫とネコがいる。'),
                ('食べた', 'ご飯を食べた。明日も食べる。'), ('食べた', 'ご飯を食べた。たべるの？'),
                ('行った', '学校に行った。昨日もいった。'), ('カメラ', 'カメラとｶﾒﾗを買った。'),
                ('駅', '駅に着いた。＿＿＿'), ('', '駅に着いた。')):
            with self.subTest(word=word, line=line):
                self.fallback(dict(word=word, line=line), review.CLOZE)
        for mismatch in (dict(base='見る'), dict(kana='よんだ'), dict(pos='名词')):
            self.fallback(self.word | mismatch, review.CLOZE)
        with patch.object(review, '_dictionary', side_effect=RuntimeError):
            self.fallback(self.word, review.CLOZE)
            self.assertEqual(review.available_kinds(self.word), (1, 2, 3))

    def test_mixed_candidates_use_only_this_card_without_mutation(self):
        sound = recording()
        tokenizer = review._dictionary().tokenizer()
        with patch.object(review, '_dictionary', side_effect=AssertionError), \
                patch.object(review, 'grade_card', side_effect=AssertionError):
            for card, expected in (
                    (self.word | dict(sound=sound), (1, 2, 3, 4, 5)),
                    (self.sentence | dict(sound=sound), (1, 2, 4)),
                    (dict(zh='听懂了。', sound=sound), (4,)),
                    (dict(word='駅', line='駅に着いた。'), (5,)),
                    (dict(word='駅', kana='えき'), (3,)),
                    (dict(word='駅'), ()), ({}, ())):
                before = dict(card)
                self.assertEqual(review.available_kinds(card, tokenizer), expected)
                self.assertEqual(review.available(card, review.MIXED, tokenizer), bool(expected))
                self.assertIn(review.question(card, review.MIXED, tokenizer).kind, expected or (0,))
                self.assertEqual(card, before)

    def test_legacy_sqlite_rows_with_and_without_the_audio_column(self):
        with closing(sqlite3.connect(':memory:')) as db:
            db.row_factory = sqlite3.Row
            columns = "SELECT '駅' word, 'えき' kana, '駅に着いた。' line, '到车站了。' zh, '车站' meaning"
            row = db.execute(columns).fetchone()
            self.assertEqual(review.available_kinds(row), (1, 2, 3, 5))
            row = db.execute(columns + ', ? sound', (recording(),)).fetchone()
            self.assertEqual(review.available_kinds(row), (1, 2, 3, 4, 5))
            self.assertEqual(db.total_changes, 0)
