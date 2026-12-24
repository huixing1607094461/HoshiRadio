"""Drag real Qt list items, using an isolated course and a simulated translator."""
import sys
import unittest
from unittest.mock import patch

import test_library as library
from notes355 import valid_record


@unittest.skipUnless(sys.platform=='win32','Windows desktop')
class PassageTests(library.Fixtures):
    launch = library.Interface.launch
    wait_for = library.Interface.wait_for

    def setUp(self):
        super().setUp()
        from Hasu import QApplication
        self.app = QApplication.instance() or QApplication([])
        self.enterContext(patch('workspace35.HOME',self.home))
        self.enterContext(patch('teaching_settings.settings_path',return_value=self.home/'fake.dpapi'))
        self.api = self.enterContext(patch('Hasu.completion',return_value='多亏了大家，我今天才能来到这里。'))
        self.lines = ['お待たせしました。','今日ここに','来られたのは','皆さんのおかげです。','ありがとう。']
        library.write(self.folder/'turbo10.json',[[2*i,2*i+1,s,i in (1,3)] for i,s in enumerate(self.lines)])
        library.write(self.folder/'ocr-0.7.json',['久等了。','今天','','多亏了大家。','谢谢。'])
        self.open_course()

    def open_course(self):
        self.w = w = self.launch()
        w.resize(1180,840)
        w.base_split.widget(0).setSizes([400,330])
        w.shelf.continue_top()
        self.wait_for(lambda:w.player.duration()>0)
        w.lines.scrollToTop()
        self.app.processEvents()
        self.d = w.passage

    def drag(self,a,b):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        lines = self.w.lines
        view = lines.viewport()
        start,end = [lines.visualItemRect(lines.item(i)).center() for i in (a,b)]
        self.assertTrue(view.rect().contains(start) and view.rect().contains(end))
        QTest.mousePress(view,Qt.LeftButton,Qt.NoModifier,start)
        for i in range(1,5):
            QTest.mouseMove(view,start+(end-start)*i/4,5)
        QTest.mouseRelease(view,Qt.LeftButton,Qt.NoModifier,end)
        self.app.processEvents()

    def finish(self):
        self.wait_for(lambda:self.d.job is None and not self.w.tasks.unfinished_tasks)

    def test_merge_and_reload(self):
        w,d = self.w,self.d
        w.keep_note(1,'单句讲解')
        w.reader.data = {'overview':'演出致谢','parts':[]}
        before = list(w.zh)
        self.drag(1,3)
        self.assertEqual(d.rows,(1,2,3))
        self.assertTrue(d.action.isVisible())
        self.api.assert_not_called()
        d.action.click()
        d.action.click()
        self.finish()
        self.api.assert_called_once()
        cfg,prompt,material = self.api.call_args.args
        self.assertIn('整段',prompt)
        self.assertEqual(material['选中台词'],self.lines[1:4])
        self.assertEqual(material['前文'],self.lines[:1])
        self.assertEqual(material['后文'],self.lines[4:])
        self.assertEqual(material['全篇语境'],'演出致谢')
        self.assertEqual(d.output.toPlainText(),self.api.return_value)
        self.assertEqual(w.note_for(1),'单句讲解')
        self.assertEqual(w.zh,before)
        w.close()
        target = self.home/'backup.zip'
        library.backup(self.home,target)
        library.restore(self.home,target)
        self.open_course()
        self.drag(3,1)
        self.assertEqual(self.d.output.toPlainText(),self.api.return_value)
        self.assertEqual(self.w.notes.toPlainText(),'单句讲解')
        self.api.assert_called_once()

    def test_reverse_and_single(self):
        w,d = self.w,self.d
        self.drag(3,1)
        self.assertEqual(d.source.toPlainText().splitlines(),self.lines[1:4])
        w.play()
        self.assertEqual(w.segment[:2],(1780,7200))
        w.silence()
        self.drag(2,2)
        self.assertFalse(d.rows)
        self.assertEqual(w.edit.text(),self.lines[2])
        self.assertTrue(w.explain.isVisible())
        w.play()
        self.assertEqual(w.segment[:2],(3780,5200))
        self.api.assert_not_called()

    def test_late_reply(self):
        w,d = self.w,self.d
        self.drag(1,3)
        d.action.click()
        d.leave()
        w.lines.setCurrentRow(1)
        w.edit.setText('昨日ここに')
        w.correct()
        self.finish()
        self.assertFalse(w.book)
        self.assertIn('已修改',w.status.text())
        self.drag(1,3)
        self.assertFalse(d.output.toPlainText())
        self.assertIn('昨日',d.source.toPlainText())

    def test_navigation_and_redrag(self):
        w,d = self.w,self.d
        w.lines.setCurrentRow(3)
        self.assertEqual(d.selected(),(3,))
        self.drag(3,1)
        self.assertEqual(d.rows,(1,2,3))
        self.drag(2,3)
        self.assertEqual(d.rows,(2,3))
        w.step(-1)
        self.assertEqual(d.selected(),(2,))
        w.silence()
        w.advance(100)
        self.assertEqual(d.selected(),(0,))
        self.api.assert_not_called()

    def test_change_selection(self):
        w,d = self.w,self.d
        self.drag(1,3)
        d.action.click()
        d.leave()
        w.lines.setCurrentRow(0)
        self.finish()
        self.assertFalse(d.rows)
        self.assertEqual(w.edit.text(),self.lines[0])
        self.assertFalse(w.notes.toPlainText())
        self.drag(1,2)
        self.assertFalse(d.output.toPlainText())
        d.leave()
        self.drag(1,3)
        self.assertEqual(d.output.toPlainText(),self.api.return_value)

    def test_failed_retry(self):
        from PySide6.QtWidgets import QMessageBox
        w,d = self.w,self.d
        self.drag(1,3)
        d.action.click()
        self.finish()
        with patch('passage.QMessageBox.question',return_value=QMessageBox.No):
            d.action.click()
            self.api.assert_called_once()
        self.api.side_effect = OSError()
        with patch('passage.QMessageBox.question',return_value=QMessageBox.Yes):
            d.action.click()
            self.finish()
        self.assertIn('失败',d.info.text())
        self.assertEqual(d.output.toPlainText(),self.api.return_value)
        self.assertFalse(valid_record({'passages':{'a':2}}))

    def test_filtered_gap(self):
        w,d = self.w,self.d
        w.review.setChecked(True)
        self.app.processEvents()
        self.drag(1,3)
        self.assertFalse(d.action.isEnabled())
        self.assertIn('隐藏',d.info.text())
        self.api.assert_not_called()
        w.review.setChecked(False)
        self.assertFalse(d.rows)
