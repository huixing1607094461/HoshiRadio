"""Desktop paths with a separate installation and synthetic study library."""
import shutil
import sys
import unittest
from unittest.mock import Mock, patch

import test_library as library
import test_profiles365 as profiles
from auth365 import AuthService
from storage_paths import StudyLocationError, bind_study_root


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class RuntimePaths(library.Fixtures):
    launch = profiles.Handoff.launch
    wait_for = profiles.Handoff.wait_for
    follow_switch = profiles.Handoff.follow_switch
    enter = profiles.Handoff.enter

    def setUp(self):
        super().setUp()
        from Hasu import QApplication
        self.app = QApplication.instance() or QApplication([])
        tmp = self.home
        self.program = tmp / '安装 目录'
        self.program.mkdir()
        self.home = bind_study_root(self.program, tmp / '日语 学习资料')
        self.folder = shutil.copytree(self.folder, self.home / 'lessons' / self.folder.name)
        for name in ('workspace35.HOME', 'Hasu.HOME', 'recording.HOME'):
            self.enterContext(patch(name, self.program))
        self.enterContext(patch('teaching_settings.settings_path', return_value=tmp / 'fake.dpapi'))
        self.enterContext(patch('bili_session.data_root', return_value=tmp / 'browser'))
        self.enterContext(patch('profiles365.protect', side_effect=profiles.fake_protect))
        self.service = Mock(spec=AuthService, host=profiles.HOST)
        self.service.logout.return_value = None
        self.auth = self.enterContext(patch.object(AuthService, 'load', return_value=self.service))

    def test_guest_restart_and_installation_settings(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QLineEdit
        from update_ui import load_settings
        w = self.launch()
        self.auth.assert_called_once_with(self.program)
        self.assertEqual(w.study_home, self.home)
        self.assertEqual(w.db_path.parent, self.home)
        self.assertEqual(w.shelf.search_index.home, self.home)
        self.assertEqual(w.preference_file.parent, self.home)
        self.assertEqual(w.location, self.home / '下载视频')
        self.assertEqual(w.appearance.home, self.home)
        self.assertEqual(w.today.entries[0]['folder'], self.folder)
        w.ai_usage.record('单句', '练习', 19)
        self.assertEqual(w.ai_usage.path.parent, self.home)
        w.resize(1120, 670)
        w.nav['account'].click()
        page = w.account_page
        page.storage_btn.click()
        panel = page.storage_panel
        self.wait_for(lambda: panel.job is None)
        self.assertEqual(panel.library, '访客库')
        fields = panel.findChildren(QLineEdit)
        self.assertEqual([f.text() for f in fields], [str(self.program), str(self.home)])
        self.assertTrue(all(f.isReadOnly() for f in fields))
        for path in fields:
            QTest.mouseClick(path, Qt.LeftButton)
            self.assertIs(w.focusWidget(), path)
            QTest.keyClick(path, Qt.Key_A, Qt.ControlModifier)
            self.assertEqual(path.selectedText(), path.text())
        page.storage_btn.setFocus()
        QTest.keyClick(page.storage_btn, Qt.Key_Tab)
        self.assertIs(w.focusWidget(), panel.refresh_btn)
        self.assertEqual(page.overview.horizontalScrollBar().maximum(), 0)
        page.backup_btn.click()
        self.assertEqual(page.backup_panel.home, self.home)
        page.update_btn.click()
        self.assertEqual(page.update_panel.directory, self.program / '.updates')
        self.assertTrue(page.update_panel.save(auto=False))
        self.assertEqual(load_settings(self.program), dict(auto=False))
        self.assertFalse((self.home / '.updates').exists())
        self.assertTrue(w.close())
        reopened = self.launch()
        self.assertEqual(reopened.ai_usage.report()['day_tokens'], 19)
        self.assertFalse((self.program / w.ai_usage.path.name).exists())

    def test_copy_guest_switch_and_return_to_same_root(self):
        self.w = self.launch()
        self.w.switch('account')
        self.page = self.w.account_page
        self.enter(profiles.session(), copy=True)
        self.assertEqual(self.page.home, self.home)
        self.assertEqual(self.page.store.home, self.home)
        self.assertEqual(self.w.today.entries[0]['folder'].parent.parent, self.w.study_home)
        self.assertTrue(any((self.home / '学习备份').glob('*.zip')))
        self.enter(profiles.session(profiles.SECOND))
        self.assertFalse(self.w.today.entries)
        self.assertEqual(self.page.update_panel.directory, self.program / '.updates')
        self.page.sign_out()
        self.follow_switch()
        self.wait_for(lambda: not self.page.signing_out)
        self.assertEqual(self.w.study_home, self.home)
        self.assertEqual(self.w.today.entries[0]['folder'], self.folder)
        self.assertFalse((self.program / 'profiles365').exists())

    def test_damaged_binding_stops_before_recovery_and_independent_window_still_works(self):
        from Hasu import Window
        (self.home / '.study-owner').write_text('invalid', encoding='utf8')
        with patch('archive35.recover') as recover, self.assertRaises(StudyLocationError):
            Window(startup=False)
        recover.assert_not_called()
        isolated = self.home.parent / '独立测试'
        isolated.mkdir()
        window = Window(isolated, startup=False)
        self.addCleanup(window.close)
        self.assertEqual(window.study_home, isolated)
        self.assertEqual(window.account_page.home, isolated)
