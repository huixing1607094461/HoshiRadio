"""Search saved explanations and personal notes using only synthetic local material."""
from contextlib import closing
import json
import shutil
import sqlite3
import sys
from threading import Event
import unittest
from unittest.mock import patch

import test_library as library
import test_knowledge430 as unified
import test_playlist424 as clips
import captions351
import examples352 as examples
from knowledge430 import Index
from notes355 import remember
import sentences


TEXT = ('はじめに。', '今日は', '天気が', 'いいですね。', '今日は')
TIMES = ((0, 1), (2, 2.3), (2.6, 3.1), (3.5, 4.3), (5, 6))
ROWS = (1, 2, 3)
FULL = '\n'.join(TEXT[i] for i in ROWS)
SINGLE = '蓝桥，单句现在的讲解'
LESSON = '蓝桥，跨句讲解 <b>原样显示</b>'
MEMO = '蓝桥，个人笔记 <i>练习</i>'


class Notebook(library.Fixtures):
    def setUp(self):
        super().setUp()
        lines = [[a, b, text, False] for (a, b), text in zip(TIMES, TEXT)]
        library.write(self.folder/'turbo10.json', lines)
        self.timeline = captions351.original(lines, ['']*len(lines))
        self.anchor = tuple((self.timeline[i][5], TEXT[i]) for i in ROWS)
        self.key = json.dumps(self.anchor, ensure_ascii=False)
        self.record = dict(notes={TEXT[1]: '早期版本'}, passages={self.key: '整段译文'},
                           passage_notes={self.key: {'深度': LESSON, '简洁': '选段简述'}})
        remember(self.record, TEXT[1], SINGLE, '初学者', None)
        self.save_book()
        self.audio = clips.wav((34, 32000))
        self.db_path = self.home/'收藏.sqlite3'
        self.db = self.enterContext(closing(sqlite3.connect(self.db_path)))
        self.db.execute("""CREATE TABLE cards(id INTEGER PRIMARY KEY, lesson,source,a,b,line,zh,note,
                           word,kana,base,pos,meaning,sound,due DEFAULT 0,days DEFAULT 0,
                           UNIQUE(lesson,a,b,line,word,base))""")
        self.card, _ = sentences.save(self.db, self.folder.name, '', 2, 4.3, FULL, '', '收藏附带讲解',
                                      self.audio, self.key, 'memo', MEMO)

    def save_book(self):
        library.write(self.folder/'notebook35.json', {self.anchor[0][0]: self.record})

    def revise(self, rows):
        data = captions351.revision({}, self.timeline, 'edit', rows)
        library.write(self.folder/'timeline351.json', data)

    def correct(self, i):
        library.write(self.folder/'edits.json', {self.timeline[i][5]: '校正後。'})


