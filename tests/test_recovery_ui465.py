"""Exercise the confirmation window without contacting a provider or starting any job."""
import shutil
import sys
import unittest
from unittest.mock import patch

import test_library as library
import taskstore465 as store


AI = 'ai-' + 'a' * 64
VIDEO = 'download-' + '1' * 24
AUDIO = 'analysis-' + 'b' * 40


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class RecoveryWindow(library.Fixtures):
    launch = library.Interface.launch
    wait_for = library.Interface.wait_for

    def setUp(self):
        super().setUp()
        from Hasu import QApplication, QMessageBox
        self.app = QApplication.instance() or QApplication([])
        self.enterContext(patch('workspace35.HOME', self.home))
        self.enterContext(patch('Hasu.HOME', self.home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.home/'test.dpapi'))
        self.w = self.launch()
        self.descriptions = {
            AI: ('<b>模拟讲解</b>', '仅剩第 2 句未保存。', True, True),
            VIDEO: ('视频下载', '请重新粘贴原直链。', False, False),
            AUDIO: ('节目分析 · 音频', '原片已变化，不能续用旧断点。', False, True),
        }
        self.confirm = self.enterContext(patch.object(QMessageBox, 'question', return_value=QMessageBox.No))
        self.yes = QMessageBox.Yes

    def show_tasks(self, *keys):
        from recovery_ui465 import RecoveryDialog
        self.enterContext(patch('taskstore465.describe', side_effect=lambda w,k,d:self.descriptions[k]))
        self.resume = self.enterContext(patch('taskstore465.resume', return_value=True))
        for key in keys:
            self.assertTrue(store.put(self.home, key, {'index': 1}))
        d = RecoveryDialog(self.w)
        self.addCleanup(d.reject)
        d.open()
        self.app.processEvents()
        return d

    def test_task_entry_cancel_then_restart_local_analysis_and_close(self):
        import analysis465
        from PySide6.QtCore import Qt
        source = self.home / '下载视频' / '模拟音轨.wav'
        source.parent.mkdir(exist_ok=True)
        shutil.copyfile(self.folder / 'audio.wav', source)
        options = ('cpu', False, False, None)
        key, data = analysis465.register(self.home, str(source), options, True, False, 0)
        w = self.w

        def open_review():
            w.task_button.click()
            self.assertTrue(w.task_dialog.testAttribute(Qt.WA_DontShowOnScreen))
            self.assertTrue(w.task_dialog.isVisible())
            w.task_dialog.recovery_btn.click()
            self.assertFalse(w.task_dialog.isVisible())
            d = w.recovery_dialog
            self.assertTrue(d.isVisible() and d.redo_btn.isEnabled())
            self.assertEqual(d.current(), key)
            self.assertIn(source.name, d.items.item(0).text())
            return d

        with patch.object(w, 'launch_analysis', return_value=True) as launch:
            d = open_review()
            d.cancel_btn.click()
            self.assertIsNone(w.recovery_dialog)
            launch.assert_not_called()
            self.assertEqual(store.records(self.home)[key], data)
            self.confirm.return_value = self.yes
            d = open_review()
            d.redo_btn.click()
            launch.assert_called_once_with(str(source), 1, options, recovery=('redo', data))
            self.assertIsNone(w.recovery_dialog)
        self.assertTrue(w.close())

    def test_no_automatic_resume_and_enter_cancels(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        d = self.show_tasks(AI, VIDEO, AUDIO)
        self.wait_for(lambda:not d.timer.isActive())
        self.assertEqual(d.items.count(), 3)
        self.assertEqual(d.items.item(0).data(Qt.UserRole), AI)
        self.assertIn('&lt;b&gt;', d.items.item(0).toolTip())
        self.assertTrue(d.cancel_btn.isDefault())
        QTest.keyClick(d, Qt.Key_Return)
        self.assertFalse(d.isVisible())
        self.confirm.assert_not_called()
        self.resume.assert_not_called()
        self.assertEqual(set(store.records(self.home)), {AI, VIDEO, AUDIO})

    def test_confirm_both_ai_actions_and_release_modality_before_resume(self):
        from PySide6.QtWidgets import QMessageBox
        d = self.show_tasks(AI)
        self.assertIn('重复计费', d.hint.text())
        for action in (d.resume_btn,d.redo_btn):
            action.click()
            self.assertIn('重复计费', self.confirm.call_args.args[2])
            self.assertEqual(self.confirm.call_args.args[-1], QMessageBox.No)
            self.resume.assert_not_called()
        self.confirm.return_value = self.yes
        visible = []
        def start(w, key, data, redo):
            visible.append(d.isVisible())
            return redo
        self.resume.side_effect = start
        d.resume_btn.click()
        self.assertTrue(d.isVisible())
        self.assertIn('未能启动', d.message.text())
        d.redo_btn.click()
        self.assertEqual(visible, [False,False])
        self.assertFalse(d.isVisible())
        self.assertIn(AI, store.records(self.home))

    def test_unavailable_sources_allow_only_verified_choices_and_refresh(self):
        d = self.show_tasks(VIDEO, AUDIO)
        self.assertIn('直链', d.hint.text())
        self.assertFalse(d.resume_btn.isEnabled() or d.redo_btn.isEnabled())
        d.items.setCurrentRow(1)
        self.assertIn('原片', d.detail.text())
        self.assertFalse(d.resume_btn.isEnabled())
        self.assertTrue(d.redo_btn.isEnabled())
        self.descriptions[AUDIO] = ('节目分析', '原片缺失', False, False)
        d.redo_btn.click()
        self.confirm.assert_not_called()
        self.assertIn('变化', d.message.text())
        self.assertFalse(d.redo_btn.isEnabled())
        d.refresh_btn.click()
        self.assertEqual(d.current(), AUDIO)
        self.resume.assert_not_called()

    def test_remove_only_one_record_preserves_checkpoint_and_others(self):
        path = self.folder/'asr353.json'
        path.write_bytes(b'synthetic')
        d = self.show_tasks(AUDIO, AI)
        d.drop_btn.click()
        self.assertIn(AUDIO, store.records(self.home))
        self.confirm.return_value = self.yes
        with patch('taskstore465.drop', wraps=store.drop) as remove:
            d.drop_btn.click()
            remove.assert_called_once_with(self.home, AUDIO, expected={'index':1})
        self.assertEqual(set(store.records(self.home)), {AI})
        self.assertEqual(path.read_bytes(), b'synthetic')
        self.assertIn('保留', d.message.text())
        self.resume.assert_not_called()

    def test_replaced_record_and_changed_cost_during_confirmation_require_new_review(self):
        d = self.show_tasks(AI)
        def change(*_):
            self.descriptions[AI] = ('模拟讲解','还需 3 次请求。',True,True)
            return self.yes
        self.confirm.side_effect = change
        d.resume_btn.click()
        self.assertIn('变化', d.message.text())
        self.assertIn('3 次', d.detail.text())
        self.resume.assert_not_called()
        def replace(*_):
            store.put(self.home, AI, {'index':2})
            return self.yes
        self.confirm.side_effect = replace
        d.drop_btn.click()
        self.assertEqual(store.records(self.home)[AI], {'index':2})
        self.assertIn('变化', d.message.text())

    def test_different_library_and_changed_credentials_cannot_authorize_a_retry(self):
        d = self.show_tasks(AI)
        def changed(*_):
            self.w.key.setText('synthetic-only')
            return self.yes
        self.confirm.side_effect = changed
        d.redo_btn.click()
        self.assertNotIn('synthetic-only', d.message.text())
        self.assertIn('变化', d.message.text())
        with patch.object(self.w, 'study_home', self.home/'another'):
            d.resume_btn.click()
            self.assertFalse(d.items.count() or d.drop_btn.isEnabled())
        self.resume.assert_not_called()
        self.assertIn(AI, store.records(self.home))
