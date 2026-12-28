"""Switch saved examples in temporary courses with two distinct generated WAVs."""
from contextlib import closing
from pathlib import Path
import sys
import time
import unittest
from unittest.mock import Mock, patch
import wave

import test_library as library
import review354 as review


@unittest.skipUnless(sys.platform=='win32','Windows desktop')
class ScenePage(library.Fixtures):
    launch = library.Interface.launch
    wait_for = library.Interface.wait_for

    def setUp(self):
        super().setUp()
        from Hasu import QApplication
        self.app = QApplication.instance() or QApplication([])
        self.enterContext(patch('workspace35.HOME',self.home))
        self.enterContext(patch('teaching_settings.settings_path',return_value=self.home/'fake.dpapi'))
        self.other = self.folder.parent/('2'*20)
        self.other.mkdir()
        with wave.open(str(self.other/'audio.wav'),'wb') as f:
            f.setparams((1,2,16000,0,'NONE',''))
            f.writeframes(b'\x01\x00'*(16000*7))
        library.write(self.other/'turbo10.json',[[1,5,'パンを食べます。',False]])
        for folder,title in ((self.folder,'测试甲'),(self.other,'测试乙')):
            library.update_info(folder,dict(title=title,source=str(folder/'audio.wav')))
        self.w = self.launch()
        self.p = self.w.collection

    def test_closing_does_not_switch_sentence_when_player_resets(self):
        w = self.w
        w.open_entry(next(entry for entry in library.scan(self.home)[0] if entry['folder']==self.folder))
        self.wait_for(lambda: w.player.duration()>0)
        w.follow.setChecked(True)
        w.lines.setCurrentRow(1)
        w.seek(5100)
        self.wait_for(lambda: w.player.position()>4500)
        self.assertEqual(w.lines.currentRow(),1)
        swaps = []
        w.lines.currentRowChanged.connect(swaps.append)
        self.assertTrue(w.close())
        w.player.positionChanged.emit(0)
        self.app.processEvents()
        self.assertEqual(swaps,[])
        self.assertEqual(w.lines.currentRow(),1)
        self.assertTrue(w.player.source().isEmpty())

    def pair(self):
        for folder,a,b,line,word,meaning in (
                (self.folder,4,8,'ご飯を食べた。','食べた','吃饭'),
                (self.other,1,5,'パンを食べます。','食べます','吃面包')):
            source = folder/'audio.wav'
            self.w.save_card(folder.name,str(source),a,b,line,'','',source.read_bytes(),
                             (word,'','食べる','动词',meaning))
        with closing(self.w.connect_cards()) as db:
            self.first,self.second = [r[0] for r in db.execute('SELECT id FROM cards ORDER BY id')]
            review.grade_card(db,self.second,2,int(time.time()))
        self.w.switch('review')
        self.p.choose_mode(1)

    def schedule(self):
        db = self.p.db
        return (db.total_changes,list(db.execute('SELECT id,days,due FROM cards ORDER BY id')),
                list(db.execute('SELECT * FROM reviews354 ORDER BY rowid')))

    def check_scene(self, card, folder, title, stamp, phrase, meaning, target):
        p = self.p
        self.assertEqual((p.selected_id,p.occurrence.currentData(),p.ids),(card,card,[card]))
        self.assertEqual(p.target[0]['folder'],folder)
        self.assertEqual(p.target[1],target)
        answer = p.answer.toPlainText()
        for text in ('原形','食べる','收藏词形',p.card['word'],'句中搭配',phrase,title,stamp,meaning):
            self.assertIn(text,answer)
        self.assertIn(title,p.source.text())
        self.assertIn(stamp,p.source.text())
        item = p.list.currentItem()
        self.assertIn(meaning,item.text())
        self.assertEqual(item.toolTip(),item.text())
        self.assertEqual(item.icon().cacheKey(),p.badges[p.state.text()].cacheKey())
        p.original.click()
        self.wait_for(p.player.isPlaying)
        self.assertEqual(Path(p.player.source().toLocalFile()),folder/'audio.wav')
        self.assertEqual(p.end,int(p.card['b']*1000)+200)
        p.audio.click()
        self.wait_for(p.player.isPlaying)
        self.assertEqual(bytes(p.buffer.data()),(folder/'audio.wav').read_bytes())

    def test_switching_changes_source_audio_and_list_but_not_history(self):
        self.pair()
        p = self.p
        before = self.schedule()
        self.assertTrue(p.random_example.isVisible())
        self.assertIn('2 句',p.list.currentItem().text())
        self.check_scene(self.first,self.folder,'测试甲','00:04','ご飯を食べた','吃饭',1)
        p.random_example.click()
        self.assertFalse(p.player.isPlaying())
        self.assertFalse(p.buffer.isOpen())
        self.assertIsNone(p.pending)
        self.check_scene(self.second,self.other,'测试乙','00:01','パンを食べます','吃面包',0)
        p.occurrence.setCurrentIndex(p.occurrence.findData(self.first))
        self.assertEqual(p.selected_id,self.first)
        self.assertFalse(p.player.isPlaying())
        p.grade(0)
        self.assertEqual(self.schedule(),before)

    def test_random_uses_only_other_matched_cards_and_missing_media_falls_back(self):
        self.pair()
        p = self.p
        self.w.save_card('manual','',0,0,'魚を食べた。','','',b'',('食べた','','食べる','动词','吃鱼'))
        p.refresh(self.first)
        self.assertEqual(p.occurrence.count(),3)
        p.search.setText('食べた')
        self.assertIn('2 句',p.list.currentItem().text())
        self.assertEqual(p.occurrence.count(),2)
        self.assertEqual(p.occurrence.findData(self.second),-1)
        before = self.schedule()
        p.occurrence.setCurrentIndex(p.occurrence.findData(self.first))
        p.random_example.click()
        self.assertEqual(p.card['lesson'],'manual')
        self.assertFalse(p.audio.isEnabled())
        p.random_example.click()
        self.assertEqual(p.selected_id,self.first)
        source = self.folder/'audio.wav'
        saved = source.read_bytes()
        source.rename(self.folder/'relocated.wav')
        p.original.click()
        self.wait_for(p.player.isPlaying)
        self.assertTrue(p.archived)
        self.assertEqual(bytes(p.buffer.data()),saved)
        self.assertEqual(self.schedule(),before)

    def test_search_limits_choices_and_refresh_cannot_restore_an_excluded_example(self):
        self.pair()
        p = self.p
        before = self.schedule()
        p.search.setText('パン')
        p.refresh(self.first)
        self.assertEqual(p.ids,[self.second])
        self.assertIn('1 句',p.list.currentItem().text())
        self.assertFalse(p.occurrence.isVisible())
        self.assertFalse(p.random_example.isVisible())
        p.choose_random()
        self.assertEqual(p.selected_id,self.second)
        p.search.setText('食べる')
        self.assertEqual(p.occurrence.count(),2)
        p.choose_mode(0)
        p.reveal.click()
        self.assertTrue(p.occurrence.isVisible())
        self.assertFalse(p.random_example.isVisible())
        p.occurrence.setCurrentIndex(p.occurrence.findData(self.second))
        self.assertEqual(p.selected_id,self.second)
        self.assertTrue(p.reveal.isVisible())
        p.search.setText('パン')
        p.reveal.click()
        self.assertFalse(p.occurrence.isVisible())
        p.choose_example(0)
        self.assertEqual(p.selected_id,self.second)
        self.assertEqual(self.schedule(),before)

    def test_home_quiz_and_study_never_offer_another_scene(self):
        self.pair()
        p = self.p
        before = self.schedule()
        for mode in (review.STUDY,3,0):
            if mode==0:
                p.practice_group('临时自测',{self.first})
            else:
                p.choose_mode(mode)
            self.assertEqual(p.ids,[self.first])
            p.reveal.click()
            self.assertFalse(p.occurrence.isVisible())
            self.assertFalse(p.random_example.isVisible())
            p.choose_example(1)
            p.choose_random()
            self.assertEqual(p.selected_id,self.first)
        self.assertEqual(self.schedule(),before)
        p.grades[0][0].click()
        self.assertFalse(p.ids)
        self.assertEqual(len(review.history(p.db,self.first)),1)
        self.assertEqual(len(review.history(p.db,self.second)),1)

    def test_single_manual_card_has_no_audio_or_switch(self):
        self.w.save_card('manual','',0,0,'<例>。','','',b'',('雲','','雲','名词','云'))
        self.w.switch('review')
        p = self.p
        p.choose_mode(1)
        self.assertFalse(p.occurrence.isVisible())
        self.assertFalse(p.random_example.isVisible())
        self.assertFalse(p.audio.isEnabled())
        self.assertFalse(p.original.isEnabled())
        self.assertIn('手动讲解',p.answer.toPlainText())
        self.assertIn('<例>。',p.answer.toPlainText())
        self.assertNotIn('句中搭配',p.answer.toPlainText())
        self.assertFalse(review.log_exists(p.db))

    def test_studio_token_and_inflection_use_the_same_tokenizer(self):
        import sudachipy
        from practice import tokenize
        tokenizer = self.w.tokenizer = sudachipy.Dictionary().tokenizer()
        for line in ('ご飯を食べた。','パンを食べます。'):
            word = next(w for w in tokenize(tokenizer,line,{'食べる':'吃'}) if w[2]=='食べる')
            self.w.save_card('manual','',0,0,line,'','',b'',word)
        self.w.switch('review')
        p = self.p
        with patch.object(review,'collocation',wraps=review.collocation) as lookup:
            p.choose_mode(1)
            for _ in range(2):
                self.assertIs(lookup.call_args.args[1],tokenizer)
                answer = p.answer.toPlainText()
                self.assertIn('收藏词形 · '+p.card['word'],answer)
                self.assertIn(p.card['pos'],answer)
                self.assertIn('句中搭配\n'+p.card['line'].rstrip('。')+'\n',answer)
                p.random_example.click()

    def test_tokenizer_failure_keeps_saved_examples_readable(self):
        from sudachipy.errors import SudachiError
        self.pair()
        p = self.p
        before = self.schedule()
        p.tokenizer = Mock()
        p.tokenizer.tokenize.side_effect = SudachiError('test dictionary unavailable')
        p.random_example.click()
        self.assertEqual(p.selected_id,self.second)
        answer = p.answer.toPlainText()
        self.assertIn('パンを食べます。',answer)
        self.assertNotIn('句中搭配',answer)
        self.assertNotIn('活用参考',answer)
        self.assertEqual(self.schedule(),before)