class SavedNotes(Notebook):
    find = unified.Knowledge.find

    def setUp(self):
        super().setUp()
        self.index = Index(self.home)
        self.addCleanup(self.index.clear)

    def test_all_sources_have_distinct_bodies_ranges_and_explanation_depths(self):
        hits = self.find('蓝桥')
        self.assertCountEqual([h.category for h in hits], ['单句讲解', '选段讲解', '个人笔记'])
        single, = self.find('蓝桥', 10)
        self.assertEqual((single.rows, single.anchor, single.text, single.note),
                         ((1,), self.anchor[:1], TEXT[1], SINGLE))
        self.assertCountEqual([h.depth for h in self.find('整段译文', 11)], ['简洁', '深度'])
        passage, = self.find('跨句讲解', 11)
        self.assertEqual((passage.depth, passage.note), ('深度', LESSON))
        memo, = self.find(scope=12)
        self.assertEqual((memo.card, memo.note), (self.card, MEMO))
        self.assertFalse(self.find('收藏附带讲解', 12))
        for hit in (passage, memo):
            self.assertEqual((hit.index, hit.rows, hit.anchor, hit.text), (1, ROWS, self.anchor, FULL))
            self.assertEqual((hit.start, hit.end), (2, 4.3))
            examples.validate(hit, self.db_path, location=True)

    def test_legacy_history_and_duplicate_versions_keep_distinct_depths(self):
        remember(self.record, TEXT[1], SINGLE, '初学者', None)
        remember(self.record, TEXT[1], SINGLE, '深度', None)
        self.save_book()
        hits = self.find(scope=10)
        self.assertCountEqual([h.note for h in hits], ['早期版本', SINGLE, SINGLE])
        self.assertEqual({h.depth for h in hits if h.note == SINGLE}, {'深度', '初学者'})
        self.assertTrue(all(h.rows == (1,) for h in hits))

    def test_malformed_or_empty_passages_do_not_hide_valid_explanations(self):
        for bad in ('not JSON', '{}', '[]', json.dumps(self.anchor[:1])):
            self.record['passage_notes'][bad] = {'深度': '无有效范围'}
        self.record['passage_notes'][self.key]['初学者'] = '  '
        self.record['passages'][json.dumps(self.anchor[:2])] = '只有译文'
        self.save_book()
        self.assertCountEqual([h.note for h in self.find(scope=11)], [LESSON, '选段简述'])
        self.assertFalse(self.find('只有译文', 11))

    def test_corrected_middle_invalidates_whole_range_but_not_first_line(self):
        old = self.find('蓝桥', 11) + self.find('蓝桥', 12)
        self.correct(2)
        for hit in old:
            with self.assertRaises(ValueError):
                examples.validate(hit, self.db_path, location=True)
        single, = self.find('蓝桥', 10)
        self.assertEqual(single.rows, (1,))
        self.assert_detached()

    def assert_detached(self):
        passage, = self.find('蓝桥', 11)
        memo, = self.find('蓝桥', 12)
        for hit in (passage, memo):
            self.assertEqual((hit.index, hit.rows, hit.text), (-1, (), FULL))
            with self.assertRaises(ValueError):
                examples.validate(hit, self.db_path, location=True)
        self.assertFalse(passage.sound)
        self.assertTrue(memo.sound)
        self.assertEqual(examples.clip(memo, self.db_path), self.audio)

    def test_anchors_survive_leading_insert_but_not_new_content_between_lines(self):
        extra = [1.3, 1.8, '挿入。', False, '', captions351.new_key()]
        self.revise(self.timeline[:1] + [extra] + self.timeline[1:])
        for scope in (11, 12):
            hit, = self.find('蓝桥', scope)
            self.assertEqual(hit.rows, (2, 3, 4))
            self.assertEqual(hit.anchor, self.anchor)
        extra[:2] = [2.4, 2.5]
        self.revise(self.timeline[:2] + [extra] + self.timeline[2:])
        self.assert_detached()

    def test_split_merge_and_reused_text_do_not_attach_old_material_to_another_line(self):
        for action in ('split', 'merge'):
            rows = captions351.edit_rows(self.timeline, 2, action, TEXT, ['']*len(TEXT),
                                         split=('天気', 'が', 2.8))
            self.revise(rows)
            self.assert_detached()
        rows = [r[:] for r in self.timeline]
        rows[1][5] = captions351.new_key()
        self.revise(rows)
        single, = self.find('早期版本', 10)
        self.assertEqual((single.index, single.rows, single.text), (-1, (), TEXT[1]))
        self.assertFalse(single.sound)
        self.assert_detached()

    def test_legacy_unanchored_note_requires_unique_time_and_text(self):
        sentences.save(self.db, self.folder.name, '', 2, 2.3, TEXT[1], '', '',
                       self.audio, '', 'memo', '无锚点旧笔记')
        hit, = self.find('无锚点', 12)
        self.assertEqual((hit.rows, hit.anchor), ((1,), self.anchor[:1]))
        duplicate = [*self.timeline[1][:5], captions351.new_key()]
        self.revise(self.timeline[:2] + [duplicate] + self.timeline[2:])
        detached, = self.find('无锚点', 12)
        self.assertEqual(detached.index, -1)
        self.assertEqual(examples.clip(detached, self.db_path), self.audio)

    def test_editing_a_memo_invalidates_old_read_without_changing_its_card(self):
        old, = self.find(scope=12)
        with self.db:
            sentences.change(self.db, self.card, memo='新的记录')
        with self.assertRaises(ValueError):
            examples.validate(old, self.db_path, location=True)
        self.assertFalse(self.find('蓝桥', 12))
        fresh, = self.find('新的记录', 12)
        self.assertEqual(fresh.card, old.card)
        self.assertEqual(examples.clip(fresh, self.db_path), self.audio)
        with self.db:
            sentences.change(self.db, self.card, memo='')
        self.assertFalse(self.find(scope=12))
        self.assertEqual(len(self.find(scope=5)), 1)

    def test_same_titles_and_duplicated_database_keys_do_not_cross_libraries(self):
        second = shutil.copytree(self.folder, self.folder.with_name('2'*20))
        self.assertEqual(len(self.find('跨句讲解', 11)), 2)
        scoped, = self.find('蓝桥', 11, folder=second)
        self.assertEqual(scoped.entry['folder'], second)
        self.assertFalse(self.find('蓝桥', 12, folder=second))
        other = self.home/'isolated'
        other.mkdir()
        foreign = other/self.db_path.name
        shutil.copy2(self.db_path, foreign)
        self.assertFalse(list(examples.search([], '蓝桥', False, Event(), 12, db_path=foreign, index=self.index)))
        for hit in self.find('蓝桥', folder=self.folder):
            with self.assertRaises(ValueError):
                examples.validate(hit, foreign, location=True)
            with self.assertRaises(ValueError):
                examples.clip(hit, foreign)


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class NotesWindow(Notebook):
    wait_for = library.Interface.wait_for
    launch = library.Interface.launch
    lookup = unified.SearchWindow.lookup

    def setUp(self):
        super().setUp()
        from Hasu import QApplication
        self.app = QApplication.instance() or QApplication([])
        self.enterContext(patch('workspace35.HOME', self.home))
        self.enterContext(patch('Hasu.HOME', self.home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.home/'fake.dpapi'))
        self.api = self.enterContext(patch('Hasu.completion', side_effect=AssertionError('offline')))
        self.addCleanup(self.api.assert_not_called)
        self.addCleanup(clips.Playlist.check_callbacks, self, self.enterContext(patch('sys.excepthook')))
        self.w = self.launch()
        self.w.switch('search')
        self.s = self.w.shelf

    def open_range(self, scope, body):
        s, w = self.s, self.w
        hit, = self.lookup('蓝桥', scope)
        self.assertEqual(s.kind.text(), hit.category)
        self.assertIn(body, s.context_view.toPlainText())
        self.assertIn(FULL, s.context_view.toPlainText())
        self.assertTrue(s.enter.isEnabled())
        self.assertFalse(s.save_example.isVisible())
        s.collect_example()
        self.assertEqual(self.db.execute('SELECT count(*) FROM cards').fetchone()[0], 1)
        s.enter.click()
        self.wait_for(lambda: w.current_page() == 'studio' and w.player.isPlaying())
        self.assertEqual(w.lines.currentRow(), ROWS[0])
        self.assertEqual(w.passage.rows, ROWS)
        self.assertEqual(w.passage.source.toPlainText(), FULL)
        self.assertLessEqual(w.segment[0], 2000)
        self.assertGreaterEqual(w.segment[1], 4300)
        self.assertLess(w.segment[1], 5000)
        self.wait_for(lambda: w.player.position() > 2700)
        self.assertEqual(w.passage.selected(), ROWS)
        self.assertEqual(w.passage.rows, ROWS)

    def test_passage_resumes_all_rows_and_matching_depth_through_playback(self):
        self.open_range(11, LESSON)
        self.assertEqual(self.w.passage.depth.currentText(), '深度')
        self.assertEqual(self.w.passage.notes.toPlainText(), LESSON)
        self.assertEqual(self.w.passage.output.toPlainText(), '整段译文')
        self.wait_for(lambda: not self.w.player.isPlaying())
        self.assertEqual(self.w.passage.selected(), ROWS)

    def test_personal_note_opens_the_original_full_range(self):
        self.open_range(12, MEMO)
        self.assertEqual(sentences.details(self.db, self.card), (self.key, MEMO, 0))

    def test_delayed_replay_ignores_a_shortened_selection_with_the_same_first_row(self):
        from PySide6.QtCore import QTimer
        from PySide6.QtMultimedia import QMediaPlayer
        w = self.w
        hit, = self.lookup('蓝桥', 11)
        self.s.enter.click()
        self.wait_for(w.player.isPlaying)
        w.silence()
        self.assertEqual(w.passage.selected(), hit.rows)
        delivered = Event()
        with patch.object(w, 'play', wraps=w.play) as play:
            w.resume_at = (0, hit)
            w.media_ready(QMediaPlayer.LoadedMedia)
            self.assertIsNone(w.resume_at)
            self.assertTrue(w.sentences.select(ROWS[:2]))
            self.assertEqual(w.lines.currentRow(), hit.index)
            QTimer.singleShot(0, w, delivered.set)
            self.wait_for(delivered.is_set)
            play.assert_not_called()
        self.assertEqual(w.passage.selected(), ROWS[:2])
        self.assertFalse(w.player.isPlaying())

    def test_opening_legacy_single_does_not_replace_current_explanation(self):
        hit, = self.lookup('早期版本', 10)
        self.assertIn(hit.note, self.s.context_view.toPlainText())
        self.s.enter.click()
        self.wait_for(self.w.player.isPlaying)
        self.assertEqual(self.w.lines.currentRow(), 1)
        self.assertEqual(self.w.note_for(1), SINGLE)
        self.assertFalse(self.w.passage.rows)

    def test_stale_range_is_readable_but_only_its_personal_archive_can_play(self):
        self.lookup('跨句讲解', 11)
        self.correct(2)
        self.s.play_match()
        self.assertEqual(self.w.current_page(), 'search')
        self.assertFalse(self.w.player.isPlaying())
        for scope, text in ((11, LESSON), (12, MEMO)):
            hit, = self.lookup('蓝桥', scope)
            self.assertFalse(self.s.enter.isEnabled())
            self.assertIn('复核', self.s.preview_status.text())
            self.assertIn(text, self.s.context_view.toPlainText())
            self.assertEqual(self.s.listen.isEnabled(), scope == 12)
            self.assertFalse(hit.rows)
        self.s.listen.click()
        self.wait_for(self.s.sample.isPlaying)
        self.assertEqual(self.w.current_page(), 'search')
        self.assertFalse(self.w.player.isPlaying())
