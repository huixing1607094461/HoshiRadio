"""Ambiguous names in temporary subtitles, study records and the Windows search page."""
from contextlib import closing
from pathlib import Path
import shutil
import sqlite3
import sys
from threading import Event
import unittest
from unittest.mock import patch

import test_library as library
import test_knowledge430 as unified
import test_knowledge432 as related
import test_playlist424 as clips
import examples352 as examples
from knowledge433 import Catalog


ROLE = ('春組', '角色', '雨野明')
VOICE = ('夏組', '声优', '天野陽')
SONG = ('夏組', '歌曲', '虹の晴れ間')
SHARED = 'あめちゃん'
TERMS = (
    (*ROLE, 'Ameno Aki', 'あめちゃん|ｱﾒﾁｬﾝ|明|青空ちゃん'),
    (*VOICE, 'Amano Haru', 'アメチャン|はるさん'),
    (*SONG, 'にじのはれま', 'あめちゃん|あめちゃんず|にじ'),
)


class Names(related.Corpus):
    def search(self, query=SHARED, *, scope=4, forms=False, entity=None, terms=TERMS):
        return list(examples.search(library.scan(self.home)[0], query, forms, Event(), scope,
                                    terms, self.db_path, index=self.index, entity=entity))

    def test_choices_use_distinct_project_category_and_name_without_alias_chaining(self):
        other = ('秋組', *ROLE[1:])
        user = ('自定义', '用户', '架空名')
        catalog = Catalog((*TERMS, TERMS[0], (*other, '', SHARED), (*user, '', SHARED)))
        self.assertCountEqual(catalog.choices(' ｱﾒﾁｬﾝ '), (ROLE, VOICE, SONG, other, user))
        self.assertEqual(catalog.choices('ＡＭＥＮＯ ａｋｉ'), (ROLE,))
        for short in ('明', 'にじ', 'あめち'):
            self.assertFalse(catalog.choices(short))
        self.write_lines('あめちゃん。', '天野陽。', 'はるさん。', '青空ちゃん。', '架空名。')
        hits = self.search('青空ちゃん', terms=catalog)
        self.assertCountEqual([h.index for h in hits], [0, 3])
        self.assertIn('共用', next(h.reason for h in hits if h.index == 0))
        self.assertFalse(self.search('青空ちゃん', terms=catalog, entity=VOICE))
        self.assertFalse(self.search(terms=TERMS, entity=user))
        own, = self.search(terms=catalog, entity=user)
        self.assertEqual(own.text, '架空名。')

    def test_shared_only_in_all_results_and_longer_spellings_resolve_the_target(self):
        self.write_lines('ｱﾒﾁｬﾝ！', '雨野明です。', '天野陽さん。', 'あめちゃんず。', '次です。')
        library.write(self.folder/'ocr-0.7.json', ['', '', '', '', '这句是アメチャン'])
        for scope, forms, terms in ((4, False, TERMS), (0, True, Catalog(TERMS))):
            with self.subTest(scope=scope):
                def find(entity=None):
                    return self.search(scope=scope, forms=forms, entity=entity, terms=terms)
                hits = find()
                self.assertCountEqual([h.index for h in hits], range(5))
                for i, kind, raw in ((0, '日语', 'ｱﾒﾁｬﾝ'), (4, '中文', 'アメチャン')):
                    hit = next(h for h in hits if h.index == i)
                    self.assertEqual((hit.kind, hit.match, hit.relation), (kind, raw, '原文命中'))
                    self.assertIn('共用', hit.reason)
                for i, key in enumerate((ROLE, VOICE, SONG), 1):
                    hit, = find(key)
                    self.assertEqual(hit.index, i)
                    self.assertEqual(hit.match, 'あめちゃんず' if key == SONG else key[2])
                    # The longer song alias still contains the literal query.
                    self.assertEqual(hit.kind, '日语' if key == SONG else '人名')
                    self.assertEqual(hit.relation, '原文命中' if key == SONG else '别名关联')
                    for field in key:
                        self.assertIn(field, hit.reason)

    def test_literal_scopes_and_opt_out_do_not_expand_or_reuse_an_old_filter(self):
        self.write_lines('あめちゃん。', '雨野明です。', '次です。')
        library.write(self.folder/'ocr-0.7.json', ['', '', 'あめちゃん'])
        for scope, expected in ((0, [0, 2]), (1, [0]), (2, [2]), (9, [0, 2])):
            hits = self.search(scope=scope, forms=scope != 0)
            self.assertEqual([h.index for h in hits], expected)
            self.assertTrue(all(h.relation == '原文命中' for h in hits))
        self.assertFalse(self.search(scope=0, forms=False, entity=ROLE))

    def test_custom_headword_preserves_verb_inflection_until_an_entity_is_selected(self):
        key = ('自定义', '用户', '食べる')
        terms = [(*key, 'たべる', '架空の人')]
        self.write_lines('食べる。', '食べた。', '架空の人です。')
        names = {0: '原文命中', 2: '别名关联'}
        for scope, entity, expected in ((0, None, {**names, 1: '词形关联'}), (0, key, names), (4, None, names)):
            with self.subTest(scope=scope, entity=entity):
                hits = self.search('食べる', scope=scope, forms=True, entity=entity, terms=terms)
                self.assertEqual({h.index: h.relation for h in hits}, expected)

    def test_entity_filter_precedes_three_hundred_result_cutoff(self):
        self.write_lines(*(f'雨野明の話、{i}。' for i in range(301)), '天野陽です。')
        for scope in (0, 4):
            self.assertEqual(len(self.search(scope=scope, forms=True)), 300)
            late, = self.search(scope=scope, forms=True, entity=VOICE)
            self.assertEqual((late.index, late.match), (301, '天野陽'))

    def test_all_content_filters_explanations_and_card_fields_before_yielding(self):
        self.write_lines('昨日。', '今日。')
        library.write(self.folder/'notebook35.json', {
            '0|昨日。': {'notes': {'昨日。': SHARED}}, '3|今日。': {'notes': {'今日。': VOICE[2]}}})
        with closing(sqlite3.connect(self.db_path)) as db, db:
            db.execute("""CREATE TABLE cards(id INTEGER PRIMARY KEY, lesson,source,a,b,line,zh,
                       note,word,kana,base,pos,meaning,sound,due,days)""")
            db.executemany("""INSERT INTO cards(lesson,a,b,line,word,meaning)
                           VALUES('manual',0,0,'手書き。','今日',?)""", [(SHARED,), (VOICE[2],)])
        self.assertEqual(len(self.search(scope=0, forms=True)), 4)
        hits = self.search(scope=0, forms=True, entity=VOICE)
        self.assertCountEqual([h.category for h in hits], ['单句讲解', '生词'])
        self.assertTrue(all(h.match == VOICE[2] and h.relation == '别名关联' for h in hits))
        self.assertFalse(self.search(scope=0, forms=True, entity=ROLE))

    def test_bundled_aliases_work_in_both_directions_and_preserve_spelling(self):
        catalog = Catalog(library.read(Path(__file__).resolve().parents[1]/'assets/terms.json', []))
        for alias, name, kind in (('侑ちゃん', '高咲侑', '角色'), ('かすみん', '中須かすみ', '角色'),
                                  ('ｱｸﾞﾎﾟﾝ', '大西亜玖璃', '声优'),
                                  ('おおにしあぐり', '大西亜玖璃', '声优'), ('トキラン', 'TOKIMEKI Runners', '歌曲')):
            entity = ('虹咲', kind, name)
            self.assertIn(entity, catalog.choices(alias))
            for query, raw in ((alias, name), (name, alias)):
                with self.subTest(query=query):
                    self.write_lines('次は「'+raw+'」です。')
                    hit, = self.search(query, terms=catalog)
                    self.assertEqual((hit.match, hit.relation), (raw, '别名关联'))
                    self.assertEqual(hit.kind, '歌曲' if kind == '歌曲' else '人名')
                    for field in entity:
                        self.assertIn(field, hit.reason)

    def test_shared_given_name_inside_another_full_name_is_not_evidence(self):
        catalog = Catalog(library.read(Path(__file__).resolve().parents[1]/'assets/terms.json', []))
        a, b = ('莲之空', '声优', '楡井希実'), ('Liella!', '声优', '鈴原希実')
        self.assertCountEqual(catalog.choices('希実'), [a, b])
        self.write_lines('希実さん。', '楡井希実です。', '鈴原希実です。', '鈴原希実さんと希実さん。')
        full, = self.search('希実', terms=catalog, entity=a)
        self.assertEqual((full.index, full.match, full.relation), (1, a[2], '原文命中'))
        self.assertIn(a[2], full.reason)
        self.assertEqual([h.index for h in self.search('希実', terms=catalog, entity=b)], [2, 3])
        hits = self.search(a[2], terms=catalog)
        self.assertCountEqual([h.index for h in hits], [0, 1, 3])
        self.assertIn('共用', next(h.reason for h in hits if h.index == 3))


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class EntityWindow(related.Corpus):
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
        self.write_lines('りんちゃん！', '星空凛です。', '未修正。')
        self.edit = self.folder/'edits.json'
        library.write(self.edit, {'6|未修正。': 'くるすりんです。'})
        self.original = self.edit.read_bytes()
        self.second = shutil.copytree(self.folder, self.folder.with_name('2'*20))
        library.write(self.second/'turbo10.json', [[0, 3, '来栖りんさん。', False]])
        self.w = self.launch()
        self.w.switch('search')
        self.s = self.w.shelf

    def select_voice(self):
        s = self.s
        entities = [s.entity.itemData(i) for i in range(s.entity.count())]
        self.assertIsNone(entities[0])
        voice = ('莲之空', '声优', '来栖りん')
        self.assertCountEqual(entities[1:], [voice, ('μ’s', '角色', '星空凛')])
        i = entities.index(voice)
        for field in voice:
            self.assertIn(field, s.entity.itemText(i))
        s.entity.setCurrentIndex(i)
        self.wait_for(lambda: not s.stop_btn.isVisible())
        self.assertEqual(s.entity.currentData(), voice)
        self.assertCountEqual([h.match for h in s.result_set], ['くるすりん', '来栖りん'])

    def test_automatic_search_intersects_program_and_opens_the_manual_correction(self):
        s = self.s
        self.assertEqual(s.scope.itemText(4), '声优、角色与歌曲')
        results = tuple(self.lookup('りんちゃん', 4))
        self.assertEqual(len(results), 4)
        self.assertTrue(s.entity.isVisible())
        old = s.run_id
        s.listen.click()
        self.wait_for(s.sample.isPlaying)
        self.select_voice()
        self.assertFalse(s.sample.isPlaying())
        s.show_results(old, list(results), '旧结果')
        self.assertEqual(len(s.result_set), 2)
        key = s.entity.currentData()
        s.program.setCurrentIndex(s.program.findData(self.folder.name))
        self.assertFalse(s.result_set)
        hit, = self.lookup('りんちゃん', 4)
        self.assertEqual(s.entity.currentData(), key)
        self.assertEqual(hit.text, 'くるすりんです。')
        self.assertIn(hit.reason, s.context_view.toPlainText())
        self.w.switch('home')
        self.w.switch('search')
        self.assertEqual((s.entity.currentData(), s.selected_hit()), (key, hit))
        s.enter.click()
        self.wait_for(self.w.player.isPlaying)
        self.assertEqual((self.w.lines.currentRow(), self.w.edit.text()), (2, hit.text))
        self.assertEqual(self.edit.read_bytes(), self.original)

    def test_query_and_expansion_changes_discard_the_selection(self):
        s = self.s
        self.lookup('りんちゃん')
        self.select_voice()
        s.forms.click()
        self.assertFalse(s.entity.isVisible() or s.result_set)
        literal, = self.lookup('りんちゃん')
        self.assertEqual(literal.text, 'りんちゃん！')
        self.lookup('りんちゃん', 4)
        self.select_voice()
        s.text.setText('トキラン')
        self.assertFalse(s.entity.isVisible() or s.result_set)
        self.assertIsNone(s.entity.currentData())

    def test_removed_candidate_requires_a_new_choice_before_showing_other_people(self):
        s = self.s
        self.lookup('りんちゃん', 4)
        self.select_voice()
        remaining = [r for r in self.w.terms.rows if tuple(r[:3]) != s.entity.currentData()]
        with patch.object(self.w.terms, 'rows', remaining):
            self.assertFalse(self.lookup('りんちゃん', 4))
            self.assertIn('重新选择', s.message.text())
            self.assertEqual(s.entity.currentIndex(), -1)
            s.entity.setCurrentIndex(0)
            self.wait_for(lambda: not s.stop_btn.isVisible())
            self.assertCountEqual([h.text for h in s.result_set], ['星空凛です。', 'りんちゃん！'])
