"""3.5 uses only synthetic courses during tests."""
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import wave
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'src'))
from archive35 import backup, restore, META, FORMAT
from courses import scan, write, read, examples, update_info


class Fixtures(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name)
        self.folder=self.home/'lessons'/('1'*20)
        self.folder.mkdir(parents=True)
        with wave.open(str(self.folder/'audio.wav'),'wb') as f:
            f.setparams((1,2,16000,0,'NONE',''))
            f.writeframes(bytes(16000*2*12))
        write(self.folder/'turbo10.json',[[0,3,'こんにちは。',False],[4,8,'ご飯を食べた。',False]])
        write(self.folder/'ocr-0.7.json',['你好。','吃饭了。'])
        write(self.folder/'edits.json',{'0|こんにちは。':'こんにちは！'})


class Data(Fixtures):
    def test_old_course_and_search(self):
        entries, skipped=scan(self.home)
        self.assertEqual((len(entries),skipped,entries[0]['length']),(1,0,12000))
        write(self.folder/'notebook35.json',{'4|ご飯を食べた。':{'zh':'吃了饭。'}})
        for key,idx in [('吃了饭',1),('こんにちは！',0)]:
            matches=list(examples(entries,key,False,threading.Event()))
            self.assertEqual(matches[0][1],idx)
        update_info(self.folder,dict(pin=True,title='课堂',tag='示例'))
        self.assertEqual(scan(self.home)[0][0]['title'],'课堂')

    def test_archive_isolation_and_rollback_snapshot(self):
        original=self.home/'自定义词库.tsv'
        original.write_text('before',encoding='utf8')
        target=self.home/'backup.zip'
        for name in ['teaching.dpapi','account.txt','sample.mp4']:
            (self.folder/name).write_bytes(b'do-not-export')
        backup(self.home,target)
        with zipfile.ZipFile(target) as z:
            self.assertEqual(len(z.namelist()),6)
            self.assertFalse(any(b'do-not-export' in z.read(f) for f in z.namelist()))
        original.write_text('after',encoding='utf8')
        safety=restore(self.home,target)
        self.assertEqual(original.read_text('utf8'),'before')
        with zipfile.ZipFile(safety) as z:
            self.assertEqual(z.read('自定义词库.tsv'),b'after')

    def test_bad_archive_does_not_install(self):
        target=self.home/'bad.zip'
        for name in ('../test.txt','teaching.dpapi','lessons/'+'1'*20+'/turbo10.json'):
            with zipfile.ZipFile(target,'w') as z:
                z.writestr(META,FORMAT)
                z.writestr('自定义词库.tsv',b'new')
                z.writestr(name,b'bad')
            with self.assertRaises(ValueError):
                restore(self.home,target)
            self.assertFalse((self.home/'自定义词库.tsv').exists())
            self.assertEqual(scan(self.home)[0][0]['count'],2)


