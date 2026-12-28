"""Two-way Japanese contraction lookup on temporary transcripts, notes and bookmarks."""
from contextlib import closing
import json
import sqlite3
import sys
from threading import Event
import unittest
from unittest.mock import patch

import test_library as library
import test_knowledge430 as unified
import test_playlist424 as clips
import examples352 as examples
from knowledge430 import Index
import sentences


PAIRS = (
    ('食べてしまう', '食べちゃう'),
    ('買ってしまった', '買っちゃった'),
    ('来てしまって', '来ちゃって'),
    ('話してしまいます', '話しちゃいます'),
    ('忘れてしまいました', '忘れちゃいました'),
    ('勉強してしまう', '勉強しちゃう'),
    ('読んでしまう', '読んじゃう'),
    ('泳いでしまった', '泳いじゃった'),
    ('遊んでしまって', '遊んじゃって'),
    ('飲んでしまいます', '飲んじゃいます'),
    ('飛んでしまいました', '飛んじゃいました'),
)


class Corpus(library.Fixtures):
    def setUp(self):
        super().setUp()
        self.db_path = self.home/'收藏.sqlite3'
        self.index = Index(self.home)
        self.addCleanup(self.index.clear)

    def write_lines(self, *texts):
        step = min(3, 12 / len(texts))
        rows = [[i*step, (i+1)*step, text, False] for i, text in enumerate(texts)]
        library.write(self.folder/'turbo10.json', rows)
        library.write(self.folder/'ocr-0.7.json', ['']*len(rows))

    def find(self, query, scope=9, forms=True, terms=()):
        entries = library.scan(self.home)[0]
        return list(examples.search(entries, query, forms, Event(), scope, terms,
                                    self.db_path, index=self.index))


