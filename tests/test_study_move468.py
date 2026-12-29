"""Exercise the actual storage button, worker, window replacement and resume path."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

import test_first_program as guest
import test_profiles365 as profiles
import test_study_move_ui468 as ui
from storage_paths import study_root
from study_move468 import request_move


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class MoveStudy(unittest.TestCase):
    setUp = guest.FirstProgram.setUp
    wait_for = guest.FirstProgram.wait_for
    launch = profiles.Handoff.launch
    follow_switch = profiles.Handoff.follow_switch
    enter = profiles.Handoff.enter
    open_panel = ui.MoveUI.open_panel
    choose = ui.MoveUI.choose
    dialog = guest.FirstProgram.dialog
    apply_subtitles = guest.FirstProgram.apply_subtitles
    open_guest = guest.FirstProgram.open_guest
    exercise_guest = guest.FirstProgram.exercise_guest

    def move(self):
        self.w.nav['account'].click()
        self.page = self.w.account_page
        self.open_panel()
        target = self.home.parent / ('HoshiRadio-学习资料-' + self.w.version_tag.text())
        original = self.app.quitOnLastWindowClosed()
        with patch('storage_ui462.QFileDialog.getExistingDirectory', return_value=str(target.parent)):
            self.choose()
        self.follow_switch()
        self.assertEqual(original, self.app.quitOnLastWindowClosed())
        self.assertEqual(self.w.current_page(), 'account')
        self.assertTrue(self.page.storage_panel.isVisible())
        self.wait_for(self.w.backup_schedule._idle)
        return target

    def test_move_then_continue_video_after_reopening(self):
        self.exercise_guest(False)
        self.w = self.app.station_window
        self.w.audio.setMuted(True)
        target = self.move()
        self.assertEqual(study_root(self.home), target, self.page.storage_panel.move_status.text())
        self.assertTrue((self.home / 'lessons').is_dir())
        self.assertTrue(self.w.close())
        self.library = target
        fresh = self.open_guest(first=False)
        fresh.audio.setMuted(True)
        fresh.today.resume.click()
        self.wait_for(lambda: fresh.player.duration() > 0 and fresh.resume_at is None)
        self.assertEqual(fresh.lines.currentRow(), 1)
        self.assertTrue(fresh.learned.isChecked())
        self.assertEqual(fresh.edit.text(), 'また明日。')
        self.assertEqual(Path(fresh.player.source().toLocalFile()), self.media)

    def test_session_and_storage_follow_account_without_copying_login(self):
        service = Mock(spec=profiles.AuthService, host=profiles.HOST)
        service.logout.return_value = None
        self.enterContext(patch.object(profiles.AuthService, 'load', return_value=service))
        self.enterContext(patch('profiles365.protect', side_effect=profiles.fake_protect))
        self.w = self.launch()
        self.page = self.w.account_page
        self.w.switch('account')
        session = profiles.session()
        self.enter(session, remember=True)
        old_login = self.page.store.path
        old_library = self.w.study_home
        self.w.ai_usage.record('单句', '测试', 22)
        target = self.move()
        self.assertEqual(study_root(self.home), target, self.page.storage_panel.move_status.text())
        self.assertIs(self.page.session, session)
        self.assertFalse(self.page.remembered)
        self.assertTrue(old_login.exists())
        self.assertFalse(self.page.store.path.exists())
        self.assertEqual(self.w.study_home, target / old_library.relative_to(self.home))
        self.assertEqual(self.w.ai_usage.report()['day_tokens'], 22)
        self.page.sign_out()
        self.follow_switch()
        self.assertEqual(self.w.study_home, target)
        self.assertEqual(self.w.ai_usage.report()['day_tokens'], 0)

    def test_busy_unsaved_and_copy_failure(self):
        self.w = self.launch()
        target = self.home.parent / '新库'
        self.wait_for(self.w.backup_schedule._idle)
        with patch.object(self.w, 'notes_in_flight', return_value=True), self.assertRaises(RuntimeError):
            request_move(self.w, target)
        with patch.object(self.w.today, 'save', return_value=False), self.assertRaises(RuntimeError):
            request_move(self.w, target)
        self.assertFalse(self.w.retired)
        self.assertFalse(target.exists())
        with patch('migrate_install.relocate_study', side_effect=OSError):
            target = self.move()
        self.assertIn('已重新打开原库', self.page.storage_panel.move_status.text())
        self.assertFalse(target.exists())
        self.assertEqual(self.w.study_home, self.home)
        self.assertEqual(study_root(self.home), self.home)
