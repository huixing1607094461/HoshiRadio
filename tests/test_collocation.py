"""Only synthetic cards and the application's local Sudachi dictionary."""
from contextlib import closing
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import review354 as review


class Collocation(unittest.TestCase):
    def test_saved_tokens_and_selected_forms_from_local_analyzer(self):
        from practice import Practice, tokenize
        from word_forms import selection_key

        practice = Practice()
        practice.db_path = Path(self.enterContext(tempfile.TemporaryDirectory())) / 'cards.sqlite3'
        tokenizer = review._dictionary().tokenizer()
        expected = {}
        for line, form, phrase in (
                ('昨日、ご飯を食べたよ。', '食べた', 'ご飯を食べた'),
                ('パンを食べます。', '食べます', 'パンを食べます'),
                ('お茶を飲んでいます。', '飲んでいます', 'お茶を飲んでいます'),
                ('学校に行きました！', '行きました', '学校に行きました')):
            words = tokenize(tokenizer, line, {})
            clicked = next(w for w in words if w[3].startswith('动词'))
            noun = next(w for w in words if w[3] == '名词' and w[0] in phrase)
            normalized, parts = [], []
            selected = tokenize(tokenizer, form, {}, normalized, parts)
            whole, _, _ = selection_key(form, parts, selected, normalized)
            for word in (clicked, noun, whole):
                practice.save_card('manual', '', 0, 0, line, '', '', b'', word)
                expected[line, word[0]] = phrase
        with closing(practice.connect_cards()) as db:
            rows = review.entries(db)
            self.assertEqual(len(rows), 12)
            for row in rows:
                self.assertEqual(review.collocation(row, tokenizer), expected[row['line'], row['word']])
            self.assertEqual(db.total_changes, 0)

    def test_stored_surface_and_inflections_are_verbatim(self):
        for word, line, expected in (
                ('食べた', '昨日、ご飯を食べたよ。', 'ご飯を食べた'),
                ('食べます', 'パンを食べます。', 'パンを食べます'),
                ('食べ', 'ご飯を食べたくなかった。', 'ご飯を食べたくなかった'),
                ('ご飯', '私はご飯を食べました！', 'ご飯を食べました'),
                ('飲ん', 'お茶を飲んでいます。', 'お茶を飲んでいます'),
                ('聞い', 'ラジオを聞いていた。次は何？', 'ラジオを聞いていた'),
                ('降っ', '雨が降っているね。', '雨が降っている'),
                ('映画', '面白い映画！', '面白い映画'),
                ('話', '昨日の話。', '昨日の話'),
                ('眠っ', 'ぐっすり眠った。', 'ぐっすり眠った'),
                ('走っ', '速く走ってください。', '速く走ってください')):
            with self.subTest(line=line):
                phrase = review.collocation(dict(word=word, line=line))
                self.assertEqual(phrase, expected)
                self.assertIn(phrase, line)
                self.assertIn(word, phrase)

    def test_read_only_sqlite_card_and_matching_metadata(self):
        with closing(sqlite3.connect(':memory:')) as db:
            db.row_factory = sqlite3.Row
            card = db.execute("""SELECT '食べた' word, '食べる' base, '动词 · 连用形' pos,
                                 'たべた' kana, 'ご飯を食べた。' line, 9 days, 42 due""").fetchone()
            before = dict(card)
            self.assertEqual(review.collocation(card), 'ご飯を食べた')
            self.assertEqual(dict(card), before)
            self.assertEqual(db.total_changes, 0)
            for change in (dict(base='食べ物'), dict(kana='よんだ'), dict(pos='名词'), dict(pos='语法')):
                self.assertEqual(review.collocation(before | change), '')

    def test_no_ambiguous_partial_or_invented_phrases(self):
        for word, line in (
                ('食べる', 'ご飯を食べた。'), ('食', 'ご飯を食べた。'),
                ('食べた', 'ご飯を食べた。パンを食べた。'), ('東京', '東京大学に行った。'),
                ('本', '面白い本を読んだ。'), ('た', 'ご飯を食べた。'), ('を', 'ご飯を食べた。'),
                ('食べた', '食べた。'), ('食べ', '食べました。'), ('行く', '行く！'),
                ('食べた', 'ご飯を。食べた。'), ('食べた', 'ご飯を\n食べた。'),
                ('食べた', 'ご飯を、食べた。'), ('食べた', 'ご飯を「食べた」。'),
                ('食べた', 'ご飯を 食べた。'), ('ご飯', 'ご飯を食べまし'),
                ('食べ', 'ご飯を食べてしまっていなかった。'),
                ('食べた', 'ほ' * 257 + 'ご飯を食べた。')):
            with self.subTest(word=word, line=line):
                self.assertEqual(review.collocation(dict(word=word, line=line)), '')

    def test_unavailable_dictionary_and_incomplete_cards(self):
        from sudachipy.errors import SudachiError

        existing = review._dictionary().tokenizer()
        with patch.object(review, '_dictionary', side_effect=SudachiError('fixture')) as loader:
            self.assertEqual(review.collocation(dict(word='本', line='本を読んだ。'), existing), '本を読んだ')
            for card in (None, {}, dict(word='', line='本を読んだ。'), dict(word='本', line=None),
                         dict(word=1, line='本を読んだ。'), dict(word='未知', line='本を読んだ。')):
                self.assertEqual(review.collocation(card), '')
            loader.assert_not_called()
            self.assertEqual(review.collocation(dict(word='本', line='本を読んだ。')), '')
