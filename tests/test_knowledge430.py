"""Unified local search in synthetic programs and independent temporary accounts."""
from contextlib import closing
from functools import partial
import shutil
import sqlite3
import sys
from threading import Event, current_thread
import unittest
from unittest.mock import Mock, patch

import test_library as library
import test_playlist424 as clips
import examples352 as examples
from courses import programs, scan, update_info, write
from knowledge430 import Index


LINE = 'ご飯を食べてみたい。'
WORD = ('食べ', 'たべ', '食べる', '动词', '进食')
GRAMMAR = ('てみたい', 'てみたい', '～てみる', '语法', '试着做')
PHRASE = ('ご飯を食べ', 'ごはんをたべ', 'ご飯を食べる', '表达', '吃饭')


class Catalog(library.Fixtures):
    def setUp(self):
        super().setUp()
        self.db_path = self.home/'收藏.sqlite3'
        self.db = self.enterContext(closing(sqlite3.connect(self.db_path)))
        self.db.execute("""CREATE TABLE cards(id INTEGER PRIMARY KEY, lesson,source,a,b,line,zh,note,
                           word,kana,base,pos,meaning,sound,due DEFAULT 0,days DEFAULT 0,
                           UNIQUE(lesson,a,b,line,word,base))""")
        self.second = self.folder.with_name('2'*20)
        write(self.folder/'turbo10.json', [[0, 3, 'こんにちは。', False], [4, 8, LINE, False]])
        write(self.folder/'notebook35.json', {'4|'+LINE: {'zh': '想尝尝米饭。'}})
        shutil.copytree(self.folder, self.second)
        for folder in (self.folder, self.second):
            update_info(folder, dict(title='同名节目', source=str(folder/'audio.wav'), audio=True))
        self.audio = clips.wav((12, 16000))
        for word in (WORD, GRAMMAR, PHRASE, None):
            self.add(self.folder, word)
        self.add(self.second, WORD)
        self.add(None, ('食べ歩き', 'たべあるき', '食べ歩き', '语块', '手动词条'))

    def add(self, folder, word):
        source = (folder.name, 4, 8, LINE, '想尝尝米饭。') if folder else ('manual', 0, 0, '食べ歩き。', '')
        with self.db:
            self.db.execute("""INSERT INTO cards(lesson,a,b,line,zh,word,kana,base,pos,meaning,sound,source,note)
                               VALUES(?,?,?,?,?,?,?,?,?,?,?,'','')""",
                            (*source, *(word or ('',)*5), self.audio if folder else b''))


