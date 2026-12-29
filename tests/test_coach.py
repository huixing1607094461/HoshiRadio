"""Offline coverage for explanation history and explicit batch requests."""
import io
import json
import sys
import unittest
from unittest.mock import patch

import test_library as library
from notes355 import plan, prompt_for, remember, token_count, usage_label, valid_record, versions


class History(unittest.TestCase):
    def test_usage(self):
        self.assertEqual(token_count({'total_tokens':0}),0)
        for keys in [('prompt_tokens','completion_tokens'),('input_tokens','output_tokens')]:
            self.assertEqual(token_count(dict(zip(keys,[22,35]))),57)
        for bad in [None,'invalid',{'total_tokens':-1},{'total_tokens':True},{'input_tokens':12}]:
            self.assertIsNone(token_count(bad))
        self.assertIn('未返回',usage_label([None]))
        self.assertIn('1,201 tokens',usage_label([1200,1,None]))

    def test_old_book(self):
        record = {'notes':{'日':'太阳'},'zh':'一天'}
        self.assertEqual(versions(record)[0]['depth'],'旧版')
        self.assertNotIn('versions355',record)
        remember(record,'日','日子','简洁',32)
        self.assertEqual([v['text'] for v in versions(record)],['太阳','日子'])
        self.assertEqual(record['zh'],'一天')
        self.assertTrue(valid_record(record))
        record['versions355'][1]['tokens'] = -5
        self.assertFalse(valid_record(record))
        self.assertFalse(valid_record({'versions355':[{}]}))

    def test_modes(self):
        self.assertEqual(prompt_for('初学者','原始提示'),'原始提示')
        self.assertIn('重点词',prompt_for('简洁',''))
        self.assertIn('近义辨析',prompt_for('深度',''))


