"""Use private temporary databases and generated lessons for the review page."""
import sqlite3
import sys
import time
import unittest
from contextlib import closing
from datetime import date, datetime, timedelta
from unittest.mock import patch

import test_library as library
from archive35 import backup, restore
import review354 as review


class Schedule(library.Fixtures):
    def old_db(self):
        db = self.enterContext(closing(sqlite3.connect(self.home/'收藏.sqlite3')))
        db.row_factory = sqlite3.Row
        db.execute("""CREATE TABLE cards(id INTEGER PRIMARY KEY, lesson,source,a,b,line,
                   zh,note,word,kana,base,pos,meaning,sound,due,days)""")
        db.execute("""INSERT INTO cards VALUES(1,'manual','',0,0,'食べた。','吃了','笔记',
                   '食べた','たべた','食べる','动词','吃',X'010203',123,4)""")
        db.commit()
        return db

    def test_four_delays_and_cap(self):
        self.assertEqual([review.schedule(0,i)[1] for i in range(4)],[600,1800,86400,172800])
        self.assertEqual([review.schedule(4,i)[0] for i in range(4)],[0,2,7,15])
        self.assertEqual(review.schedule(64,3),(90,90*86400))

    def test_expanding_word_intervals(self):
        days = 0
        for expected in (1,2,4,7,15,30,60,90,90):
            days = review.schedule(days,2)[0]
            self.assertEqual(days,expected)
        self.assertEqual([review.schedule(0,i)[1] for i in range(4)],
                         [600,1800,86400,172800])
        self.assertEqual([review.schedule(8,i)[0] for i in range(4)],[0,7,15,30])
        self.assertEqual(review.schedule(7,1)[0],4)

    def test_local_day_and_retry(self):
        db = self.old_db()
        late = int(datetime(2026,12,31,23,56).timestamp())
        review.grade_card(db,1,1,late)
        entry = review.entries(db)[0]
        self.assertEqual(datetime.fromtimestamp(entry['due']),datetime(2027,1,2))
        self.assertFalse(list(review.matches([entry],3,'',entry['due']-1)))
        self.assertEqual(len(list(review.matches([entry],3,'',entry['due']))),1)
        review.grade_card(db,1,0,late)
        self.assertEqual(review.entries(db)[0]['due'],late+600)
        review.grade_card(db,1,1,late+600)
        self.assertEqual(review.entries(db)[0]['due'],late+2400)
        with db:
            db.execute("UPDATE cards SET word='',days=4")
        review.grade_card(db,1,2,late)
        self.assertEqual(datetime.fromtimestamp(review.entries(db)[0]['due']),datetime(2027,1,7))

    def test_legacy_and_atomic_write(self):
        db = self.old_db()
        self.assertEqual(review.stats(db),([0]*7,0,0))
        self.assertEqual(review.entries(db)[0]['due'],123)
        self.assertFalse(review.log_exists(db))
        review.grade_card(db,1,2,500)
        r = db.execute('SELECT * FROM cards').fetchone()
        self.assertEqual((r['days'],r['due'],r['sound'],r['note']),(7,int(datetime.combine(date.fromtimestamp(500)+timedelta(days=7),datetime.min.time()).timestamp()),b'\1\2\3','笔记'))
        db.execute("""CREATE TRIGGER reject BEFORE UPDATE ON cards
                      BEGIN SELECT RAISE(ABORT,'test'); END""")
        with self.assertRaises(sqlite3.Error):
            review.grade_card(db,1,0,1000)
        self.assertEqual(len(review.history(db,1)),1)
        self.assertEqual(review.entries(db)[0]['days'],7)

    def test_history_and_streak_survive_backup(self):
        db = self.old_db()
        today = date.today()
        for delta in (7,2,1,0,0):
            at = datetime.combine(today-timedelta(days=delta),datetime.min.time())+timedelta(hours=12)
            review.grade_card(db,1,1,int(at.timestamp()))
        expected = ([0,0,0,0,1,1,2],3,5)
        self.assertEqual(review.stats(db),expected)
        db.close()
        target = self.home/'review.zip'
        backup(self.home,target)
        with closing(sqlite3.connect(self.home/'收藏.sqlite3')) as db:
            review.remove_card(db,1)
            self.assertEqual(review.history(db,1),[])
            self.assertEqual(review.stats(db),expected)
        restore(self.home,target)
        with closing(sqlite3.connect(self.home/'收藏.sqlite3')) as db:
            self.assertEqual(len(review.history(db,1)),5)
            self.assertEqual(review.stats(db),expected)


