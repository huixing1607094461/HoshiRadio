"""3.5.2 fixtures use synthetic programs and temporary review databases."""
import io
import shutil
import sys
import threading
import unittest
from unittest.mock import patch
import wave

import test_library as library
from courses import programs, scan, write, update_info
from examples352 import Matcher, search, clip, vocabulary, highlights, STATES


class Concordance(library.Fixtures):
    def setUp(self):
        super().setUp()
        self.stop = threading.Event()
        self.entries = scan(self.home)[0]

    def find(self, query, forms=True, scope=0, terms=()):
        return list(search(self.entries, query, forms, self.stop, scope, terms))

    def test_reverse_and_grammar(self):
        write(self.folder/'turbo10.json', [[0,3,'食べてみたい。',False], [4,8,'楽しかったよ。',False]])
        self.assertEqual(self.find('食べない')[0].index, 0)
        self.assertFalse(self.find('食べない', forms=False))
        self.assertEqual(self.find('楽しい')[0].match, '楽しかっ')
        hit = self.find('～てみる', False, 3)[0]
        self.assertIn('试着', hit.extra)
        self.assertEqual(hit.match, 'てみたい')
        self.assertEqual(hit.after, '楽しかったよ。')
        self.assertTrue(Matcher('～てみる', False, 3, ()).match('飲んでみた。', ''))
        self.assertFalse(self.find('食べる', scope=2))

    def test_alias_corrections_and_audio(self):
        write(self.folder/'notebook35.json', {'4|ご飯を食べた。':{'zh':'小晴吃饭了', 'notes':{'ご飯を食べた。':'过去式'}}})
        (self.folder/'offset32.txt').write_text('0.5', 'ascii')
        terms = [('示例', '角色', '春野晴', 'Haru', '小晴|はるちゃん')]
        hit = self.find('はるちゃん', False, 4, terms)[0]
        self.assertEqual((hit.kind, hit.start, hit.note), ('人名', 4.5, '过去式'))
        self.assertEqual(hit.before, 'こんにちは！')
        self.assertEqual(self.find('小晴', False, 2)[0].index, 1)
        with wave.open(io.BytesIO(clip(hit, None)), 'rb') as sound:
            self.assertAlmostEqual(sound.getnframes()/16000, 4.34, places=2)
        self.stop.set()
        self.assertFalse(self.find('小晴', False, 2))

    def test_grouped_variants(self):
        update_info(self.folder, dict(source=str(self.home/'video.mp4')))
        other = shutil.copytree(self.folder, self.folder.with_name('2'*20))
        update_info(other, dict(audio=True))
        self.entries = programs(scan(self.home)[0])
        self.assertEqual(len(self.find('食べる')), 1)
        write(other/'edits.json', {'4|ご飯を食べた。':'お菓子を食べた。'})
        self.assertEqual(len(self.find('食べる')), 2)

    def test_whole_tokens(self):
        words = [('食べ', '', '食べる'), ('た', '', 'た'), ('赤飯', '', '赤飯')]
        normalized = ['食べる', 'た', '赤飯']
        self.assertEqual(highlights(words, normalized, {'食べる':'学习中', '飯':'已收藏'}), {0:'学习中'})
        self.assertEqual(highlights(words, normalized, {'食べた':'已收藏'}), {0:'已收藏',1:'已收藏'})


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class ExamplesInterface(library.Fixtures):
    launch = library.Interface.launch
    wait_for = library.Interface.wait_for

    def setUp(self):
        super().setUp()
        from Hasu import QApplication
        self.app = QApplication.instance() or QApplication([])
        self.enterContext(patch('workspace35.HOME', self.home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.home/'fake.dpapi'))

    def test_preview_and_collect(self):
        w = self.launch()
        s = w.shelf
        s.continue_top()
        self.wait_for(lambda:w.player.duration()>0)
        w.seek(1350)
        initial = w.player.position()
        s.find_examples('食べる')
        self.wait_for(lambda:len(s.result_set)==1)
        self.assertIn('食べた', s.context_view.toPlainText())
        s.listen.click()
        self.wait_for(lambda:s.sample.position()>100)
        self.assertEqual(w.current_page(), 'search')
        self.assertEqual(w.player.position(), initial)
        self.assertEqual(w.lines.currentRow(), 0)
        s.save_example.click()
        s.save_example.click()
        s.scope.setCurrentIndex(5)
        s.text.clear()
        s.search()
        self.wait_for(lambda:len(s.result_set)==1)
        self.assertTrue(s.selected_hit().card)
        s.preview()
        self.wait_for(lambda:s.sample.position()>100)
        s.play_match()
        self.wait_for(lambda:w.player.isPlaying())
        self.assertEqual(w.lines.currentRow(), 1)
        self.assertFalse(s.sample.isPlaying())

    def test_first_search_fits_before_opening_the_collection(self):
        w = self.launch()
        w.switch('search')
        w.resize(1120,670)
        self.app.processEvents()
        self.assertEqual(w.width(),1120)
        self.assertTrue(w.shelf.text.isVisible())
        w.switch('review')
        self.assertTrue(w.collection.study_box.isVisible())
        w.collection.choose_mode(0)
        self.assertTrue(w.collection.catalog.isVisible())

    def test_locked_collection_does_not_hide_transcript_hits(self):
        from contextlib import closing
        w = self.launch()
        w.save_card(self.folder.name, '', 4, 8, 'ご飯を食べた。', '', '', b'',
                    ('ご飯', 'ごはん', 'ご飯', '名词', '米饭'))
        w.switch('search')
        s = w.shelf
        s.forms.setChecked(False)
        s.text.setText('飯')
        with closing(w.connect_cards()) as db:
            db.execute('BEGIN EXCLUSIVE')
            s.search()
            self.wait_for(lambda: not s.stop_btn.isVisible())
            self.assertEqual([hit.category for hit in s.result_set], ['台词'])
            self.assertIn('收藏', s.message.text())
            self.assertNotIn(str(self.home), s.message.text())
            db.rollback()
        s.search()
        self.wait_for(lambda: not s.stop_btn.isVisible())
        self.assertCountEqual([hit.category for hit in s.result_set], ['台词', '生词'])

    def test_highlights_and_review(self):
        w = self.launch()
        w.shelf.continue_top()
        self.wait_for(lambda:w.player.duration()>0)
        w.lines.setCurrentRow(1)
        self.assertTrue(w.bookmark(('食べる','たべる','食べる','动词','吃')))
        i = next(i for i,word in enumerate(w.words.data) if word[2]=='食べる')
        self.assertEqual(w.words.states[i], '已收藏')
        self.assertIn(STATES['已收藏'], w.jp_caption.text())
        for days, state in [(1,'学习中'), (0,'待加强'), (8,'已掌握')]:
            with w.connect_cards() as db:
                db.execute('UPDATE cards SET days=?,due=1', (days,))
            db.close()
            w.refresh_vocabulary()
            self.assertEqual(w.words.states[i], state)
        w.colors.setChecked(False)
        self.assertFalse(w.words.states)
        self.assertNotIn('background-color', w.jp_caption.text())
        w.colors.setChecked(True)
        w.blind.setChecked(True)
        self.assertEqual(w.jp_caption.text(), '')
        w.blind.setChecked(False)
        self.assertIn(STATES['已掌握'], w.jp_caption.text())
        self.assertEqual(vocabulary(w.db_path), {'食べる':'已掌握'})

    def test_archive_only_and_stale(self):
        w = self.launch()
        w.shelf.continue_top()
        self.wait_for(lambda:w.player.duration()>0)
        s = w.shelf
        w.lines.setCurrentRow(1)
        w.bookmark(('食べた','たべた','食べる','动词','饮食'))
        s.find_examples('飲み物')
        old = s.run_id
        s.scope.setCurrentIndex(5)
        s.text.setText('饮食')
        s.search()
        self.wait_for(lambda:s.result_set)
        s.show_results(old, [], '过期')
        self.assertNotEqual(s.message.text(), '过期')
        self.assertIn('饮食', s.selected_hit().extra)
        write(self.folder/'edits.json', {'4|ご飯を食べた。':'ご飯を食べます。'})
        s.play_match()
        self.assertEqual(w.current_page(), 'search')
        self.assertIn('重新搜索', s.preview_status.text())
        s.search()
        self.wait_for(lambda:s.result_set)
        self.assertEqual(s.selected_hit().index, -1)
        s.preview()
        self.wait_for(lambda:s.sample.position()>100)
        w.switch('library')
        self.assertFalse(s.sample.isPlaying())
