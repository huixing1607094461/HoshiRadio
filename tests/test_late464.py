"""Offline explanation flows with controlled delivery to real temporary Windows libraries."""
from functools import partial
import shutil
import sys
from threading import Event
import unittest
from unittest.mock import Mock, patch

import test_library as library
from notes355 import versions


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class LateExplanations(library.Fixtures):
    wait_for = library.Interface.wait_for

    def setUp(self):
        super().setUp()
        import test_profiles365 as profiles
        from Hasu import QApplication, QMessageBox
        self.app = QApplication.instance() or QApplication([])
        for name in ('workspace35.HOME', 'Hasu.HOME', 'recording.HOME'):
            self.enterContext(patch(name, self.home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.home / 'test.dpapi'))
        self.enterContext(patch('bili_session.data_root', return_value=self.home / 'browser'))
        self.enterContext(patch('profiles365.protect', side_effect=profiles.fake_protect))
        self.enterContext(patch.object(profiles.AuthService, 'load',
                                       return_value=Mock(spec=profiles.AuthService, host=profiles.HOST)))
        offline = self.enterContext(patch('socket.socket.connect', side_effect=AssertionError('offline')))
        self.addCleanup(offline.assert_not_called)
        errors = self.enterContext(patch('sys.excepthook'))
        self.addCleanup(errors.assert_not_called)
        self.confirm = self.enterContext(patch.object(QMessageBox, 'question', return_value=QMessageBox.Yes))
        self.api = self.enterContext(patch('Hasu.teach', return_value='模拟讲解'))
        self.book = self.folder / 'notebook35.json'
        lines = ['こんにちは。', '雨が降った。', '帰りましょう。', 'また明日。']
        library.write(self.folder / 'turbo10.json', [[3*i, 3*i+3, t, False] for i, t in enumerate(lines)])
        library.write(self.folder / 'ocr-0.7.json', ['你好。', '下雨了。', '回去吧。', '明天见。'])
        library.write(self.book, {'9|また明日。': {'notes': {'また明日。': '旧讲解'}, 'zh': '自定译文'}})
        self.follow_switch = partial(profiles.Handoff.follow_switch, self)
        self.w = w = profiles.Handoff.launch(self)
        self.addCleanup(self.release_media)
        self.page = w.account_page
        w.audio.setMuted(True)
        w.today.resume.click()
        self.wait_for(lambda: w.player.duration() > 0 and w.resume_at is None)
        w.url.setText('http://localhost/v1')
        w.model.setText('test')

    def release_media(self):
        if not self.w.retired:
            if self.w.desk.isVisible():
                self.w.desk.reject()
            self.w.release_media()
            self.app.processEvents()

    def manage(self):
        from Hasu import Qt
        d = self.w.desk
        d.setAttribute(Qt.WA_DontShowOnScreen)
        with patch.object(d, 'exec', side_effect=d.open):
            self.w.manage_notes.click()
        self.assertTrue(d.isVisible())
        return d

    def finish(self):
        w = self.w
        self.wait_for(lambda: not w.tasks.unfinished_tasks and w.events.empty() and not w.desk.ticket)

    def test_only_selected_failure_is_retried_once_even_on_double_click(self):
        from Hasu import Qt, QMessageBox
        w = self.w
        self.api.side_effect = [TimeoutError('secret-marker'), '第一份成果', ValueError(), '重试成果']
        d = self.manage()
        d.run.click()
        d.run.click()
        self.finish()
        self.assertEqual(self.api.call_count, 3)
        self.assertEqual([w.note_jobs[i].state for i in range(3)], ['失败', '已完成', '失败'])
        self.assertIn('超时', w.note_jobs[0].error)
        self.assertNotIn('secret-marker', w.note_jobs[0].error)
        items = {d.jobs.item(i).data(Qt.UserRole): d.jobs.item(i) for i in range(d.jobs.count())}
        self.assertEqual(items[0].checkState(), Qt.Unchecked)
        items[2].setCheckState(Qt.Checked)
        self.confirm.return_value = QMessageBox.No
        d.retry.click()
        self.assertEqual(self.api.call_count, 3)
        self.confirm.return_value = QMessageBox.Yes
        d.retry.click()
        d.retry.click()
        self.finish()
        self.assertEqual([c.args[1] for c in self.api.call_args_list],
                         ['こんにちは！', '雨が降った。', '帰りましょう。', '帰りましょう。'])
        self.assertEqual(w.note_jobs[0].state, '失败')
        self.assertTrue(w.note_jobs[2].retry)
        d.reject()
        w.open_entry(library.scan(self.home)[0][0])
        self.wait_for(lambda: w.player.duration() > 0 and w.resume_at is None)
        self.assertEqual([w.note_for(i) for i in range(4)], ['', '第一份成果', '重试成果', '旧讲解'])
        self.assertEqual(w.zh[3], '自定译文')
        self.assertEqual(len(versions(w.book[w.key_at(1)])), 1)

    def delayed(self, line):
        started, release = Event(), Event()
        self.addCleanup(release.set)

        def answer(_, text, *args, **kwargs):
            if text == line:
                started.set()
                if not release.wait(10):
                    raise TimeoutError()
                return '迟到回复'
            return '已生成'

        self.api.side_effect = answer
        return started, release

    def test_cancel_in_flight_keeps_finished_and_stops_later_requests(self):
        w = self.w
        started, release = self.delayed(w.rows[1][1])
        d = self.manage()
        d.run.click()
        self.wait_for(started.is_set)
        d.cancel_all.click()
        d.cancel_all.click()
        release.set()
        self.finish()
        self.assertEqual(self.api.call_count, 2)
        self.assertEqual([w.note_for(i) for i in range(4)], ['已生成', '', '', '旧讲解'])
        self.assertEqual(w.note_jobs[1].state, '已取消')
        self.assertFalse(w.can_retry(1))
        self.assertNotIn('等待讲解…', [r[2] for r in w.rows])
        self.assertNotIn('迟到回复', self.book.read_text('utf8'))

    def test_unsaved_correction_during_request_stays_in_editor(self):
        w = self.w
        before = self.book.read_bytes()
        started, release = self.delayed(w.rows[0][1])
        w.explain.click()
        self.wait_for(started.is_set)
        w.edit.setText('書きかけ')
        release.set()
        self.finish()
        self.assertEqual(w.edit.text(), '書きかけ')
        self.assertEqual(w.rows[0][1], 'こんにちは！')
        self.assertEqual(w.note_jobs[0].state, '已取消')
        self.assertEqual(self.book.read_bytes(), before)

    def test_timeout_does_not_replace_legacy_note_or_create_an_extra_version(self):
        w = self.w
        before = self.book.read_bytes()
        w.lines.setCurrentRow(3)
        self.api.side_effect = TimeoutError()
        w.explain.click()
        self.finish()
        self.assertEqual(w.note_jobs[3].state, '失败')
        self.assertEqual(w.notes.toPlainText(), '旧讲解')
        self.assertTrue(w.can_retry(3))
        self.assertEqual(self.book.read_bytes(), before)
        w.keep_note(3, '已恢复历史版本')
        self.assertFalse(w.can_retry(3))

    def pending_result(self):
        # Delay delivery after the request has returned, without blocking account handoff.
        w = self.w
        send, pending = w.emit, []

        def hold(kind, value):
            if kind == 'note':
                pending.append(value)
            else:
                send(kind, value)

        with patch.object(w, 'emit', side_effect=hold):
            w.explain.click()
            self.wait_for(lambda: pending and not w.tasks.unfinished_tasks and w.events.empty())
        return pending[0]

    def test_late_reply_after_opening_same_line_in_another_episode(self):
        w = self.w
        other = self.folder.with_name('2' * 20)
        shutil.copytree(self.folder, other)
        old = self.pending_result()
        w.open_entry(next(e for e in library.scan(self.home)[0] if e['folder'] == other))
        self.assertEqual(w.lesson_dir, other)
        self.api.return_value = '本期讲解'
        w.explain.click()
        self.finish()
        w.emit('note', old)
        w.tick()
        self.assertEqual(w.note_for(0), '本期讲解')
        self.assertNotIn('模拟讲解', (other / self.book.name).read_text('utf8'))
        self.assertNotIn('模拟讲解', self.book.read_text('utf8'))

    def enter_account(self):
        import test_profiles365 as profiles
        session = profiles.session()
        account = profiles.account_library(self.home, profiles.HOST, session.uid)
        other = account / 'lessons' / self.folder.name
        shutil.copytree(self.folder, other)
        self.w.nav['account'].click()
        profiles.Handoff.enter(self, session)
        self.w.audio.setMuted(True)
        self.w.open_entry(library.scan(account)[0][0])
        self.wait_for(lambda: self.w.player.duration() > 0 and self.w.resume_at is None)
        self.assertEqual(self.w.lesson_dir, other)
        return other / self.book.name

    def test_handoff_discards_late_guest_reply_even_with_same_lesson_id(self):
        old = self.w
        before = self.book.read_bytes()
        reply = self.pending_result()
        other = self.enter_account()
        self.assertTrue(old.retired)
        old.emit('note', reply)
        old.tick()
        self.w.tick()
        self.assertFalse(self.w.note_jobs)
        self.assertEqual(self.w.note_for(0), '')
        self.assertEqual(self.book.read_bytes(), before)
        self.assertEqual(other.read_bytes(), before)

    def test_expired_login_cancels_running_batch_before_returning_to_guest(self):
        other = self.enter_account()
        before = other.read_bytes()
        old = self.w
        started, release = self.delayed(old.rows[0][1])
        d = self.manage()
        d.run.click()
        self.wait_for(started.is_set)
        self.page.force_guest()
        self.assertTrue(self.page.expiring)
        self.assertFalse(d.isVisible())
        self.assertEqual(old.note_jobs[0].state, '已取消')
        self.assertFalse(d.queue)
        release.set()
        self.follow_switch()
        self.assertTrue(old.retired)
        self.assertIsNone(self.page.session)
        self.assertEqual(self.w.study_home, self.home)
        self.assertEqual(self.api.call_count, 1)
        self.assertEqual(self.book.read_bytes(), before)
        self.assertEqual(other.read_bytes(), before)
