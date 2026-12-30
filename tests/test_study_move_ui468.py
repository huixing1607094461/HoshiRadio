"""Exercise the storage page with synthetic folders and a fake restart handoff."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import test_library as library
import test_profiles365 as profiles
from storage_paths import bind_study_root


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class MoveUI(unittest.TestCase):
    launch = profiles.Handoff.launch
    wait_for = library.Interface.wait_for
    follow_switch = profiles.Handoff.follow_switch
    enter = profiles.Handoff.enter

    def setUp(self):
        from Hasu import QApplication
        self.app = QApplication.instance() or QApplication([])
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.program = root / '安装目录'
        self.program.mkdir()
        self.home = bind_study_root(self.program, root / '原目录')
        self.dest = root / '学习 & 练习'
        self.dest.mkdir()
        for name in ('workspace35.HOME', 'Hasu.HOME', 'recording.HOME'):
            self.enterContext(patch(name, self.program))
        self.enterContext(patch('teaching_settings.settings_path', return_value=root / 'fake.dpapi'))
        self.enterContext(patch('bili_session.data_root', return_value=root / 'browser'))
        service = Mock(spec=profiles.AuthService, host=profiles.HOST)
        service.logout.return_value = None
        self.enterContext(patch.object(profiles.AuthService, 'load', return_value=service))
        self.w = self.launch()
        self.w.resize(1120, 670)
        self.w.nav['account'].click()
        self.page = self.w.account_page
        self.target = self.dest / ('HoshiRadio-学习资料-' + self.w.version_tag.text())
        self.pick = self.enterContext(patch('storage_ui462.QFileDialog.getExistingDirectory',
                                            return_value=str(self.dest)))
        self.request = self.enterContext(patch('study_move468.request_move', autospec=True))

    def open_panel(self):
        self.page.storage_btn.click()
        self.panel = self.page.storage_panel
        self.wait_for(self.w.backup_schedule._idle)
        return self.panel

    def choose(self, *, accept=True, before=None):
        from PySide6.QtCore import Qt, QTimer
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QMessageBox
        result = []

        def respond():
            dialog = self.panel.confirm
            try:
                self.assertIsInstance(dialog, QMessageBox)
                self.assertIs(dialog.defaultButton(), dialog.button(QMessageBox.Cancel))
                self.assertEqual(dialog.button(QMessageBox.Ok).text(), '迁移并清理旧副本')
                self.assertEqual(dialog.textFormat(), Qt.PlainText)
                result.append(dialog.text() + dialog.informativeText())
                if before:
                    before()
                if accept:
                    dialog.button(QMessageBox.Ok).click()
                else:
                    QTest.keyClick(dialog, Qt.Key_Return)
            except Exception as error:
                result.append(error)
                if dialog:
                    dialog.reject()

        timer = QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(respond)
        timer.start(20)
        self.panel.move_btn.click()
        timer.stop()
        self.assertTrue(result, self.panel.move_status.text())
        if isinstance(result[-1], Exception):
            raise result[-1]
        self.assertIsNone(self.panel.confirm)
        return result[0]

    def test_tab_order_and_both_cancel_paths_leave_disk_untouched(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        p = self.open_panel()
        self.page.storage_btn.setFocus()
        for button in (p.refresh_btn, p.move_btn):
            QTest.keyClick(self.w.focusWidget(), Qt.Key_Tab)
            self.assertIs(self.w.focusWidget(), button)
        self.assertEqual(self.page.overview.horizontalScrollBar().maximum(), 0)
        self.assertIn('自动删除已核对的旧副本', p.move_status.text())
        self.assertEqual(p.move_status.text(), p.move_btn.accessibleDescription())
        self.pick.return_value = ''
        p.move_btn.click()
        self.assertIsNone(p.confirm)
        self.pick.return_value = str(self.dest)
        message = self.choose(accept=False)
        for text in (str(self.home), str(self.target), '访客', '所有账号', '占用', '重新打开', '登录凭据',
                     '迁移成功后', '自动删除本次已核对的旧副本', '释放原盘空间', '不经过回收站',
                     '无法核对的文件会保留', '外部原片', '所有备份'):
            self.assertIn(text, message)
        self.request.assert_not_called()
        self.assertEqual(list(self.dest.iterdir()), [])

    def test_account_sees_whole_library_and_confirms_unused_suffix(self):
        self.enter(profiles.session())
        self.open_panel()
        self.target.mkdir()
        self.target.with_name(self.target.name + '-2').write_text('占用', encoding='utf8')
        expected = self.target.with_name(self.target.name + '-3')
        self.request.side_effect = lambda host, path: self.assertTrue(host.backup_schedule._idle())
        text = self.choose()
        self.assertIn(str(expected), text)
        self.assertIn(str(self.home), text)
        self.assertNotIn(str(self.w.study_home), text)
        self.request.assert_called_once_with(self.w, expected)
        self.assertFalse(expected.exists())

    def test_busy_invalid_choice_or_new_conflict_do_not_request_a_move(self):
        p = self.open_panel()
        with patch.object(self.w, 'processing', True):
            p.move_btn.click()
        self.pick.assert_not_called()
        self.assertIn('等待', p.move_status.text())
        for parent in (self.home, self.program):
            self.pick.return_value = str(parent)
            p.move_btn.click()
            self.assertIn('之外', p.move_status.text())
        self.pick.return_value = str(self.dest)
        self.choose(before=self.target.mkdir)
        self.request.assert_not_called()
        self.assertIn('占用', p.move_status.text())

    def test_request_error_can_retry_and_stale_dialog_cannot_authorize(self):
        p = self.open_panel()
        self.request.side_effect = [RuntimeError('请先暂停播放。'), ValueError('请检查学习库。'),
                                    OSError(str(self.dest)), None]
        for issue in ('暂停播放', '学习库', '写入权限'):
            self.choose()
            self.assertIn(issue, p.move_status.text())
            self.assertNotIn(str(self.dest), p.move_status.text())
        self.choose()
        self.assertEqual(self.request.call_count, 4)
        self.choose(before=lambda: self.w.switch('home'))
        self.assertEqual(self.request.call_count, 4)