class Knowledge(Catalog):
    def setUp(self):
        super().setUp()
        self.index = Index(self.home)
        self.addCleanup(self.index.clear)

    def find(self, query='', scope=0, *, folder=None, forms=False, stop=None):
        groups = programs(scan(self.home)[0])
        if folder:
            groups = [g for g in groups if any(v['folder'] == folder for v in g.get('variants', [g]))]
        return list(examples.search(groups, query, forms, stop or Event(), scope, db_path=self.db_path,
                                    restricted=bool(folder), index=self.index))

    def test_same_sentence_retains_each_type_in_both_programs(self):
        first = self.find('食べ', folder=self.folder)
        self.assertCountEqual([h.category for h in first], ['台词', '生词', '语法', '表达', '收藏句子'])
        self.assertEqual(len({h.card for h in first}), 5)
        self.assertTrue(all(h.entry['folder'] == self.folder and h.index == 1 for h in first))
        self.assertCountEqual([h.category for h in self.find('食べ', folder=self.second)], ['台词', '生词'])
        self.assertEqual(len(self.find('食べ')), 8)
        self.assertEqual(len(self.find(scope=5)), 6)
        for scope, category in ((6, '生词'), (7, '语法'), (8, '表达'), (9, '台词')):
            with self.subTest(scope=scope):
                self.assertEqual({h.category for h in self.find(scope=scope)}, {category})
        self.assertEqual(len(self.find(scope=6)), 2)
        self.assertEqual(len(self.find(scope=8)), 2)
        self.assertEqual(len(self.find(scope=9)), 4)
        manual, = self.find('手动词条', 8)
        self.assertFalse(manual.sound)
        self.assertEqual(manual.index, -1)
        self.assertFalse(self.find('手动词条', 8, folder=self.folder))

    def test_literal_cjk_inflection_grammar_and_legacy_scopes(self):
        self.assertEqual(len(self.find('饭', 2)), 2)
        self.assertEqual(len(self.find('飯', 1)), 2)
        self.assertFalse(self.find('饭', 1))
        self.assertFalse(self.find('食べない', 9))
        self.assertEqual([h.kind for h in self.find('食べない', 9, forms=True)], ['词形', '词形'])
        self.assertEqual(len(self.find('ﾀﾍﾞ', 6)), 2)
        self.assertEqual(len(self.find('进食', 6)), 2)
        self.assertTrue(self.find('～てみる', 3))
        grammar = self.find('～てみる', 7, folder=self.folder)
        self.assertTrue(any(h.kind == '语法' and not h.card for h in grammar))
        self.assertTrue(any(h.card for h in grammar))
        self.assertEqual({h.category for h in grammar}, {'语法'})
        for literal in ('%', '_', '"', '*'):
            self.assertFalse(self.find(literal))

    def test_without_tokenizer_literal_text_and_saved_grammar_remain_searchable(self):
        with patch.dict(sys.modules, {'sudachipy': None}):
            self.assertEqual(len(self.find('飯', 9, forms=True)), 2)
            saved, = self.find('～てみる', 7)
            self.assertTrue(saved.card)
            self.assertEqual(saved.category, '语法')

    def test_unchanged_tracks_are_reused_and_clear_rebuilds_them(self):
        import knowledge430
        with patch('knowledge430.lines', wraps=knowledge430.lines) as read:
            self.assertEqual(len(self.find('米饭', 9)), 2)
            self.assertEqual(read.call_count, 2)
            self.assertEqual(len(self.find('飯', 9)), 2)
            self.assertEqual(read.call_count, 2)
            self.index.clear()
            self.assertEqual(len(self.find('ご飯', 9)), 2)
            self.assertEqual(read.call_count, 4)

    def test_grouped_versions_keep_corrections_but_not_duplicate_lines(self):
        third = shutil.copytree(self.folder, self.folder.with_name('3'*20))
        self.assertEqual(len(self.find('ご飯', 9)), 2)
        write(third/'edits.json', {'4|'+LINE: 'ご飯はもう食べた。'})
        hits = self.find('ご飯', 9, folder=self.folder)
        self.assertCountEqual([h.text for h in hits], [LINE, 'ご飯はもう食べた。'])
        self.assertEqual(len(self.find('ご飯', 9)), 3)
        self.index.clear()
        self.assertEqual(len(self.find('ご飯', 9)), 3)

    def test_correction_invalidates_location_but_keeps_saved_audio(self):
        line, = self.find('ご飯', 9, folder=self.folder)
        word, = self.find('进食', 6, folder=self.folder)
        examples.validate(word, self.db_path, location=True)
        write(self.folder/'edits.json', {'4|'+LINE: 'お茶を飲んだ。'})
        write(self.folder/'notebook35.json', {'4|'+LINE: {'zh': '喝茶了。'}})
        self.assertFalse(self.find('ご飯', 9, folder=self.folder))
        self.assertFalse(self.find('米饭', 2, folder=self.folder))
        corrected, = self.find('茶', 2, folder=self.folder)
        self.assertEqual(corrected.text, 'お茶を飲んだ。')
        for obsolete in (line, word):
            with self.assertRaises(ValueError):
                examples.validate(obsolete, self.db_path, location=True)
        with self.assertRaises(ValueError):
            examples.clip(line, self.db_path)
        self.assertEqual(examples.clip(word, self.db_path), self.audio)
        archived, = self.find('进食', 6, folder=self.folder)
        self.assertEqual(archived.index, -1)

    def test_replaced_card_and_foreign_copy_cannot_replay_a_stale_result(self):
        self.add(self.folder, ('飯', 'めし', '飯', '名词', '旧词义'))
        old, = self.find('旧词义', 6)
        other = self.home/'other'/self.db_path.name
        other.parent.mkdir()
        shutil.copy2(self.db_path, other)
        with self.assertRaises(ValueError):
            examples.clip(old, other)
        with self.db as db:
            db.execute('DELETE FROM cards WHERE id=?', (old.card,))
        self.add(self.folder, ('ご飯', 'ごはん', 'ご飯', '名词', '新词义'))
        new, = self.find('新词义', 6)
        self.assertEqual((old.card, old.text, old.start), (new.card, new.text, new.start))
        self.assertFalse(self.find('旧词义', 6))
        with self.assertRaises(ValueError):
            examples.clip(old, self.db_path)
        with self.assertRaises(ValueError):
            examples.validate(old, self.db_path, location=True)
        self.assertEqual(examples.clip(new, self.db_path), self.audio)

    def test_overwritten_audio_with_unchanged_length_is_validated_before_preview(self):
        hit, = self.find('进食', 6, folder=self.folder)
        with self.db:
            self.db.execute('UPDATE cards SET sound=zeroblob(length(sound)) WHERE id=?', (hit.card,))
        with self.assertRaises(ValueError):
            examples.clip(hit, self.db_path)

    def test_three_hundred_line_cap_does_not_starve_matching_cards(self):
        write(self.second/'turbo10.json', [[i/30, (i+1)/30, f'{i}回食べた。', False] for i in range(320)])
        results = self.find('食べ')
        self.assertEqual(len(results), 300)
        self.assertEqual({h.category for h in results}, {'台词', '生词', '语法', '表达', '收藏句子'})
        stop = Event()
        stop.set()
        self.assertFalse(self.find('食べ', stop=stop))
        self.assertEqual(len(self.find('食べ', 9)), 300)


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class SearchWindow(Catalog):
    wait_for = library.Interface.wait_for

    def setUp(self):
        super().setUp()
        import test_profiles365 as profiles
        from Hasu import QApplication
        self.app = QApplication.instance() or QApplication([])
        self.enterContext(patch('workspace35.HOME', self.home))
        self.enterContext(patch('Hasu.HOME', self.home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.home/'fake.dpapi'))
        self.enterContext(patch('profiles365.protect', side_effect=profiles.fake_protect))
        self.enterContext(patch('auth365.HTTPSConnection', side_effect=AssertionError('offline test')))
        self.service = Mock(spec=profiles.AuthService, host=profiles.HOST)
        self.service.logout.return_value = None
        self.enterContext(patch.object(profiles.AuthService, 'load', return_value=self.service))
        self.addCleanup(clips.Playlist.check_callbacks, self, self.enterContext(patch('sys.excepthook')))
        self.w = profiles.Handoff.launch(self)
        self.page = self.w.account_page
        self.w.audio.setMuted(True)
        self.w.switch('search')
        self.s = self.w.shelf
        self.assertEqual(self.w.db_path, self.db_path)
        self.assertIsInstance(self.s.search_index, Index)

    def lookup(self, text, scope=0):
        s = self.s
        s.scope.setCurrentIndex(scope)
        s.text.setText(text)
        s.search()
        self.wait_for(lambda: not s.stop_btn.isVisible())
        self.assertEqual(s.hits.count(), len(s.result_set))
        return s.result_set

    def test_program_and_type_filters_clear_old_results_and_show_provenance(self):
        s = self.s
        a, b = (s.program.findData(folder.name) for folder in (self.folder, self.second))
        self.assertGreater(min(a, b), 0)
        self.assertNotEqual(s.program.itemText(a), s.program.itemText(b))
        s.program.setCurrentIndex(a)
        results = self.lookup('食べ')
        self.assertEqual(len(results), 5)
        for i, hit in enumerate(results):
            s.hits.setCurrentRow(i)
            self.assertEqual(s.kind.text(), hit.category)
            self.assertIn('同名节目', s.context_view.toPlainText())
            self.assertIn('04', s.location.text())
            if hit.card:
                self.assertIn('收藏', s.preview_status.text())
        previous = s.run_id
        s.program.setCurrentIndex(b)
        self.assertFalse(s.result_set)
        s.show_results(previous, list(results), '过期结果')
        self.assertEqual(s.hits.count(), 0)
        self.assertNotIn('过期结果', s.message.text())
        word, = self.lookup('', 6)
        self.assertEqual(word.entry['folder'], self.second)
        s.scope.setCurrentIndex(9)
        self.assertFalse(s.result_set)
        self.assertTrue(self.lookup('食べない', 9))
        s.forms.click()
        self.assertFalse(s.result_set)
        self.assertFalse(self.lookup('食べない', 9))

    def test_manual_and_stale_results_do_not_jump_or_start_unrelated_audio(self):
        s = self.s
        manual, = self.lookup('手动词条', 8)
        self.assertFalse(s.listen.isEnabled() or s.enter.isEnabled() or manual.sound)
        s.program.setCurrentIndex(s.program.findData(self.folder.name))
        hit, = self.lookup('进食', 6)
        self.assertTrue(s.listen.isEnabled() and s.enter.isEnabled())
        write(self.folder/'edits.json', {'4|'+LINE: '別の文。'})
        s.play_match()
        self.assertEqual(self.w.current_page(), 'search')
        self.assertIn('重新搜索', s.preview_status.text())
        self.assertFalse(self.w.player.isPlaying())
        archived, = self.lookup('进食', 6)
        self.assertEqual(archived.card, hit.card)
        self.assertFalse(s.enter.isEnabled())
        s.listen.click()
        self.wait_for(s.sample.isPlaying)
        s.scope.setCurrentIndex(9)
        self.assertFalse(s.sample.isPlaying() or s.result_set)

    def test_disambiguation_label_is_not_part_of_the_saved_program_title(self):
        s = self.s
        s.program.setCurrentIndex(s.program.findData(self.folder.name))
        hit, = self.lookup('ご飯', 9)
        self.assertNotEqual(hit.entry['display_title'], '同名节目')
        self.assertEqual(hit.entry['title'], '同名节目')
        s.play_match()
        self.wait_for(lambda: self.w.current_page() == 'studio' and self.w.player.isPlaying())
        self.assertEqual(self.w.lesson_dir, self.folder)
        self.assertEqual(self.w.program_name.text(), '同名节目')
        self.w.switch('home')
        self.assertEqual(library.read(self.folder/'course35.json', {})['title'], '同名节目')

    def test_completed_search_keeps_selection_but_stops_preview_on_page_change(self):
        s = self.s
        s.program.setCurrentIndex(s.program.findData(self.folder.name))
        results = tuple(self.lookup('食べ'))
        self.assertEqual(len(results), 5)
        s.hits.setCurrentRow(2)
        selection, status = s.selected_hit(), s.message.text()
        s.listen.click()
        self.wait_for(s.sample.isPlaying)
        self.w.nav['home'].click()
        self.assertFalse(s.sample.isPlaying())
        self.w.nav['search'].click()
        self.assertEqual(s.program.currentData(), self.folder.name)
        self.assertEqual(s.text.text(), '食べ')
        self.assertEqual(tuple(s.result_set), results)
        self.assertEqual(s.hits.currentRow(), 2)
        self.assertEqual(s.selected_hit(), selection)
        self.assertEqual(s.message.text(), status)
        self.assertFalse(s.sample.isPlaying())

    def test_unavailable_card_database_still_returns_transcripts(self):
        self.db.close()
        self.db_path.write_bytes(b'not a database')
        hits = self.lookup('ご飯')
        self.assertEqual([h.category for h in hits], ['台词', '台词'])
        self.assertIn('收藏', self.s.message.text())
        self.assertNotIn(str(self.home), self.s.message.text())

    def test_account_switch_discards_old_index_and_late_search(self):
        import test_profiles365 as profiles
        self.follow_switch = partial(profiles.Handoff.follow_switch, self)
        old_index = self.s.search_index
        self.s.program.setCurrentIndex(self.s.program.findData(self.folder.name))
        guest, = self.lookup('进食', 6)
        started, release = Event(), Event()
        workers = []

        def delayed(*args, **kwargs):
            hit = next(examples.search(*args, **kwargs))
            workers.append(current_thread())
            started.set()
            release.wait(10)
            yield hit

        with patch('threading.excepthook') as errors, patch('example_ui.search', side_effect=delayed):
            self.s.search()
            try:
                self.wait_for(started.is_set)
                self.w.switch('account')
                profiles.Handoff.enter(self, profiles.session())
                self.assertTrue(self.w.save_card('manual', '', 0, 0, '新しい。', '', '', b'', WORD))
                self.w.switch('search')
                self.s = self.w.shelf
                self.assertIsNot(self.s.search_index, old_index)
            finally:
                release.set()
                self.wait_for(lambda: not any(worker.is_alive() for worker in workers))
                self.app.processEvents()
            if errors.called:
                raise errors.call_args.args[0].exc_value
        self.assertFalse(self.s.result_set)
        self.assertFalse(self.lookup('手动词条', 8))
        new, = self.lookup('', 6)
        self.assertEqual(new.text, '新しい。')
        self.assertEqual(new.card, guest.card)
        with self.assertRaises(ValueError):
            examples.clip(guest, self.w.db_path)
