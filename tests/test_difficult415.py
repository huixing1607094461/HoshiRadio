"""Synthetic word histories and local hints. No personal data or network access."""
from contextlib import closing
from pathlib import Path
import sqlite3
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import difficult415 as difficult
import review354 as review


def word(i, surface, kana='', meaning='', *, base='', pos='名词', line=''):
    return dict(id=i, word=surface, base=base, pos=pos, line=line, kana=kana, meaning=meaning)


class DifficultWords(unittest.TestCase):
    def setUp(self):
        self.db = self.enterContext(closing(sqlite3.connect(':memory:')))
        self.db.row_factory = sqlite3.Row
        self.db.execute("""CREATE TABLE cards(id INTEGER PRIMARY KEY,lesson,source,a,line,zh,
                           word,kana,base,pos,meaning,days DEFAULT 0,due DEFAULT 0)""")

    def add(self, card):
        with self.db:
            self.db.execute("""INSERT INTO cards(id,word,base,pos,line,kana,meaning)
                               VALUES(:id,:word,:base,:pos,:line,:kana,:meaning)""", card)

    def select(self):
        return difficult.select(self.db, review.entries(self.db))

    def rate(self, card, *grades, at=1800000000):
        for grade in grades:
            review.grade_card(self.db, card, grade, at)

    def test_old_library_is_read_only_and_does_not_infer_history_from_due(self):
        self.add(word(1, '雨'))
        with self.db:
            self.db.execute('UPDATE cards SET due=123,days=0')
        changes = self.db.total_changes
        self.assertEqual(self.select(), {})
        self.assertFalse(review.log_exists(self.db))
        self.assertEqual(self.db.total_changes, changes)

    def test_at_least_two_lows_in_five_and_one_in_last_two(self):
        self.add(word(1, '橋'))
        self.rate(1, 0)
        self.assertEqual(self.select(), {})
        self.rate(1, 3, 2, 1, 2)
        item = self.select()['橋']
        self.assertEqual(item.grades, (2, 1, 2, 3, 0))
        self.assertEqual((item.lows, item.attempts, item.low_cards), (2, 5, (1,)))
        self.rate(1, 3)
        self.assertEqual(self.select(), {})
        self.rate(1, 1, 0, 2, 3)
        self.assertEqual(self.select(), {})
        self.rate(1, 2, 2, 1)
        self.assertEqual(self.select(), {})

    def test_latest_low_not_latest_high_selects_example_and_orders_lemmas(self):
        self.add(word(1, '食べた', base='食べる', pos='动词'))
        self.add(word(2, '食べます', base='食べる', pos='动词'))
        self.add(word(3, '空'))
        self.rate(1, 0, 1)
        self.rate(2, 0)
        self.rate(3, 1, 1)
        self.rate(1, 3)
        result = self.select()
        self.assertEqual(list(result), ['空', '食べる'])
        self.assertEqual(result['食べる'].card, 2)
        self.assertEqual(result['食べる'].low_cards, (2, 1))
        self.assertEqual(result['食べる'].grades, (3, 0, 1, 0))
        self.rate(2, 1)
        self.assertEqual(list(self.select()), ['食べる', '空'])

    def test_ordered_by_timestamp_before_rowid_and_ignores_invalid_rows(self):
        self.add(word(1, '雨'))
        self.rate(1, 0, 1)
        self.rate(1, 2, 3, at=1700000000)
        with self.db:
            self.db.executemany('INSERT INTO reviews354 VALUES(?,?,?,0,0)', [
                (1, 1800000000, -1), (1, 1800000000, 9), (1, 1800000000, 0.5),
                (1, 'invalid', 2), (None, 1800000000, 2), (90, 1800000000, 0)])
        self.assertEqual(self.select()['雨'].grades, (1, 0, 3, 2))

    def test_non_words_do_not_count_even_if_their_surface_matches(self):
        for i, pos in enumerate(('名词', '语块', '语法', '表达', '句子'), 1):
            self.add(word(i, '花' if i != 5 else '', pos=pos))
            self.rate(i, 0)
            if i != 1:
                self.rate(i, 1)
        self.assertEqual(self.select(), {})
        self.rate(1, 1)
        self.assertEqual(self.select()['花'].grades, (1, 0))

    def test_removing_and_reusing_card_id_does_not_inherit_a_score(self):
        self.add(word(1, '朝'))
        self.add(word(2, '朝'))
        self.rate(1, 0)
        self.rate(2, 1)
        self.assertEqual(self.select()['朝'].card, 2)
        review.remove_card(self.db, 2)
        self.add(word(2, '朝'))
        self.assertEqual(self.select(), {})

    def test_undo_adds_and_removes_word_without_changing_other_progress(self):
        self.add(word(1, '朝', 'あさ', '早晨'))
        self.rate(1, 1)
        _, receipt = review.grade_with_undo(self.db, 1, 0, 1800000000)
        changes = self.db.total_changes
        self.assertIn('朝', self.select())
        rows = review.entries(self.db)
        difficult.detail(rows[0], rows)
        self.assertEqual(changes, self.db.total_changes)
        review.undo_grade(self.db, receipt)
        self.assertEqual(self.select(), {})
        self.rate(1, 0, 2)
        before = self.select()
        _, receipt = review.grade_with_undo(self.db, 1, 3, 1800000000)
        self.assertEqual(self.select(), {})
        review.undo_grade(self.db, receipt)
        self.assertEqual(self.select(), before)


