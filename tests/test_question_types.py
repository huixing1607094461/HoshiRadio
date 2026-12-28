"""Fronts for synthetic cards, without a window, a dictionary or a study library."""
from contextlib import closing
from pathlib import Path
import sqlite3
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import review354 as review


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
        self.assertEqual(review.QUESTION_TYPES, ('默认练习', '日译中', '中译日', '读音'))
        for card in (self.word, self.sentence, dict(word='', line='明日は晴れる。')):
            self.assertEqual(review.question(card), review.Question(0, '', ''))
            self.assertTrue(review.available(card, 0))
        for kind in (-1, 4, None, '中译日', True, False, 0.0):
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