@unittest.skipUnless(sys.platform=='win32','Windows desktop')
class Interface(Fixtures):
    def setUp(self):
        super().setUp()
        try:
            from Hasu import QApplication
        except ImportError as exc:
            self.skipTest(str(exc))
        self.app=QApplication.instance() or QApplication([])
        self.enterContext(patch('workspace35.HOME',self.home))
        self.enterContext(patch('teaching_settings.settings_path',return_value=self.home/'fake.dpapi'))

    def wait_for(self,condition):
        for _ in range(300):
            self.app.processEvents()
            if condition():
                return
            time.sleep(.02)
        self.fail('course did not become ready')

    def launch(self):
        from Hasu import Window, Qt
        from PySide6.QtCore import QCoreApplication, QEvent
        from shiboken6 import isValid
        w=Window()
        w.db_path=self.home/'收藏.sqlite3'
        w.setAttribute(Qt.WA_DontShowOnScreen)
        w.show()
        def release_window():
            # close() hides a Qt window. Dispose of this test's widget tree on the
            # GUI thread before another test creates players and text editors.
            if isValid(w) and w.close() and isValid(w):
                w.deleteLater()
                QCoreApplication.sendPostedEvents(w, QEvent.DeferredDelete)
        self.addCleanup(release_window)
        w.audio.setMuted(True)
        self.app.processEvents()
        return w

    def test_restore_position_caption_notes_and_cards(self):
        w=self.launch()
        w.shelf.continue_top()
        self.wait_for(lambda:w.player.duration()>0)
        self.assertEqual(w.edit.text(),'こんにちは！')
        w.lines.setCurrentRow(1)
        w.seek(5100)
        w.speed.setCurrentText('0.8×')
        w.learned.click()
        w.ocrline.setText('吃过饭了。')
        w.ocrline.textEdited.emit(w.ocrline.text())
        with patch('Hasu.teach',return_value='模拟讲解'):
            w.manual()
            self.wait_for(lambda:not w.tasks.unfinished_tasks)
            w.tick()
        self.assertEqual(w.notes.toPlainText(),'模拟讲解')
        w.blind.setChecked(True)
        self.assertTrue(w.zh_caption.isHidden() and w.jp_caption.isHidden() and w.side.isHidden())
        w.blind.setChecked(False)
        self.assertTrue(w.bookmark())
        self.assertEqual(w.zh_caption.text(),'吃过饭了。')
        w.close()
        w=self.launch()
        w.shelf.continue_top()
        self.wait_for(lambda:w.player.position()>4500)
        self.assertEqual((w.lines.currentRow(),w.speed.currentText()),(1,'0.8×'))
        self.assertEqual(w.notes.toPlainText(),'模拟讲解')
        self.assertEqual(w.ocrline.text(),'吃过饭了。')
        self.assertTrue(w.learned.isChecked())
        w.edit.setText('変えた。')
        w.correct()
        self.assertFalse(w.notes.toPlainText())
        w.edit.setText('ご飯を食べた。')
        w.correct()
        self.assertEqual(w.notes.toPlainText(),'模拟讲解')
        w.release_media()
        backup(self.home,self.home/'test.zip')
        restore(self.home,self.home/'test.zip')
        with w.connect_cards() as db:
            self.assertEqual(db.execute('SELECT note FROM cards').fetchone()[0],'模拟讲解')
        db.close()

    def test_failed_restore_keeps_cue_draft_and_position(self):
        from unittest.mock import patch
        from PySide6.QtWidgets import QMessageBox,QProgressDialog
        w=self.launch()
        w.shelf.continue_top()
        self.wait_for(lambda:w.player.duration()>0)
        w.seek(4800)
        self.wait_for(lambda:w.lines.currentRow()==1)
        w.edit.setText('未保存の文')
        w.context_dialog.set_question('未发送的追问')
        w.checkpoint()
        w.release_media()
        self.assertEqual(w.lines.currentRow(),1)
        self.assertTrue(w.follow.isChecked())
        w.progress=QProgressDialog(w)
        w.archiving=True
        with patch.object(QMessageBox,'warning'):
            w.archive_done(True,None,'模拟恢复失败')
        self.wait_for(lambda:w.player.position()==4800)
        self.assertEqual(w.lines.currentRow(),1)
        self.assertEqual(w.edit.text(),'未保存の文')
        self.assertEqual(w.context_dialog.question.toPlainText(),'未发送的追问')
        self.assertFalse(w.player.isPlaying())

    def test_library_import_bar(self):
        from PySide6.QtTest import QTest
        from PySide6.QtCore import Qt
        w=self.launch()
        self.assertEqual(w.current_page(),'home')
        w.import_now()
        self.assertTrue(w.sourcebar.isVisible() and w.shelf.isAncestorOf(w.start))
        w.source.setText('https://example.org/test.mp4')
        with patch.object(w,'choose_download') as download:
            QTest.keyClick(w.source,Qt.Key_Return)
            download.assert_called_once()
        w.shelf.continue_top()
        self.wait_for(lambda:w.player.duration()>0)
        self.assertFalse(w.sourcebar.isVisible())
        w.focus_mode.setChecked(True)
        w.focus_mode.setChecked(False)
        self.assertFalse(w.sourcebar.isVisible())
        w.busy(True)
        self.assertTrue(w.end.isVisible())
        w.end.click()
        self.assertTrue(w.stop.is_set())
        w.busy(False)
        self.assertFalse(w.end.isVisible())
        w.import_now()
        self.assertTrue(w.sourcebar.isVisible() and w.login_btn.isVisible())
        self.assertEqual(w.current_page(),'library')

    def test_space_in_review(self):
        from PySide6.QtTest import QTest
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QPushButton
        w=self.launch()
        w.shelf.continue_top()
        self.wait_for(lambda:w.player.duration()>0)
        w.lines.setCurrentRow(1)
        w.card_source=str(self.folder/'audio.wav')
        self.assertTrue(w.bookmark())
        db=w.connect_cards()
        self.addCleanup(db.close)
        w.switch('review')
        view=w.collection
        self.assertIs(w.pages.currentWidget(),view)
        view.choose_mode(2)
        view.sound.setMuted(True)
        buttons={b.text():b for b in view.findChildren(QPushButton)}
        for name in ('回看原片','听存档'):
            button=buttons[name]
            button.setFocus()
            QTest.mouseClick(button,Qt.LeftButton)
            offset=3780 if name=='回看原片' else 0
            self.wait_for(lambda:view.player.isPlaying() and view.player.position()>offset+220)
            QTest.keyClick(button,Qt.Key_Space)
            self.assertFalse(view.player.isPlaying())
            paused=view.player.position()
            self.assertGreater(paused,offset)
            grade=view.grades[2][0]
            grade.setFocus()
            QTest.keyClick(grade,Qt.Key_Space)
            self.wait_for(lambda:view.player.isPlaying() and view.player.position()>paused)
            self.assertEqual(db.execute('SELECT days FROM cards').fetchone()[0],0)
            self.assertFalse(w.player.isPlaying())
            if offset:
                view.check_end(view.end)
                self.assertFalse(view.player.isPlaying())
                QTest.keyClick(grade,Qt.Key_Space)
                self.wait_for(view.player.isPlaying)
                self.assertEqual(view.end,8200)
        view.search.setFocus()
        QTest.keyClick(view.search,Qt.Key_Space)
        self.assertEqual(view.search.text(),' ')
        self.assertEqual(len(view.ids),1)


    def test_query_form_and_play(self):
        w=self.launch()
        w.switch('search')
        w.shelf.text.setText('食べる')
        w.shelf.search()
        self.wait_for(lambda:w.shelf.result_set)
        w.shelf.play_match()
        self.wait_for(lambda:w.player.isPlaying())
        self.assertEqual(w.lines.currentRow(),1)
        self.assertGreater(w.player.position(),3000)

    def test_auto_reuses_cache(self):
        w=self.launch()
        write(self.folder/'notebook35.json',{'4|ご飯を食べた。':{'notes':{'ご飯を食べた。':'旧讲解'}}})
        with patch('Hasu.teach',return_value='测试') as mock:
            w.auto.blockSignals(True)
            w.auto.setChecked(True)
            w.auto.blockSignals(False)
            w.load(self.folder/'audio.wav',read(self.folder/'turbo10.json',[]),'测试')
            self.wait_for(lambda:not w.tasks.unfinished_tasks)
            w.tick()
        self.assertEqual(mock.call_count,1)
        self.assertEqual(w.rows[1][2],'旧讲解')