class Comparisons(unittest.TestCase):
    def test_same_reading_preferred_and_original_card_kept_intact(self):
        target = word(1, '公園', 'こうえん', '公园')
        other = word(4, '公演', 'コウエン', '公开演出') | dict(lesson='manual', a=10, source='')
        rows = [target, word(2, '公立', '', '公立'), word(3, '講演', 'ｺｳｴﾝ'),
                word(5, '高原', 'こうげん', '高原'), other]
        result = difficult.detail(target, iter(rows))
        self.assertIs(result.other, other)
        self.assertIn('假名相同', result.reason)
        self.assertIn('遮住', result.hint)
        self.assertNotIn('音调', result.reason)
        self.assertIs(difficult.detail(target, reversed(rows)).other, other)

    def test_compare_selected_surface_reading_instead_of_inferring_the_lemma(self):
        target = word(1, '行った', 'いった', '去了', base='行く', pos='动词')
        other = word(2, '言った', 'イッタ', '说了', base='言う', pos='动词')
        result = difficult.detail(target, [word(3, '幾', 'いく'), other])
        self.assertIs(result.other, other)
        self.assertIn('假名相同', result.reason)

    def test_near_reading_and_shared_character_explain_a_single_difference(self):
        target = word(1, '公園', 'こうえん', '公园')
        sound = word(2, '高原', 'こうげん', '高原')
        written = word(3, '公立', '读音待核', '公立')
        result = difficult.detail(target, [written, sound])
        self.assertIs(result.other, sound)
        self.assertIn('「え」和「げ」', result.reason)
        result = difficult.detail(target, [written])
        self.assertIs(result.other, written)
        self.assertIn('都含「公」', result.reason)
        self.assertIn('「園」和「立」', result.reason)

    def test_skip_duplicate_forms_short_uncertain_or_invalid_matches(self):
        target = word(1, '雨', 'あめ', '雨天')
        rows = [target, word(2, '雨', 'あめ', base='別'), word(3, '飴', 'あめ', base='雨'),
                word(4, '飴', 'あめ', pos='表达'), word(5, '飴', '读音待核'),
                word(6, '亀', 'かめ'), word(7, '飴', 'あめ?'), word(8, '名', 'な')]
        result = difficult.detail(target, rows)
        self.assertIsNone(result.other)
        self.assertIn('暂无可靠对照', result.reason)
        self.assertTrue(result.hint)
        self.assertIsNone(difficult.detail(word(1, '食事', 'しょくじ'), [
            word(2, '食料品', 'しょくりょうひん'), word(3, '映画', 'えいが')]).other)

    def test_only_selected_example_uses_existing_tokenizer_and_real_phrase(self):
        tokenizer = review._dictionary().tokenizer()
        target = word(1, '食べた', 'たべた', '吃了', base='食べる',
                      pos='动词 · 连用形', line='ご飯を食べた。')
        with patch.object(review, 'collocation', wraps=review.collocation) as phrase:
            result = difficult.detail(target, [word(i, '海', 'うみ') for i in range(2, 500)], tokenizer)
            phrase.assert_called_once_with(target, tokenizer)
        self.assertEqual(result.phrase, 'ご飯を食べた')
        self.assertIn('搭配', result.hint)
        target['line'] = '食べた、食べた。'
        self.assertEqual(difficult.detail(target, [], tokenizer).phrase, '')
