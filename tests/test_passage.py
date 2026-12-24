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

    def test_lesson_in_one_request(self):
        w,d = self.w,self.d
        w.keep_note(1,'原单句讲解')
        w.reader.data = {'overview':'答谢观众','parts':[]}
        self.drag(3,1)
        self.assertEqual(d.explain.text(),'翻译并讲解')
        self.api.return_value = '**【整段译文】**\n多亏了大家。\n**【整段讲解】**\n「のは」引出原因。'
        d.explain.click()
        d.action.click()
        self.finish()
        self.api.assert_called_once()
        _,prompt,data = self.api.call_args.args
        self.assertIn('跨行',prompt)
        self.assertIn('【试说】',prompt)
        self.assertEqual(data['选中台词'],self.lines[1:4])
        self.assertEqual(data['全篇语境'],'答谢观众')
        self.assertEqual(d.output.toPlainText(),'多亏了大家。')
        self.assertEqual(d.notes.toPlainText(),'「のは」引出原因。')
        self.assertEqual(w.note_for(1),'原单句讲解')
        w.close()
        target = self.home/'lesson.zip'
        library.backup(self.home,target)
        library.restore(self.home,target)
        self.open_course()
        self.drag(1,3)
        self.assertEqual(self.d.output.toPlainText(),'多亏了大家。')
        self.assertEqual(self.d.notes.toPlainText(),'「のは」引出原因。')
        self.api.assert_called_once()

    def test_existing_translation_and_depths(self):
        w,d = self.w,self.d
        self.drag(1,3)
        d.action.click()
        self.finish()
        original = d.output.toPlainText()
        self.assertEqual(d.explain.text(),'讲解选段')
        for depth,expected in [('简洁','核心句型'),('初学者','【连起来读】'),('深度','近义辨析')]:
            d.depth.setCurrentText(depth)
            self.assertFalse(d.notes.toPlainText())
            self.api.return_value = depth+'讲解'
            d.explain.click()
            self.finish()
            self.assertIn(expected,self.api.call_args.args[1])
            self.assertIn('不重复翻译',self.api.call_args.args[1])
            self.assertEqual(d.notes.toPlainText(),depth+'讲解')
            self.assertEqual(d.output.toPlainText(),original)
        d.depth.setCurrentText('简洁')
        self.assertEqual(d.notes.toPlainText(),'简洁讲解')
        self.assertEqual(self.api.call_count,4)
        self.assertFalse(valid_record({'passage_notes':{'key':{'简洁':42}}}))
        self.assertFalse(valid_record({'passage_notes':{'key':[]}}))

    def test_lesson_failure_keeps_both(self):
        from PySide6.QtWidgets import QMessageBox
        d = self.d
        self.drag(1,3)
        self.api.return_value = '整段译文：多亏了大家。\n整段讲解：重点是「おかげ」。'
        d.explain.click()
        self.finish()
        self.api.side_effect = OSError()
        with patch('passage.QMessageBox.question',return_value=QMessageBox.No):
            d.explain.click()
            self.api.assert_called_once()
        with patch('passage.QMessageBox.question',return_value=QMessageBox.Yes):
            d.explain.click()
            self.finish()
        self.assertIn('讲解失败',d.info.text())
        self.assertEqual(d.output.toPlainText(),'多亏了大家。')
        self.assertEqual(d.notes.toPlainText(),'重点是「おかげ」。')

    def test_unexpected_response(self):
        self.drag(1,3)
        self.api.return_value = '没有分段的回复'
        self.d.explain.click()
        self.finish()
        self.assertIn('未保存',self.d.info.text())
        self.assertFalse(self.w.book)
        self.assertEqual(self.d.notes.toPlainText(),self.api.return_value)
        self.assertTrue(self.d.copy_note.isEnabled())

    def test_stale_lesson(self):
        w,d = self.w,self.d
        self.api.return_value = '【整段译文】译文【整段讲解】讲解'
        self.drag(1,3)
        d.explain.click()
        d.leave()
        w.lines.setCurrentRow(2)
        w.edit.setText('来たのは')
        w.correct()
        self.finish()
        self.assertFalse(w.book)
        self.drag(1,3)
        self.assertFalse(d.notes.toPlainText())
        self.assertFalse(d.output.toPlainText())

    def test_lesson_dictionary(self):
        from PySide6.QtTest import QTest
        from PySide6.QtCore import Qt
        w,d = self.w,self.d
        self.api.return_value = '【整段译文】多亏了大家。【整段讲解】今日（きょう）今天。'
        self.drag(1,3)
        d.explain.click()
        self.finish()
        notes = d.notes
        def point(index):
            cursor = notes.textCursor()
            cursor.setPosition(index)
            return notes.cursorRect(cursor).center()
        area = notes.viewport()
        QTest.mousePress(area,Qt.LeftButton,pos=point(0))
        QTest.mouseMove(area,point(2))
        QTest.mouseRelease(area,Qt.LeftButton,pos=point(2))
        self.assertIsNotNone(notes.popup)
        self.assertTrue(notes.popup.meaning)
        notes.popup.add.click()
        db = w.connect_cards()
        self.addCleanup(db.close)
        card = db.execute('SELECT * FROM cards').fetchone()
        self.assertEqual((card['line'],card['zh']),(self.lines[1],'今天'))
        self.assertEqual(card['a'],2)
        self.assertGreater(len(card['sound']),44)
        self.api.assert_called_once()
