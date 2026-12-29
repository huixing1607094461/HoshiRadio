"""Synthetic interruptions, without AI or Internet access."""
import json
import sys
import unittest
from unittest.mock import patch

import test_library as library
import test_note_jobs464 as jobs
import resume_ai465 as recovery
import taskstore465 as store


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class Recovery(library.Fixtures):
    launch = jobs.Notes.launch
    wait_for = jobs.Notes.wait_for
    finish = jobs.Notes.finish
    hold = jobs.Notes.hold

    def setUp(self):
        super().setUp()
        from Hasu import QApplication, QMessageBox
        self.app = QApplication.instance() or QApplication([])
        self.enterContext(patch('workspace35.HOME', self.home))
        self.enterContext(patch('Hasu.HOME', self.home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.home/'fake.dpapi'))
        self.enterContext(patch('Hasu.QMessageBox.question', return_value=QMessageBox.Yes))
        self.api = self.enterContext(patch('Hasu.completion', return_value='模拟讲解'))
        self.start_window()
        self.w.shelf.continue_top()
        self.wait_for(lambda: self.w.player.duration() > 0)

    def start_window(self):
        self.w = self.launch()
        self.w.url.setText('http://localhost/v1')
        self.w.model.setText('test-model')
        self.w.key.setText('synthetic-test-key')
        self.d = self.w.desk

    def test_restart_only_sends_unsaved_after_confirmation(self):
        p = recovery.begin(self.w, '批量', [0, 1])
        self.w.keep_note(0, '已保存讲解')
        self.start_window()
        self.assertIsNone(self.w.lesson_dir)
        result = store.describe(self.w, p.key, p.data)
        self.assertEqual(result[2:], (True, True), result)
        self.assertIn('1 次', result[1])
        self.assertIn('计费', result[1])
        self.api.assert_not_called()
        self.assertTrue(store.resume(self.w, p.key, p.data))
        self.assertFalse(store.resume(self.w, p.key, p.data))
        self.finish()
        self.assertEqual(self.api.call_count, 1)
        self.assertEqual(self.w.note_for(0), '已保存讲解')
        self.assertEqual(self.w.note_for(1), '模拟讲解')
        self.assertFalse(store.records(self.home))
        self.assertFalse(store.resume(self.w, p.key, p.data))

    def test_manual_batch_and_automatic_capture_explicit_scope_only(self):
        for feature in ('单句', '批量', '自动逐句'):
            with self.subTest(feature=feature):
                entered, release = self.hold()
                if feature == '批量':
                    with patch.object(self.d, 'exec', return_value=0):
                        self.w.manage_notes.click()
                    self.d.run.click()
                elif feature == '自动逐句':
                    self.w.auto.setChecked(True)
                    self.w.reader.auto_notes()
                else:
                    self.w.manual()
                self.assertTrue(entered.wait(3))
                records = store.records(self.home)
                self.assertEqual(len(records), 1)
                key, data = next(iter(records.items()))
                self.assertEqual(data['feature'], feature)
                self.assertEqual(data['rows'], '01' if feature == '单句' else '03')
                self.assertRegex(key, r'^ai-[a-f0-9]{64}$')
                raw = json.dumps(records, ensure_ascii=False)
                for private in (*self.w.reader.cfg(), 'ご飯', 'こんにちは', 'http', str(self.home)):
                    self.assertNotIn(private, raw)
                self.w.cancel_notes()
                release.set()
                self.finish()
                self.assertFalse(store.records(self.home))
                self.assertFalse(self.w.book)

    def test_changed_model_allows_redo_only_unfinished(self):
        p = recovery.begin(self.w, '自动逐句', [1])
        self.w.model.setText('different')
        self.assertEqual(store.describe(self.w, p.key, p.data)[2:], (False, True))
        self.assertFalse(store.resume(self.w, p.key, p.data))
        self.api.assert_not_called()
        self.assertTrue(store.resume(self.w, p.key, p.data, True))
        self.finish()
        self.assertFalse(self.w.note_for(0))
        self.assertEqual(self.w.note_for(1), '模拟讲解')
        self.assertEqual(self.api.call_count, 1)
        self.assertFalse(store.records(self.home))

    def test_recovered_auto_stops_on_first_failure(self):
        p = recovery.begin(self.w, '自动逐句', [0, 1])
        self.api.side_effect = TimeoutError()
        self.assertTrue(store.resume(self.w, p.key, p.data))
        self.finish()
        self.assertEqual(self.api.call_count, 1)
        self.assertTrue(self.w.can_retry(0))
        self.assertFalse(store.records(self.home))

    def test_edited_context_and_draft_never_reused(self):
        w = self.w
        p = recovery.begin(w, '单句', [1])
        w.edit.setText('新しい校正')
        self.assertFalse(store.resume(w, p.key, p.data, True))
        self.assertEqual(w.edit.text(), '新しい校正')
        w.correct()
        self.assertEqual(store.describe(w, p.key, p.data)[2:], (False, False))
        self.assertFalse(store.resume(w, p.key, p.data))
        self.api.assert_not_called()

    def test_missing_source_changed_book_and_invalid_tasks(self):
        w = self.w
        p = recovery.begin(w, '单句', [0])
        for changed in ({'rows':'ff'}, {'lesson':'../'}, {'rows':[]}, {'params':'injected'}):
            data = dict(p.data, **changed)
            self.assertEqual(recovery.describe(w, p.key, data)[2:], (False, False))
            self.assertFalse(recovery.resume(w, p.key, data, True))
        with patch.object(w, 'study_home', self.home/'other'):
            self.assertFalse(recovery.resume(w, p.key, p.data))
        library.write(self.folder/'notebook35.json', {w.key_at(0): {'notes':{w.rows[0][1]:'外部更新'}}})
        self.assertFalse(recovery.resume(w, p.key, p.data))
        (self.folder/'turbo10.json').rename(self.folder/'missing.json')
        self.assertFalse(recovery.resume(w, p.key, p.data, True))
        self.api.assert_not_called()