@unittest.skipUnless(sys.platform=='win32','Windows desktop')
class Page(library.Fixtures):
    launch = library.Interface.launch
    wait_for = library.Interface.wait_for

    def setUp(self):
        super().setUp()
        from Hasu import QApplication
        self.app = QApplication.instance() or QApplication([])
        self.enterContext(patch('workspace35.HOME',self.home))
        self.enterContext(patch('teaching_settings.settings_path',return_value=self.home/'fake.dpapi'))
        self.w = self.launch()
        self.page = self.w.collection

    def seed(self):
        self.w.shelf.continue_top()
        self.wait_for(lambda:self.w.player.duration()>0)
        self.w.lines.setCurrentRow(1)
        self.w.learned.click()
        self.assertTrue(self.w.bookmark(('食べた','たべた','食べる','动词','吃')))
        self.w.save_card('manual','',0,0,'また食べます。','再吃。','语法讲解',b'',
                         ('食べます','たべます','食べる','动词','吃'))
        self.w.nav['review'].click()

    def test_groups_own_schedules_and_return(self):
        self.seed()
        w,p = self.w,self.page
        self.assertIs(w.pages.currentWidget(),p)
        self.assertIn('1 句',p.learned.text())
        p.filters[1][0].click()
        self.assertEqual(len(p.ids),1)
        self.assertFalse(p.reveal.isVisible())
        self.assertEqual(p.occurrence.count(),2)
        self.assertIn('食べる',p.answer.toPlainText())
        self.assertIn('语法讲解',p.answer.toPlainText())
        p.occurrence.setCurrentIndex(1)
        self.assertTrue(p.card['sound'])
        audio_id = p.selected_id
        p.grade(3)
        self.assertFalse(review.log_exists(p.db))
        p.choose_mode(0)
        p.list.setCurrentRow(p.ids.index(audio_id))
        p.reveal.click()
        p.grades[3][0].click()
        cards = {r['id']:r for r in review.entries(p.db)}
        self.assertEqual(cards[audio_id]['days'],2)
        self.assertEqual(sum(r['days'] for r in cards.values()),2)
        self.assertEqual(p.due_count,1)
        p.choose_mode(1)
        p.occurrence.setCurrentIndex(p.occurrence.findData(audio_id))
        self.assertEqual(p.selected_id,audio_id)
        p.enqueue.click()
        self.assertEqual(p.due_count,2)
        self.assertEqual(p.card['days'],2)
        p.audio.click()
        self.wait_for(p.player.isPlaying)
        w.nav['studio'].click()
        self.assertTrue(p.player.source().isEmpty())
        self.assertIsNone(p.db)
        self.assertEqual(w.lines.currentRow(),1)
        self.assertEqual(w.edit.text(),'ご飯を食べた。')
        w.nav['review'].click()
        p.choose_mode(1)
        p.occurrence.setCurrentIndex(p.occurrence.findData(audio_id))
        self.assertEqual(p.selected_id,audio_id)
        self.assertIn('很简单',p.answer.toPlainText())
        p.examples.click()
        self.assertEqual(w.current_page(),'search')
        self.assertEqual(w.shelf.text.text(),'食べる')

    def test_blind_due_and_reappearance(self):
        self.seed()
        p = self.page
        p.filters[3][0].click()
        self.assertFalse(p.grades[0][0].isEnabled())
        self.assertNotIn('语法讲解',p.answer.toPlainText())
        self.assertNotIn('食べます',p.list.item(0).text())
        p.reveal.click()
        self.assertIn('语法讲解',p.answer.toPlainText())
        p.grades[0][0].click()
        self.assertEqual(len(p.ids),1)
        self.assertNotIn('ご飯',p.answer.toPlainText())
        p.reveal.click()
        p.grades[2][0].click()
        self.assertFalse(p.ids)
        self.assertFalse(p.original.isEnabled())
        with patch('review_ui.time.time',return_value=time.time()+601):
            p.check_due()
            self.assertEqual(len(p.ids),1)
            self.assertEqual(p.card['days'],0)
            self.assertEqual(p.chart.values[-1],2)

    def test_original_line_and_later_note(self):
        from PySide6.QtCore import QUrl
        self.seed()
        w,p = self.w,self.page
        w.switch('studio')
        w.keep_note(1,'后来保存的讲解')
        w.switch('review')
        p.filters[1][0].click()
        p.occurrence.setCurrentIndex(1)
        self.assertIn('后来保存的讲解',p.answer.toPlainText())
        p.open_line(QUrl('lesson'))
        self.wait_for(lambda:w.player.isPlaying() and w.player.position()>4050)
        self.assertEqual(w.current_page(),'studio')
        self.assertEqual(w.lines.currentRow(),1)
        self.assertIsNone(p.db)
        w.release_media()

    def test_click_blank_area(self):
        from PySide6.QtTest import QTest
        from PySide6.QtCore import Qt,QPoint
        self.seed()
        p = self.page
        for mode in (3,0):
            p.choose_mode(mode)
            self.app.processEvents()
            self.assertTrue(p.reveal.isVisible())
            self.assertGreater(p.reveal.height(),200)
            self.assertFalse(p.answer.toPlainText())
            self.assertNotIn('吃',p.list.item(0).text()+p.list.item(0).toolTip())
            self.assertFalse(p.grades[2][0].isEnabled())
            p.grade(2)
            self.assertFalse(review.log_exists(p.db))
            QTest.mouseClick(p.reveal,Qt.LeftButton,pos=QPoint(18,25))
            self.assertIn('语法讲解',p.answer.toPlainText())
            self.assertTrue(all(b.isEnabled() and b.isVisible() for b,_ in p.grades))
        p.occurrence.setCurrentIndex(1)
        self.assertTrue(p.reveal.isVisible())
        self.assertFalse(p.answer.toPlainText())
        self.assertFalse(p.grades[2][0].isEnabled())

    def test_missing_meaning(self):
        w,p = self.w,self.page
        w.save_card('manual','',0,0,'食べる。','','',b'',('食べる','たべる','食べる','动词',''))
        with patch.object(w,'definitions',return_value=([('食べる','たべる','吃')],'')) as lookup:
            w.switch('review')
            lookup.assert_not_called()
            p.reveal.click()
            self.assertIn('词典参考 · 吃',' '.join(p.answer.toPlainText().split()))
            self.assertEqual(p.card['meaning'],'')

    def test_daily_word_filter(self):
        self.seed()
        p = self.page
        self.w.save_card('manual','',0,0,'文章','','',b'')
        p.refresh()
        p.choose_mode(3)
        self.assertEqual(len(p.ids),3)
        p.words_only.click()
        self.assertEqual(len(p.ids),2)
        for _ in range(2):
            self.assertTrue(p.reveal.isVisible())
            self.assertEqual(p.cover_title.text(),p.card['word'])
            p.reveal.click()
            self.assertEqual([d.text() for _,d in p.grades],['10 分钟','30 分钟','1 天','2 天'])
            p.grades[2][0].click()
        self.assertFalse(p.ids)
        self.assertIn('下次复习',p.empty.text())
        p.words_only.click()
        self.assertEqual(len(p.ids),1)
        self.assertFalse(p.card['word'])

    def test_empty_and_search(self):
        self.w.nav['review'].click()
        p = self.page
        self.assertTrue(p.study_box.isVisible())
        self.assertIn('暂无',p.prompt.toPlainText())
        p.choose_mode(1)
        self.assertTrue(p.empty.isVisible())
        self.assertFalse(p.delete.isEnabled())
        self.w.nav['library'].click()
        self.seed()
        p.choose_mode(0)
        p.search.setText('再吃')
        self.assertEqual(len(p.ids),1)
        p.search.setText('不存在')
        self.assertFalse(p.ids)
        self.assertFalse(p.audio.isEnabled())
        p.search.clear()
        self.assertEqual(len(p.ids),2)

    def test_default_study_and_book(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        self.seed()
        p = self.page
        self.assertTrue(p.filters[review.STUDY][0].isChecked())
        self.assertEqual(len(p.ids),2)
        p.choose_mode(1)
        self.assertEqual(len(p.ids),1)
        self.assertIn('吃',p.list.item(0).text())
        self.assertIn('吃',p.answer.toPlainText())
        self.assertFalse(p.assess.isVisible())
        self.assertTrue(all(not b.isEnabled() and not b.isVisible() for b,_ in p.grades))
        p.answer.setFocus()
        QTest.keyClick(p.answer,Qt.Key_1)
        self.assertFalse(review.log_exists(p.db))
        p.search.setText('不存在')
        self.w.switch('studio')
        self.w.switch('review')
        self.assertTrue(p.filters[review.STUDY][0].isChecked())
        self.assertEqual(p.search.text(),'')
        self.assertEqual(len(p.ids),2)
        self.assertTrue(p.reveal.isVisible())

    def test_one_card_and_retries(self):
        w,p = self.w,self.page
        w.save_card('manual','',0,0,'今日は晴れ。','今天晴。','',b'')
        for text in ('雨','雲','風'):
            w.save_card('manual','',0,0,text,'','',b'',(text,'',text,'名词','释义'))
        with closing(w.connect_cards()) as db,db:
            db.execute("UPDATE cards SET due=?,days=2 WHERE word='風'",(int(time.time())+3600,))
        with patch('review354.shuffle',side_effect=lambda cards:cards.sort()) as shuffled:
            w.switch('review')
            shuffled.assert_called_once()
        self.assertEqual(len(p.ids),3)
        self.assertIn('今日は晴れ',p.prompt.toPlainText())
        self.assertNotIn('今天晴',p.prompt.toPlainText())
        self.assertFalse(p.list.count())
        self.assertFalse(p.search.isVisible())
        order = p.ids.copy()
        for i,card in enumerate(order):
            self.assertEqual(p.selected_id,card)
            self.assertTrue(p.reveal.isVisible())
            self.assertEqual(p.answer.toPlainText(),'')
            p.reveal.click()
            self.assertFalse(p.occurrence.isVisible())
            self.assertFalse(p.enqueue.isVisible())
            self.assertEqual(p.grades[2][1].text(),'1 天')
            p.grade(0 if i==0 else 2)
        self.assertEqual(p.completed,3)
        self.assertIsNone(p.card)
        self.assertFalse(p.details_box.isVisible())
        self.assertIn('下次复习',p.study_hint.text())
        self.assertFalse(p.answer.toPlainText())
        with patch('review_ui.time.time',return_value=time.time()+601):
            p.check_due()
            self.assertEqual(p.ids,order[:1])
            self.assertTrue(p.reveal.isVisible())

    def test_keep_current_on_refresh(self):
        self.seed()
        p = self.page
        first,second = p.ids
        p.reveal.click()
        with p.db:
            p.db.execute('UPDATE cards SET due=? WHERE id=?',(int(time.time())+60,second))
        p.refresh(first)
        p.reveal.click()
        with patch('review_ui.time.time',return_value=time.time()+61):
            p.check_due()
            self.assertEqual(p.ids,[first,second])
            self.assertTrue(p.answer.isVisible())
            self.assertFalse(p.list.count())

    def test_review_keyboard_and_keypad(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        self.seed()
        w,p = self.w,self.page
        for i in range(7):
            w.save_card('manual','',0,0,str(i),'','',b'')
        p.refresh()
        expected = ['1  很简单','2  记住了','3  有点难','4  忘记了']
        for enter,mod in ((Qt.Key_Return,Qt.NoModifier),(Qt.Key_Enter,Qt.KeypadModifier)):
            for key,grade in zip((Qt.Key_1,Qt.Key_2,Qt.Key_3,Qt.Key_4),(3,2,1,0)):
                with self.subTest(key=key,modifier=mod):
                    count = review.stats(p.db)[2]
                    QTest.keyClick(w.focusWidget(),key,mod)
                    self.assertEqual(review.stats(p.db)[2],count)
                    self.assertTrue(p.reveal.isVisible())
                    QTest.keyClick(w.focusWidget(),enter,mod)
                    self.app.processEvents()
                    self.assertTrue(p.answer.isVisible())
                    buttons = sorted((b for b,_ in p.grades),key=lambda b:b.x())
                    self.assertEqual([b.text() for b in buttons],expected)
                    card = p.selected_id
                    p.answer.setFocus()
                    QTest.keyClick(w.focusWidget(),key,mod)
                    self.assertEqual(review.stats(p.db)[2],count+1)
                    self.assertEqual(review.history(p.db,card)[0][1],grade)
                    self.assertTrue(p.reveal.isVisible())

    def test_review_key_guards(self):
        from PySide6.QtCore import Qt,QEvent
        from PySide6.QtGui import QKeyEvent
        from PySide6.QtTest import QTest
        self.seed()
        p = self.page
        p.choose_mode(0)
        p.search.setFocus()
        QTest.keyClick(p.search,Qt.Key_Return)
        self.assertTrue(p.reveal.isVisible())
        p.reveal.click()
        QTest.keyClick(p.search,Qt.Key_1)
        self.assertEqual(p.search.text(),'1')
        p.search.clear()
        p.list.setFocus()
        QTest.keyClick(p.list,Qt.Key_Return)
        QTest.keyClick(p.list,Qt.Key_1,Qt.ControlModifier)
        self.app.sendEvent(p.list,QKeyEvent(QEvent.KeyPress,Qt.Key_2,Qt.NoModifier,'2',True))
        self.assertFalse(review.log_exists(p.db))
        self.assertTrue(p.answer.isVisible())
        QTest.mouseClick(p.grades[3][0],Qt.LeftButton)
        self.assertEqual(review.stats(p.db)[2],1)
        QTest.keyClick(self.w.focusWidget(),Qt.Key_Enter,Qt.KeypadModifier)
        self.assertTrue(p.answer.isVisible())