@unittest.skipUnless(sys.platform=='win32','Windows desktop')
class Desk(library.Fixtures):
    launch = library.Interface.launch
    wait_for = library.Interface.wait_for

    def setUp(self):
        super().setUp()
        from Hasu import QApplication
        self.app = QApplication.instance() or QApplication([])
        self.enterContext(patch('workspace35.HOME',self.home))
        self.enterContext(patch('teaching_settings.settings_path',return_value=self.home/'fake.dpapi'))
        from Hasu import QMessageBox, completion
        self.question = self.enterContext(patch('Hasu.QMessageBox.question',return_value=QMessageBox.Yes))
        self.original = completion
        self.api = self.enterContext(patch('Hasu.completion',return_value='模拟讲解'))
        self.w = w = self.launch()
        w.shelf.continue_top()
        self.wait_for(lambda:w.player.duration()>0)
        w.url.setText('http://localhost/v1')
        w.model.setText('test')
        self.d = d = w.desk
        with patch.object(d,'exec',return_value=0):
            w.manage_notes.click()
        self.assertEqual((d.first.value(),d.last.value()),(1,2))

    def finish(self):
        self.wait_for(lambda:self.d.ticket is None and not self.w.tasks.unfinished_tasks)
        self.w.tick()

    def test_confirm_and_retry(self):
        from Hasu import QMessageBox
        w,d = self.w,self.d
        d.depth.setCurrentText('深度')
        self.assertEqual(w.depth.currentText(),'深度')
        self.question.return_value = QMessageBox.No
        d.run.click()
        self.api.assert_not_called()
        self.assertIn('2 次请求',self.question.call_args.args[2])
        self.question.return_value = QMessageBox.Yes
        calls = []
        def answer(cfg,prompt,material,usage):
            calls.append(material['目标句'])
            if len(calls)==1:
                raise ValueError()
            usage.append(27)
            return '模拟讲解'
        self.api.side_effect = answer
        d.run.click()
        self.finish()
        self.assertEqual((len(d.failed),d.counts),(1,[27]))
        self.assertIn('近义辨析',self.api.call_args.args[1])
        self.assertEqual(w.note_for(0),'')
        self.assertEqual(w.note_for(1),'模拟讲解')
        from PySide6.QtCore import Qt
        self.assertFalse(d.retry.isEnabled())
        d.jobs.item(0).setCheckState(Qt.Checked)
        d.retry.click()
        self.finish()
        self.assertEqual(calls,['こんにちは！','ご飯を食べた。','こんにちは！'])
        self.assertFalse(d.failed)
        self.assertFalse(d.run.isEnabled())
        self.assertIn('54 tokens',d.usage.text())
        self.assertIn('跳过已讲解 2',d.preview_text.text())
        self.assertEqual(set(d.history[0]),{'at','text','line','depth','tokens'})

    def test_stop(self):
        w,d = self.w,self.d
        d.run.click()
        d.cancel()
        self.finish()
        self.assertEqual(self.api.call_count,1)
        self.assertEqual(w.note_for(0),'模拟讲解')
        self.assertFalse(w.note_for(1))
        self.assertIn('已停止',d.result.text())

    def test_edit_cancels(self):
        w,d = self.w,self.d
        w.edit.setText('日本語')
        d.begin()
        self.api.assert_not_called()
        w.edit.setText(w.rows[0][1])
        d.begin()
        w.edit.setText('日本語')
        w.correct()
        self.finish()
        self.assertFalse(w.book)
        self.assertEqual(self.api.call_count,1)
        self.assertIn('原文已修改',d.detail.text())

    def test_config_change_stops(self):
        w,d = self.w,self.d
        d.begin()
        w.model.setText('another')
        self.finish()
        self.assertEqual(self.api.call_count,1)
        self.assertIn('已停止',d.result.text())

    def test_reopen_range(self):
        w,d = self.w,self.d
        d.last.setMaximum(100)
        d.last.setValue(100)
        d.first.setMaximum(100)
        d.first.setValue(90)
        d.reset()
        with patch.object(d,'exec',return_value=0):
            w.manage_notes.click()
        self.assertEqual((d.first.value(),d.last.value()),(1,2))
        self.api.assert_not_called()

    def test_range_and_flags(self):
        w,d = self.w,self.d
        w.cues[0] = (*w.cues[0][:3],True)
        self.assertEqual(plan(w,range(2))[1:],(0,1))
        d.last.setValue(1)
        self.assertFalse(d.run.isEnabled())
        d.first.setValue(2)
        self.assertFalse(d.run.isEnabled())
        d.last.setValue(2)
        d.begin()
        self.finish()
        self.assertEqual(self.api.call_count,1)
        self.assertEqual(self.api.call_args.args[2]['目标句'],w.rows[1][1])
        self.assertIn('用量未返回',d.detail.text())

    def test_restore_and_edit(self):
        w,d = self.w,self.d
        key = w.key_at(0)
        w.book[key] = {'notes':{w.rows[0][1]:'旧讲解'}}
        w.manual()
        self.wait_for(lambda:w.note_for(0)=='模拟讲解')
        d.refresh()
        self.assertTrue(d.restore.isEnabled())
        d.restore.click()
        self.assertEqual(w.notes.toPlainText(),'旧讲解')
        self.assertEqual(self.api.call_count,1)
        w.edit.setText('おはよう。')
        w.correct()
        d.refresh()
        self.assertFalse(w.note_for(0))
        self.assertFalse(d.restore.isEnabled())
        self.assertIn('原文已修改',w.raw.text())
        self.assertIn('こんにちは。',w.raw.text())
        w.manual()
        self.wait_for(lambda:w.note_for(0)=='模拟讲解')
        self.assertNotIn('原文已修改',w.raw.text())
        target = self.home/'backup.zip'
        w.release_media()
        library.backup(self.home,target)
        library.restore(self.home,target)
        book = library.read(self.folder/'notebook35.json',{})
        self.assertEqual(len(versions(book[key])),3)
        self.assertEqual(book[key]['notes']['こんにちは！'],'旧讲解')

    def test_missing_usage_field(self):
        w,d = self.w,self.d
        w.keep_note(0,'历史讲解')
        del w.book[w.key_at(0)]['versions355'][0]['tokens']
        d.refresh()
        self.assertIn('未返回',d.usage.text())
        self.assertIn('未返回',d.tip.text())

    def test_save_error_stops(self):
        w,d = self.w,self.d
        with patch('workspace35.write',side_effect=OSError):
            d.begin()
            self.finish()
            self.assertTrue(w.book_dirty)
            self.assertIn('保存失败',d.detail.text())
        w.save_book()
        self.assertFalse(w.book_dirty)
        self.assertEqual(self.api.call_count,1)

    def test_usage_in_response(self):
        completion = self.original
        response = dict(choices=[dict(message=dict(content='讲解'))],usage=dict(total_tokens=53))
        usage = []
        with patch('urllib.request.build_opener') as opener:
            opener.return_value.open.return_value = io.BytesIO(json.dumps(response).encode())
            value = completion(('http://localhost/v1','demo',''),'提示',{},usage)
        self.assertEqual((value,usage),('讲解',[53]))
