"""All fixtures use synthetic media and private temporary directories."""
import sys
import threading
import unittest
from unittest.mock import patch

import test_library as library
from captions351 import parse, attach, revision, edit_rows
from courses import content, scan, examples, read, write, timeline
from archive35 import backup, restore


class Subtitles(library.Fixtures):
    def test_formats_and_order(self):
        path = self.home/'demo.srt'
        path.write_text('1\n00:00:00,200 --> 00:00:02,900\n你好\n<i>こんにちは</i>\n', 'utf-16')
        self.assertEqual(parse(path), [[.2, 2.9, 'こんにちは', False, '你好']])
        path = path.with_suffix('.ass')
        path.write_text('[Events]\nDialogue: 0,0:00:00.20,0:00:02.90,S,,0,0,0,,'
                        r'{\an8}おはよう,友達\N早上好', 'gb18030')
        self.assertEqual(parse(path, 'ja-zh', 'gb18030')[0][2:], ['おはよう,友達', False, '早上好'])
        path = path.with_suffix('.vtt')
        path.write_text('WEBVTT\n\ncue\n00:01.200 --> 00:04.000 align:start\n'
                        '<ruby>雨<rt>あめ</rt></ruby> &amp; 雪\n\n'
                        '00:01.200 --> 00:04.000\n雨和雪', 'utf8')
        self.assertEqual(parse(path, 'ja-zh'), [[1.2, 4., '雨 & 雪', False, '雨和雪']])
        path.write_text('00:04.000 --> 00:03.000\n倒序', 'utf8')
        with self.assertRaises(ValueError):
            parse(path)

    def test_alignment_history_backup_and_search(self):
        entry = scan(self.home)[0][0]
        old = content(entry, True)
        rows = attach(old, [[4.1, 6, '', False, '午饭'], [6, 8, '', False, '吃完了']])
        self.assertEqual([r[4] for r in rows], ['你好。', '午饭 / 吃完了'])
        rows = edit_rows(rows, 1, 'time', [], [], times=[4.3, 7.8])
        write(self.folder/'timeline351.json', revision({}, old, 'import', rows))
        self.assertEqual(list(examples([entry], '午饭', False, threading.Event()))[0][2], 4.3)
        target = self.home/'archive.zip'
        backup(self.home, target)
        restore(self.home, target)
        data = timeline(self.folder)
        self.assertEqual(revision(data, rows, 'undo')['rows'], old)
        for _ in range(14):
            rows = data['rows']
            data = revision(data, rows, 'time', edit_rows(rows, 0, 'time', [], [],
                                                        times=[rows[0][0]+.1, 3]))
        self.assertEqual(len(data['undo']), 12)
        self.assertEqual(revision(data, data['rows'], 'reset')['rows'], old)
        with self.assertRaises(ValueError):
            revision(data, rows, 'time', edit_rows(rows, 1, 'time', [], [], times=[0, 2]))

    def test_pair_skips_transcription_and_persists(self):
        from recording import run
        source = str(self.folder/'audio.wav')
        events = {}
        with patch('recording.HOME', self.home), patch('recording.analyze') as asr:
            run(source, threading.Event(), events.__setitem__, 'cpu', False, top=.7, audio_only=True,
                sidecar=[[1., 5., '空は青い', False, '天空是蓝色的']])
            self.assertIn('lesson', events)
            entry = dict(folder=events['lesson'][0].parent)
            self.assertEqual(content(entry)[1], ['天空是蓝色的'])
            self.assertEqual(timeline(entry['folder'])['original'][0][4], '天空是蓝色的')
            run(source, threading.Event(), events.__setitem__, 'cpu', True,
                sidecar=[[1., 5., '', False, '蓝天']])
            asr.assert_not_called()
            self.assertEqual(content(entry)[1], ['蓝天'])
            self.assertEqual(read(entry['folder']/'turbo10.json', [])[0][2], '空は青い')

    def test_vote_and_duplicate_fragments(self):
        from study import consensus
        self.assertEqual(consensus([['别的'], ['雨', '雨'], ['雨']]), '雨')
        self.assertEqual(consensus([['中间'], [], ['结尾']]), '中间')
        self.assertEqual(consensus([[], [], []]), '')


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class Editor(library.Fixtures):
    launch = library.Interface.launch
    wait_for = library.Interface.wait_for

    def setUp(self):
        super().setUp()
        from Hasu import QApplication
        self.app = QApplication.instance() or QApplication([])
        self.enterContext(patch('workspace35.HOME', self.home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.home/'fake.dpapi'))

    def test_timing_merge_split_restore_and_manual_zh(self):
        w = self.launch()
        w.shelf.continue_top()
        self.wait_for(lambda: w.player.duration() > 0)
        old = w.timeline
        w.keep_note(0, '模拟讲解')
        w.save_zh('手动译文')
        w.learned.click()
        w.apply_timeline('time', edit_rows(old, 0, 'time', [], [], times=[.5, 3]))
        self.assertEqual(w.rows[0][1:3], ['こんにちは！', '模拟讲解'])
        self.assertTrue(w.learned.isChecked())
        w.edit_timeline('merge')
        self.assertEqual(w.rows[0][1], 'こんにちは！ご飯を食べた。')
        self.assertEqual(w.zh, ['手动译文 / 吃饭了。'])
        self.assertEqual(len(scan(self.home)[0][0]['learned']), 0)
        rows = edit_rows(w.timeline, 0, 'split', [], w.zh, split=('こんにちは！', 'ご飯を食べた。', 3.5))
        w.apply_timeline('split', rows)
        self.assertEqual(w.cues[1][0], 3.5)
        w.edit_timeline('delete')
        w.apply_timeline('undo')
        self.assertEqual(len(w.cues), 2)
        w.apply_timeline('reset')
        self.assertEqual(w.zh[0], '手动译文')
        self.assertEqual(w.note_for(0), '模拟讲解')
        self.assertEqual(w.saved_marks, {'0|こんにちは。'})
        self.assertEqual(w.timeline, old)
        self.assertEqual(read(self.folder/'edits.json', {}), {'0|こんにちは。':'こんにちは！'})

    def test_kana_click_blind_and_ocr_confirmation(self):
        w = self.launch()
        w.shelf.continue_top()
        self.wait_for(lambda: w.player.duration() > 0)
        key = w.key_at(0)
        w.lines.setCurrentRow(1)
        w.subtitle_mode.setCurrentIndex(4)
        self.assertIn('〔', w.jp_caption.text())
        with patch.object(w, 'lookup') as lookup:
            w.jp_caption.linkActivated.emit('0')
            lookup.assert_called_once_with(0)
            w.blind.setChecked(True)
            self.assertEqual(w.jp_caption.text(), '')
            w.jp_caption.linkActivated.emit('0')
            self.assertEqual(lookup.call_count, 1)
        w.blind.setChecked(False)
        with patch('subtitle_ui.QInputDialog.getText', return_value=('已修改', True)) as ask:
            w.crop_done(w.course, 0, key, '过期')
            ask.assert_not_called()
            w.crop_done(w.course, 1, w.key_at(1), '本句')
            self.assertEqual(w.zh, ['你好。', '已修改'])
            w.stop.set()
            w.crop_done(w.course, 1, w.key_at(1), '取消')
            self.assertEqual(ask.call_count, 1)
