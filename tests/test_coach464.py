"""Explanation queue controls, simulated replies only."""
import sys
import threading
import unittest
from unittest.mock import patch

import test_library as library
from notes355 import versions


@unittest.skipUnless(sys.platform == 'win32','Windows desktop')
class Tasks(library.Fixtures):
    launch = library.Interface.launch
    wait_for = library.Interface.wait_for

    def setUp(self):
        super().setUp()
        from Hasu import QApplication, QMessageBox, Qt
        self.app = QApplication.instance() or QApplication([])
        self.enterContext(patch('workspace35.HOME', self.home))
        self.enterContext(patch('Hasu.HOME', self.home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.home/'test.dpapi'))
        self.question = self.enterContext(patch.object(QMessageBox, 'question', return_value=QMessageBox.Yes))
        self.api = self.enterContext(patch('Hasu.teach', return_value='模拟结果'))
        self.w = w = self.launch()
        w.shelf.continue_top()
        self.wait_for(lambda: w.player.duration() > 0 and w.resume_at is None)
        w.url.setText('http://localhost/v1')
        w.model.setText('test')
        self.d = d = w.desk
        d.setAttribute(Qt.WA_DontShowOnScreen)
        with patch.object(d, 'exec', side_effect=d.open):
            w.manage_notes.click()
        self.addCleanup(d.reject)

    def finish(self):
        self.wait_for(lambda: not self.w.tasks.unfinished_tasks and self.w.events.empty() and not self.d.ticket)

    def test_request_and_waiting_rows_are_canceled_without_sending_more(self):
        from PySide6.QtCore import Qt
        started, release = threading.Event(), threading.Event()

        def delayed(*args, **kwargs):
            started.set()
            release.wait(5)
            return '不会采用'

        self.api.side_effect = delayed
        d = self.d
        try:
            d.run.click()
            self.wait_for(lambda: started.is_set() and '请求中' in d.jobs.item(0).text())
            self.assertIn('等待中', d.jobs.item(1).text())
            self.assertTrue(d.cancel_all.isVisible() and d.stop.isVisible())
            d.cancel_all.click()
            self.assertFalse(d.queue)
            self.assertIn('已取消', d.result.text())
        finally:
            release.set()
            self.finish()
        for i in (0, 1):
            self.assertIn('已取消', d.jobs.item(i).text())
            self.assertFalse(d.jobs.item(i).flags() & Qt.ItemIsUserCheckable)
        self.assertIn('未发送', d.jobs.item(1).text())
        self.assertFalse(d.retry.isEnabled())
        self.assertEqual(self.api.call_count, 1)

    def test_failed_auto_line_requires_selection_and_cost_confirmation(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QMessageBox
        d,w = self.d,self.w
        self.api.side_effect = [TimeoutError(), '已完成', '重新讲解成功']
        w.ask(0, True)
        self.finish()
        self.assertIn('自动逐句', d.jobs.item(0).text())
        self.assertIn('失败 1 句', d.preview_text.text())
        d.run.click()
        self.finish()
        self.assertEqual([call.args[1] for call in self.api.call_args_list], [w.rows[0][1],w.rows[1][1]])
        self.assertFalse(d.run.isEnabled() or d.retry.isEnabled())
        d.jobs.setCurrentRow(0)
        QTest.keyClick(d.jobs, Qt.Key_Space)
        self.assertTrue(d.retry.isEnabled())
        d.depth.setCurrentText('深度')
        d.retry.click()
        self.finish()
        self.assertIn('重复计费', self.question.call_args.args[2])
        self.assertEqual(self.question.call_args.args[-1], QMessageBox.No)
        self.assertEqual(w.note_jobs[0].feature, '自动逐句')
        self.assertEqual(w.note_jobs[0].depth, '深度')
        self.assertTrue(w.note_jobs[0].retry)
        self.assertFalse(d.checked())

    def test_single_retry_of_unchanged_old_note_keeps_history(self):
        from PySide6.QtCore import Qt
        w,d = self.w,self.d
        w.keep_note(0,'旧讲解')
        self.api.side_effect = [TimeoutError(), '新讲解']
        w.manual()
        self.finish()
        self.assertEqual(w.note_for(0),'旧讲解')
        d.jobs.item(0).setCheckState(Qt.Checked)
        d.retry.click()
        self.finish()
        self.assertIn('旧讲解', self.question.call_args.args[2])
        self.assertEqual([x['text'] for x in versions(w.book[w.key_at(0)])], ['旧讲解','新讲解'])
        self.assertIn('旧讲解', d.past.toPlainText())
        self.assertTrue(d.restore.isEnabled())

    def test_config_or_note_changed_during_confirmation_aborts_before_resend(self):
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QMessageBox
        self.api.side_effect = TimeoutError()
        self.w.manual()
        self.finish()
        self.d.jobs.item(0).setCheckState(Qt.Checked)
        for change in (lambda: self.w.model.setText('new'), lambda: self.w.keep_note(0, '用户修改')):
            def confirm(*args):
                change()
                return QMessageBox.Yes
            self.question.side_effect = confirm
            self.d.retry.click()
            self.assertIn('重新核对', self.d.detail.text())
            self.assertEqual(self.api.call_count, 1)
            self.assertFalse(self.d.ticket)
        self.assertFalse(self.d.retry.isEnabled())
        self.assertEqual(self.w.note_for(0), '用户修改')
