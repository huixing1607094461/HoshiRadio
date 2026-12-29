"""Offline worker/GUI boundaries on an intentionally delayed, fake completion."""
from contextlib import closing
import sqlite3
import sys
from threading import Event
import unittest
from unittest.mock import patch

import test_coach as coach
import test_library as library


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class Notes(library.Fixtures):
    launch = coach.Desk.launch
    wait_for = coach.Desk.wait_for
    finish = coach.Desk.finish

    def setUp(self):
        super().setUp()
        from Hasu import QApplication, QMessageBox
        self.app = QApplication.instance() or QApplication([])
        self.enterContext(patch('workspace35.HOME', self.home))
        self.enterContext(patch('Hasu.HOME', self.home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.home / 'fake.dpapi'))
        self.enterContext(patch('Hasu.QMessageBox.question', return_value=QMessageBox.Yes))
        self.api = self.enterContext(patch('Hasu.completion', return_value='模拟讲解'))
        self.w = self.launch()
        self.w.shelf.continue_top()
        self.wait_for(lambda: self.w.player.duration() > 0)
        self.d = self.w.desk
        self.w.url.setText('http://localhost/v1')
        self.w.model.setText('test')

    def ledger(self):
        with closing(sqlite3.connect(self.w.ai_usage.path)) as db:
            return db.execute('SELECT feature,ok,retry,tokens FROM requests ORDER BY id').fetchall()

    def hold(self):
        entered = Event()
        release = Event()
        self.addCleanup(release.set)

        def delayed(*args, usage):
            entered.set()
            if not release.wait(8):
                raise TimeoutError()
            usage.append(21)
            return '迟到的结果'

        self.api.side_effect = delayed
        return entered, release

    def test_discard_inflight_skip_queue_and_account_exactly_once(self):
        w = self.w
        entered, release = self.hold()
        w.keep_note(0, '保留原版')
        self.assertTrue(w.ask(0, False))
        self.assertTrue(entered.wait(3))
        self.assertIsNone(w.ask(0, False))
        self.assertTrue(w.ask(1, False))
        self.assertEqual([v.state for v in w.note_jobs.values()], ['请求中', '等待中'])
        w.cancel_notes()
        w.cancel_notes()
        self.assertTrue(w.notes_in_flight())
        self.assertEqual(w.rows[0][2], '保留原版')
        self.assertFalse(w.rows[1][2])
        release.set()
        self.finish()
        self.assertFalse(w.notes_in_flight())
        self.assertEqual(self.api.call_count, 1)
        self.assertEqual(w.note_for(0), '保留原版')
        self.assertTrue(all(j.state == '已取消' for j in w.note_jobs.values()))
        self.assertFalse(w.can_retry(0) or w.can_retry(1))
        self.assertEqual(self.ledger(), [('单句', 1, 0, 21)])

    def test_automatic_failure_stops_all_unsent_before_gui_tick(self):
        w = self.w
        w.auto.setChecked(True)
        self.api.side_effect = TimeoutError('private detail')
        first = w.ask(0, True)
        w.ask(1, True)
        self.finish()
        self.assertFalse(w.auto.isChecked())
        self.assertTrue(w.can_retry(0))
        self.assertIn('超时', w.note_jobs[0].error)
        self.assertNotIn('private detail', w.note_jobs[0].error)
        self.assertEqual(w.note_jobs[1].state, '已取消')
        self.assertIsNone(w.ask(1, False, retry=True))
        w.manual()
        self.assertIn('勾选', w.status.text())
        self.assertIsNone(w.ask(0, True))
        self.assertEqual(self.api.call_count, 1)
        self.api.side_effect = None
        self.assertNotEqual(first, w.ask(0, False, retry=True))
        self.assertIsNone(w.ask(0, False, retry=True))
        self.finish()
        self.assertEqual(w.note_jobs[0].state, '已完成')
        self.assertEqual(w.note_for(0), '模拟讲解')
        self.assertIsNone(w.ask(0, False, retry=True))
        self.assertEqual(self.ledger(), [('自动逐句', 0, 0, None), ('自动逐句', 1, 1, None)])

    def test_existing_note_must_still_match_when_retrying(self):
        w = self.w
        self.api.side_effect = TimeoutError()
        w.keep_note(0, '旧讲解')
        w.manual()
        self.finish()
        self.assertTrue(w.can_retry(0))
        self.assertEqual(w.rows[0][2], '旧讲解')
        w.keep_note(0, '手动调整')
        self.assertFalse(w.can_retry(0))
        self.assertIsNone(w.ask(0, False, retry=True))
        self.assertEqual(self.api.call_count, 1)

    def test_unsaved_edit_and_an_already_queued_reply(self):
        w = self.w
        send, delivered = w.emit, Event()

        def enqueue(kind, payload):
            send(kind, payload)
            if kind == 'note':
                delivered.set()

        with patch.object(w, 'emit', side_effect=enqueue):
            w.ask(0, False)
            # No events are processed until after cancellation.
            self.assertTrue(delivered.wait(3))
        w.cancel_notes()
        w.tick()
        self.assertFalse(w.note_for(0))
        entered, release = self.hold()
        w.ask(0, False)
        self.assertTrue(entered.wait(3))
        w.edit.setText('まだ保存しない')
        release.set()
        self.finish()
        self.assertEqual(w.edit.text(), 'まだ保存しない')
        self.assertFalse(w.note_for(0))
        self.assertEqual(w.note_jobs[0].state, '已取消')

    def test_unloaded_course_and_retired_account_do_not_receive_work(self):
        w = self.w
        entered, release = self.hold()
        w.ask(0, False)
        w.ask(1, False)
        self.assertTrue(entered.wait(3))
        w.reset_notes()
        w.course += 1
        release.set()
        self.finish()
        self.assertFalse(w.note_jobs or w.book)
        self.assertEqual(self.api.call_count, 1)
        w.rows[0][2] = ''
        w.account_page.expiring = True
        try:
            self.assertIsNone(w.ask(0, False))
        finally:
            w.account_page.expiring = False
