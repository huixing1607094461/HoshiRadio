"""Offline 3.6.1 tests using synthetic audio, timelines and API replies."""
from contextlib import closing
import sys
import time
import unittest
from unittest.mock import patch

import test_library as library
import review354
import sentences


class Rules(unittest.TestCase):
    def test_pauses_grammar_and_boundaries(self):
        lines = [(0,1,'待って。'),(1,2,'今日ここに'),(3,4,'来られたのは'),(4.3,6,'みんなのおかげです。'),
                 (6,7,'実は'),(9,10,'はい。')]
        for i in (1,2,3):
            self.assertEqual(sentences.suggest(lines,i),(1,2,3))
        self.assertEqual(sentences.suggest(lines,4),(4,))

    def test_bad_ai_bounds(self):
        req = sentences.BoundaryRequest(1,2,tuple(range(5)),'',{},())
        for s in ('no','[1,2]','[1,6]','[true,4]','[4,2]','[1,3,5]'):
            self.assertEqual(req.run(lambda *_:s),())


@unittest.skipUnless(sys.platform=='win32','Windows desktop')
class Desktop(library.Fixtures):
    launch = library.Interface.launch
    wait_for = library.Interface.wait_for

    def setUp(self):
        super().setUp()
        from Hasu import QApplication
        self.app = QApplication.instance() or QApplication([])
        self.enterContext(patch('workspace35.HOME',self.home))
        self.enterContext(patch('teaching_settings.settings_path',return_value=self.home/'fake.dpapi'))
        self.api = self.enterContext(patch('Hasu.completion',return_value='[2,4]'))
        self.text = ['こんにちは。','今日ここに','来られたのは','皆さんのおかげです。','ありがとう。']
        library.write(self.folder/'turbo10.json',[[i*2,i*2+1,x,False] for i,x in enumerate(self.text)])
        library.write(self.folder/'ocr-0.7.json',['','今天','','多亏了大家。',''])
        self.open()

    def open(self):
        self.w = w = self.launch()
        w.today.resume.click()
        self.wait_for(lambda:w.player.duration()>0)
        self.s = w.sentences
        w.lines.setCurrentRow(2)

    def test_manual_grades_home_and_remove(self):
        w,s = self.w,self.s
        s.smart.click()
        self.assertEqual(w.passage.rows,(1,2,3))
        s.hard.click()
        self.api.assert_not_called()
        card, = s.saved
        w.switch('home')
        self.assertEqual(w.today.info['hard'],{card})
        w.today.actions[2][-1].click()
        p = w.collection
        self.assertTrue(p.reveal.isVisible())
        self.assertFalse(p.hard_button.isVisible())
        p.show_answer()
        p.grade(2)
        w.switch('home')
        self.assertEqual(w.today.info['practiced'],1)
        self.assertEqual(w.today.info['hard'],{card})
        s.open_book()
        self.assertEqual(p.ids,[card])
        self.assertEqual(p.mode,review354.HARD)
        self.assertGreater(p.card['days'],0)
        p.hard_button.click()
        w.switch('home')
        self.assertFalse(w.today.info['hard'])
        self.assertEqual(w.today.info['practiced'],1)
        w.switch('studio')
        s.restore(card)
        s.save('today')
        with closing(w.connect_cards()) as db:
            row = db.execute('SELECT days,due FROM cards').fetchone()
            self.assertEqual(row[0],1)
            self.assertLessEqual(row[1],time.time())
            review354.grade_card(db,card,0,int(time.time()))
        s.save('hard')
        w.switch('home')
        self.assertEqual(w.today.info['hard'],{card})
        self.assertEqual(w.today.info['practiced'],1)
        with closing(w.connect_cards()) as db:
            review354.remove_card(db,card)
            self.assertFalse(sentences.manual(db))
            self.assertEqual(db.execute('SELECT count(*) FROM drills361').fetchone()[0],0)

    def test_snapshot_reopen_archive_and_link(self):
        from PySide6.QtCore import QUrl
        w,s = self.w,self.s
        self.api.return_value='【整段译文】谢谢大家【整段讲解】跨行语法'
        s.suggest()
        w.passage.explain.click()
        self.wait_for(lambda:w.passage.job is None and not w.tasks.unfinished_tasks)
        with patch('sentence_ui.QInputDialog.getMultiLineText',return_value=('听清助词',True)):
            self.assertTrue(s.save('memo'))
        s.save('save')
        self.assertEqual(len(s.saved),1)
        self.assertFalse((self.folder/'timeline351.json').exists())
        w.close()
        target = self.home/'archive.zip'
        library.backup(self.home,target)
        library.restore(self.home,target)
        self.open()
        w,s = self.w,self.s
        card, = s.saved
        self.assertEqual(s.locations[card],(1,2,3))
        self.assertEqual(s.saved[card]['memo'],'听清助词')
        s.restore(card)
        w.play(True)
        self.assertEqual(w.segment,(1780,7200,True))
        w.switch('review')
        p = w.collection
        p.choose_mode(2)
        self.assertEqual(p.card['zh'],'谢谢大家')
        self.assertEqual(p.card['note'],'跨行语法')
        self.assertGreater(len(p.card['sound']),10000)
        self.assertIn('听清助词',p.answer.toPlainText())
        p.open_line(QUrl('range'))
        self.wait_for(lambda:w.player.duration()>0)
        self.assertEqual(w.passage.rows,(1,2,3))
        self.assertEqual(self.api.call_count,1)

    def test_relocate_after_edit_and_split(self):
        from captions351 import edit_rows
        from PySide6.QtWidgets import QMessageBox
        w,s = self.w,self.s
        s.suggest()
        s.save('hard')
        card, = s.saved
        w.lines.setCurrentRow(2)
        w.edit.setText('来たのは')
        w.correct()
        self.assertFalse(s.locations[card])
        s.restore(card)
        self.assertIn('重新',w.status.text())
        s.select((1,2,3))
        with patch.object(QMessageBox,'question',return_value=QMessageBox.Yes):
            s.relink(card)
        self.assertEqual(w.passage.rows,(1,2,3))
        w.lines.setCurrentRow(2)
        data = edit_rows(w.timeline,2,'split',[],w.zh,split=('来た','のは',4.5))
        w.apply_timeline('split',data)
        self.wait_for(lambda:w.player.duration()>0)
        self.assertFalse(s.locations[card])
        self.assertEqual(s.saved[card]['line'],'\n'.join(self.text[1:4]))
        self.assertTrue(s.saved[card]['hard'])

    def test_ai_confirm_and_late_reply(self):
        from PySide6.QtWidgets import QMessageBox
        w,s = self.w,self.s
        with patch.object(QMessageBox,'question',return_value=QMessageBox.No):
            s.ask()
        self.api.assert_not_called()
        with patch.object(QMessageBox,'question',return_value=QMessageBox.Yes):
            s.ask()
            self.wait_for(lambda:not w.tasks.unfinished_tasks and s.job is None)
            self.assertEqual(w.passage.rows,(1,2,3))
            self.assertEqual(set(self.api.call_args.args[-1]),{'目标行','台词'})
            w.lines.setCurrentRow(2)
            s.ask()
            w.lines.setCurrentRow(4)
            self.wait_for(lambda:not w.tasks.unfinished_tasks)
            w.tick()
            self.assertEqual(s.selected(),(4,))

    def test_dictation_uses_single_cue_and_shared_activity_clock(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        w = self.w
        self.s.smart.click()
        self.assertEqual(w.passage.rows,(1,2,3))
        state = w.lines.currentRow(),w.passage.rows,w.player.position()
        activity = w.today.activity
        activity.tick(leave=True)
        marks = set(activity.marks)
        w.open_dictation()
        dialog = w.dictation_dialog
        try:
            self.wait_for(lambda: activity.playing and dialog.session.player.duration()>0)
            self.assertEqual(dialog.session.player.duration(),1000)
            self.assertFalse(w.player.isPlaying())
            dialog.session.stop()
            self.assertFalse(activity.playing)
            activity.tick(leave=True)
            QTest.keyClick(dialog.input,Qt.Key_A)
            self.assertGreater(activity.read_until,activity.last)
            dialog.replay.click()
            self.wait_for(lambda: activity.playing)
        finally:
            dialog.reject()
        self.assertFalse(activity.playing)
        self.assertEqual(activity.marks,marks)
        self.assertEqual((w.lines.currentRow(),w.passage.rows,w.player.position()),state)

    def test_pure_listening_covers_burned_in_subtitles_on_video(self):
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QImage, QColor, QPainter
        from PySide6.QtMultimedia import QVideoFrame
        w,v = self.w,self.w.video
        w.stack.setCurrentWidget(v)
        w.blind.setChecked(True)
        for size in ((640,360),(240,320),(960,180)):
            frame = QImage(*size,QImage.Format_ARGB32)
            red = QColor('#fc0811')
            frame.fill(red)
            v.videoSink().setVideoFrame(QVideoFrame(frame))
            for level in (1,0):
                w.blind_level.setCurrentIndex(level)
                self.app.processEvents()
                output = QImage(v.viewport().size(),QImage.Format_RGBA8888)
                output.fill(Qt.black)
                with QPainter(output) as painter:
                    v.scene().render(painter)
                # The entire source frame must disappear, including nonstandard caption positions.
                self.assertEqual(max(bytes(output.constBits())[::4])>150,level==1,size)

    def test_blind_shortcuts_replay_without_changing_the_exercise(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QMessageBox
        w,s = self.w,self.s
        w.blind.setChecked(True)
        with patch.object(s,'extend') as extend, patch.object(s,'save') as save, \
                patch.object(QMessageBox,'question',return_value=QMessageBox.No) as ask:
            for level in range(3):
                w.blind_level.setCurrentIndex(level)
                w.reveal.setFocus()
                QTest.keyClick(w.reveal,Qt.Key_R)
                self.assertEqual(w.segment[:2],(3780,5200))
                w.silence()
                for peek in (False,True):
                    if peek:
                        QTest.mousePress(w.reveal,Qt.LeftButton)
                    self.assertEqual(w.peeking,peek)
                    QTest.keyClick(w.reveal,Qt.Key_Up,Qt.ShiftModifier)
                    for key in (Qt.Key_A,Qt.Key_D,Qt.Key_E):
                        QTest.keyClick(w.reveal,key)
                    if peek:
                        QTest.mouseRelease(w.reveal,Qt.LeftButton)
                self.assertEqual(w.blind_stage(),level)
            extend.assert_not_called()
            save.assert_not_called()
            ask.assert_not_called()

    def test_filters_and_shortcuts(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        w,s = self.w,self.s
        w.lines.setFocus()
        QTest.keyClick(w.lines,Qt.Key_Up,Qt.ShiftModifier)
        self.assertEqual(s.selected(),(1,2))
        QTest.keyClick(w.lines,Qt.Key_D)
        self.assertEqual(len(s.saved),1)
        QTest.keyClick(w.lines,Qt.Key_R)
        self.assertEqual(w.segment[:2],(1780,5200))
        w.silence()
        QTest.keyClick(w.lines,Qt.Key_Escape)
        self.assertFalse(w.passage.rows)
        QTest.keyClick(w.lines,Qt.Key_A)
        w.learned.click()
        w.keep_note(w.lines.currentRow(),'句型')
        w.saved_words={'今日':'已收藏'}
        for mode,expected in [(1,[1]),(2,[0,2,3,4]),(3,[1,2]),(4,[1]),(5,[1]),(6,[1,2])]:
            s.filter.setCurrentIndex(mode)
            self.assertEqual([i for i in w.cues if not w.lines.item(i).isHidden()],expected)
        w.edit.setFocus()
        before = len(s.saved)
        QTest.keyClick(w.edit,Qt.Key_D)
        self.assertEqual(before,len(s.saved))
        self.assertIn('d',w.edit.text())
        self.api.assert_not_called()

    def test_gutter_fullscreen_and_explanation_guard(self):
        from PySide6.QtCore import Qt,QPoint
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QMessageBox
        w,s = self.w,self.s
        s.suggest()
        s.save('save')
        w.lines.setCurrentRow(0)
        w.lines.scrollToItem(w.lines.item(1))
        self.app.processEvents()
        y = w.lines.visualItemRect(w.lines.item(1)).center().y()
        QTest.mouseClick(w.lines.viewport(),Qt.LeftButton,Qt.NoModifier,QPoint(6,y))
        self.assertEqual(w.passage.rows,(1,2,3))
        w.lines.setFocus()
        with patch.object(QMessageBox,'question',return_value=QMessageBox.No) as confirm:
            QTest.keyClick(w.lines,Qt.Key_E)
            confirm.assert_called_once()
            self.api.assert_not_called()
        QTest.keyClick(w.lines,Qt.Key_F11)
        self.assertTrue(w.isFullScreen())
        QTest.keyClick(w.lines,Qt.Key_Escape)
        self.assertFalse(w.isFullScreen())

    def test_corrupt_anchor_rejected_before_restore(self):
        w,s = self.w,self.s
        s.save('hard')
        with closing(w.connect_cards()) as db,db:
            db.execute("UPDATE ranges361 SET anchor='[1]'")
        target = self.home/'bad.zip'
        library.backup(self.home,target)
        with closing(w.connect_cards()) as db,db:
            db.execute("UPDATE ranges361 SET anchor=''")
        with self.assertRaises(ValueError):
            library.restore(self.home,target)
        with closing(w.connect_cards()) as db:
            self.assertEqual(db.execute('SELECT anchor FROM ranges361').fetchone()[0],'')