class Relations(Corpus):
    def test_every_pair_matches_in_both_directions_and_keeps_the_original_surface(self):
        self.write_lines(*(text+'。' for pair in PAIRS for text in pair), '食べた。', '読んだ。', '来る。')
        for pair in PAIRS:
            family = ('てしまう', 'ちゃう') if 'てしま' in pair[0] else ('でしまう', 'じゃう')
            for query, actual in (pair, pair[::-1]):
                with self.subTest(query=query):
                    hits = self.find(query)
                    self.assertCountEqual([h.text for h in hits], [query+'。', actual+'。'])
                    direct, = [h for h in hits if h.relation == '原文命中']
                    related, = [h for h in hits if h.relation == '口语关联']
                    self.assertEqual(direct.match, query)
                    self.assertEqual(related.match, actual)
                    for suffix in family:
                        self.assertIn(suffix, related.reason)
                    self.assertIn(actual, related.reason)
                    only, = self.find(query, forms=False)
                    self.assertEqual(only.text, direct.text)

    def test_unvoiced_and_voiced_suffixes_stay_separate_in_all_normal_scopes(self):
        self.write_lines('入れてしまう。', '入れちゃう。', '読んでしまう。', '読んじゃう。')
        for scope in (0, 1, 9):
            for i, pair in enumerate((('てしまう', 'ちゃう'), ('でしまう', 'じゃう'))):
                for query, actual in (pair, pair[::-1]):
                    with self.subTest(scope=scope, query=query):
                        hits = self.find(query, scope)
                        self.assertCountEqual([h.index for h in hits], [2*i, 2*i+1])
                        spoken, = [h for h in hits if h.relation == '口语关联']
                        self.assertEqual(spoken.match, actual)
                        self.assertIn(query, spoken.reason)
                        self.assertIn(actual, spoken.reason)
                        exact, = self.find(query, scope, forms=False)
                        self.assertEqual(exact.relation, '原文命中')
                        self.assertIn(query, exact.text)

    def test_specific_stem_and_inflected_suffix_do_not_collapse_to_the_main_verb(self):
        self.write_lines('食べちゃった。', '食べてしまいます。', '食べました。', '寝ちゃう。', '見てしまう。')
        self.assertEqual({h.match: h.relation for h in self.find('食べてしまう')},
                         {'食べちゃった': '口语关联', '食べてしまいます': '词形关联'})
        self.assertEqual({h.match: h.relation for h in self.find('食べちゃいました')},
                         {'食べちゃった': '词形关联', '食べてしまいます': '口语关联'})
        self.assertEqual({h.index for h in self.find('～てしまう')}, {0, 1, 3, 4})
        ordinary = next(h for h in self.find('食べる') if h.index == 2)
        self.assertEqual((ordinary.relation, ordinary.match), ('词形关联', '食べ'))
        self.assertFalse(self.find('食べる', forms=False))

    def test_unrelated_lookalikes_remain_literal_only(self):
        self.write_lines('それはちゃうよ。', 'めちゃうまい。', '彼じゃうまくいかない。', '駅でしまう。',
                         '行っちゃいけない。', '読んじゃだめ。', 'じゃ、うちで。', '箱にしまう。', 'ちゃう、ちゃう。')
        for query in ('てしまう', 'ちゃう', 'でしまう', 'じゃう', '読んでしまう', '行ってしまう'):
            with self.subTest(query=query):
                literal = self.find(query, forms=False)
                hits = self.find(query)
                self.assertEqual([h.index for h in hits], [h.index for h in literal])
                self.assertTrue(all(h.relation == '原文命中' for h in hits))

    def test_literal_beats_earlier_association_and_normalization_survives_opt_out(self):
        self.write_lines('書いちゃった。書いてしまう。', '食べてしまった。食べちゃう。')
        for i, query in enumerate(('てしまう', 'ちゃう')):
            hits = self.find(query)
            self.assertEqual(len(hits), 2)
            self.assertEqual(next(h.relation for h in hits if h.index == i), '原文命中')
        only, = self.find('ﾁｬｳ', forms=False)
        self.assertIn('食べちゃう', only.text)
        self.assertEqual((only.index, only.relation, only.match), (1, '原文命中', 'ちゃう'))
        self.assertTrue(all(h.relation == '' for h in self.find('')))
        with patch.dict(sys.modules, {'sudachipy': None}):
            only, = self.find('てしまう')
            self.assertEqual(only.index, 0)

    def test_dedicated_alias_and_grammar_filters_keep_their_own_matching_rules(self):
        self.write_lines('春野晴です。', '飲んでみた。')
        terms = [('示例', '角色', '春野晴', 'Haru', '小晴')]
        self.assertFalse(self.find('小晴', 0, False, terms))
        self.assertFalse(self.find('～てみる', 0, False))
        alias, = self.find('小晴', 4, False, terms)
        self.assertEqual(alias.relation, '别名关联')
        for scope in (3, 7):
            grammar, = self.find('～てみる', scope, False)
            self.assertEqual((grammar.relation, grammar.match), ('语法关联', 'でみた'))

    def test_bookmarks_explanations_and_memos_link_by_saved_japanese_only(self):
        long, short = PAIRS[0]
        self.write_lines(long+'。', '続き。', short+'。', '次です。')
        rows = library.read(self.folder/'turbo10.json', [])
        book = {}
        audio = clips.wav((12, 12000))
        with closing(sqlite3.connect(self.db_path)) as db:
            db.execute("""CREATE TABLE cards(id INTEGER PRIMARY KEY, lesson,source,a,b,line,zh,note,
                       word,kana,base,pos,meaning,sound,due DEFAULT 0,days DEFAULT 0,
                       UNIQUE(lesson,a,b,line,word,base))""")
            for i in (0, 2):
                a, b, jp, _ = rows[i]
                pairs = [(f'{r[0]}|{r[2]}', r[2]) for r in rows[i:i+2]]
                anchor = json.dumps(pairs, ensure_ascii=False)
                book[pairs[0][0]] = dict(notes={jp: '单句内容'}, passage_notes={anchor: {'深度': '成段讲解'}})
                sentences.save(db, self.folder.name, '', a, b, jp, '', '', audio,
                               json.dumps(pairs[:1], ensure_ascii=False), 'memo', '个人笔记')
        library.write(self.folder/'notebook35.json', book)
        for query, actual in ((long, short), (short, long)):
            for scope in (5, 10, 11, 12):
                with self.subTest(query=query, scope=scope):
                    hits = self.find(query, scope)
                    self.assertCountEqual([h.relation for h in hits], ['原文命中', '口语关联'])
                    match, = [h for h in hits if h.relation == '口语关联']
                    self.assertEqual(match.match, actual)
                    self.assertIn(match.match, match.text)
                    examples.validate(match, self.db_path, location=True)
                    direct, = self.find(query, scope, False)
                    self.assertIn(query, direct.text)


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class RelationWindow(Corpus):
    launch = library.Interface.launch
    wait_for = library.Interface.wait_for
    lookup = unified.SearchWindow.lookup

    def setUp(self):
        super().setUp()
        from Hasu import QApplication
        self.app = QApplication.instance() or QApplication([])
        self.enterContext(patch('workspace35.HOME', self.home))
        self.enterContext(patch('Hasu.HOME', self.home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.home/'fake.dpapi'))
        self.addCleanup(clips.Playlist.check_callbacks, self, self.enterContext(patch('sys.excepthook')))
        self.write_lines('飲んでしまう。', '飲んじゃう。', '飲みます。', '入れちゃう。')
        self.w = self.launch()
        self.w.switch('search')
        self.s = self.w.shelf

    def test_toggle_cancels_old_preview_and_filters_without_changing_input(self):
        from PySide6.QtCore import Qt
        s = self.s
        self.assertEqual(s.forms.text(), '含变形与口语')
        self.assertTrue(s.forms.isChecked())
        s.program.setCurrentIndex(s.program.findData(self.folder.name))
        self.assertEqual(s.program.currentData(), self.folder.name)
        results = tuple(self.lookup('飲んでしまう', 9))
        self.assertEqual(len(results), 2)
        i = next(i for i, h in enumerate(results) if h.relation == '口语关联')
        s.hits.setCurrentRow(i)
        self.assertIn('口语关联', s.hits.item(i).data(Qt.AccessibleTextRole))
        self.assertIn('口语关联', s.hits.item(i).toolTip())
        self.assertIn('口语关联', s.context_view.toPlainText())
        self.assertIn(results[i].reason, s.context_view.toPlainText())
        self.assertIn('飲んじゃう。', s.context_view.toPlainText())
        s.listen.click()
        self.wait_for(s.sample.isPlaying)
        old = s.run_id
        s.forms.click()
        self.assertFalse(s.sample.isPlaying() or s.result_set)
        self.assertEqual((s.text.text(), s.scope.currentIndex(), s.program.currentData()),
                         ('飲んでしまう', 9, self.folder.name))
        s.show_results(old, list(results), '过期结果')
        self.assertFalse(s.result_set)
        direct, = self.lookup(s.text.text(), 9)
        self.assertEqual((direct.relation, direct.text), ('原文命中', '飲んでしまう。'))

    def test_opening_related_match_keeps_exact_subtitle_and_position(self):
        hits = self.lookup('じゃう', 1)
        i = next(i for i, h in enumerate(hits) if h.relation == '口语关联')
        self.s.hits.setCurrentRow(i)
        self.s.enter.click()
        self.wait_for(self.w.player.isPlaying)
        self.assertEqual(self.w.current_page(), 'studio')
        self.assertEqual(self.w.lines.currentRow(), hits[i].index)
        self.assertEqual(self.w.edit.text(), '飲んでしまう。')
        self.assertEqual(self.w.edit.text(), hits[i].text)
