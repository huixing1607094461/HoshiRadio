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
        self.assertIn('已清理原位置', self.page.storage_panel.move_status.text())
        self.assertFalse(any(p.is_file() for p in (self.home / 'lessons').rglob('*')))
        self.assertTrue((target / 'lessons').is_dir())
        self.assertTrue(self.media.is_file())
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
        self.assertFalse((old_library / 'ai_usage362.sqlite3').exists())
        self.page.sign_out()
        self.follow_switch()
        self.assertEqual(self.w.study_home, target)
        self.assertEqual(self.w.ai_usage.report()['day_tokens'], 0)

    def test_cleanup_error_keeps_new_library_and_reports_original(self):
        self.w = self.launch()
        self.w.ai_usage.record('单句', '测试', 13)
        with patch('release_old469.release_files', side_effect=PermissionError):
            target = self.move()
        self.assertIn('未能全部清理', self.page.storage_panel.move_status.text())
        self.assertEqual(study_root(self.home), target)
        self.assertEqual(self.w.ai_usage.report()['day_tokens'], 13)
        self.assertTrue((self.home / 'ai_usage362.sqlite3').is_file())

    def test_second_move_only_removes_the_most_recent_verified_files(self):
        from storage_paths import bind_study_root
        source = bind_study_root(self.home, self.home.parent / '原库')
        self.w = self.launch()
        media = Path('下载视频/示例.mp4')
        (source / media).parent.mkdir(exist_ok=True)
        (source / media).write_bytes(b'media')
        other = source / 'other.txt'
        other.write_bytes(b'keep')
        self.w.ai_usage.record('单句', '测试', 17)
        target = self.move()
        self.assertFalse((source / media).exists())
        self.assertEqual(other.read_bytes(), b'keep')
        self.assertEqual((target / media).read_bytes(), b'media')
        next_target = self.home.parent / '第二处'
        request_move(self.w, next_target)
        self.follow_switch()
        self.assertEqual(self.w.study_home, next_target)
        self.assertEqual((next_target / media).read_bytes(), b'media')
        self.assertFalse((target / media).exists())
        self.assertEqual(self.w.ai_usage.report()['day_tokens'], 17)
        self.assertEqual(other.read_bytes(), b'keep')

    def test_window_open_failure_never_starts_cleanup(self):
        self.w = self.launch()
        self.w.ai_usage.record('单句', '测试', 13)
        self.wait_for(self.w.backup_schedule._idle)
        with patch.object(type(self.w), '__init__', side_effect=OSError), \
                patch('release_old469.release_files') as release, \
                patch('study_move468.QMessageBox.critical') as message, patch.object(self.app, 'quit'):
            request_move(self.w, self.home.parent / '新库')
        message.assert_called_once()
        release.assert_not_called()
        self.assertTrue((self.home / 'ai_usage362.sqlite3').is_file())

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
        with patch('migrate_install.relocate_study', side_effect=OSError), \
                patch('release_old469.release_files') as release:
            target = self.move()
        release.assert_not_called()
        self.assertIn('已重新打开原库', self.page.storage_panel.move_status.text())
        self.assertFalse(target.exists())
        self.assertEqual(self.w.study_home, self.home)
        self.assertEqual(study_root(self.home), self.home)
