"""Interruption and explicit resume with disposable sources and fake recognizers."""
import hashlib
import os
from pathlib import Path
import shutil
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import test_library as library
from test_tasks import segment


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class Analysis(library.Fixtures):
    launch = library.Interface.launch
    wait_for = library.Interface.wait_for

    def setUp(self):
        super().setUp()
        import analysis465
        import recording
        import taskstore465
        from Hasu import QApplication
        self.handlers = analysis465
        self.store = taskstore465
        self.app = QApplication.instance() or QApplication([])
        for name in ('workspace35.HOME', 'Hasu.HOME', 'recording.HOME'):
            self.enterContext(patch(name, self.home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.home / 'test.dpapi'))
        self.enterContext(patch('bili_session.data_root', return_value=self.home / 'browser'))
        for name in ('socket.socket.connect', 'Hasu.teach', 'Hasu.completion'):
            mock = self.enterContext(patch(name, side_effect=AssertionError('no service calls')))
            self.addCleanup(mock.assert_not_called)
        self.transcribe = self.enterContext(patch('recording.load_whisper')).return_value.transcribe
        self.enterContext(patch('study.Reader'))
        self.ocr = self.enterContext(patch('study.subtitles'))
        self.src = self.home / '下载视频' / '练习.wav'
        self.src.parent.mkdir()
        shutil.copyfile(self.folder / 'audio.wav', self.src)
        self.lesson = recording.folder_for(str(self.src), home=self.home)

    def record(self):
        (key, data), = self.store.records(self.home).items()
        self.assertRegex(key, '^analysis-[a-f0-9]{24}$')
        return key, data

    def finish(self, w):
        self.wait_for(lambda: not w.analyzing and not w.processing and w.events.empty())
        if w.wav:
            self.wait_for(lambda: w.player.duration() > 0 and w.resume_at is None)

    def interrupt(self, force=False, top=None):
        w = self.launch()

        def parts():
            yield segment(0, 2, '前半です。')
            w.stop.set()
            yield segment(3, 4, '未完成。')

        self.transcribe.return_value = (parts(), None)
        self.assertTrue(w.launch_analysis(str(self.src), int(top is None), ('cpu', force, False, top)))
        self.finish(w)
        self.assertTrue(w.close())
        self.assertEqual(library.read(self.lesson / 'asr353.json', {})['frame'], 32000)
        key, data = self.record()
        self.assertNotIn('前半です', (self.home / self.store.FILE).read_text('utf8'))
        self.assertEqual(data['stage'], 'asr')
        return key, data

    def test_forced_transcription_reopens_at_frame_without_automatic_requests(self):
        from Hasu import QMessageBox, Qt
        from tasks353 import TaskDialog
        key, data = self.interrupt(force=True)
        w = self.launch()
        self.assertEqual(self.transcribe.call_count, 1)
        self.assertEqual(self.store.describe(w, key, data)[2:], (True, True))
        for field in (w.auto, w.reader.auto):
            field.blockSignals(True)
            field.setChecked(True)
            field.blockSignals(False)
        w.task_dialog = TaskDialog(w)
        w.task_dialog.setAttribute(Qt.WA_DontShowOnScreen)
        w.task_button.click()
        w.task_dialog.recovery_btn.click()
        dialog = w.recovery_dialog
        self.assertIn('2.0 / 12.0', dialog.detail.text())
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.No):
            dialog.resume_btn.click()
        self.assertEqual(self.transcribe.call_count, 1)
        self.assertEqual(self.record(), (key, data))
        self.transcribe.return_value = ([segment(1, 2, '後半です。')], None)
        with patch('recording.decode', side_effect=AssertionError('reuse the WAV')) as decode:
            with patch.object(QMessageBox, 'question', return_value=QMessageBox.Yes):
                dialog.resume_btn.click()
            self.assertTrue(w.analyzing)
            self.assertFalse(self.store.resume(w, key, data))
            self.finish(w)
        decode.assert_not_called()
        self.assertEqual(len(self.transcribe.call_args.args[0]), 10 * 16000)
        self.assertEqual([r[1] for r in w.rows], ['前半です。', '後半です。'])
        self.assertFalse(w.auto.isChecked() or w.reader.auto.isChecked() or w.tasks.unfinished_tasks)
        self.assertFalse(self.store.records(self.home))
        self.assertFalse((self.lesson / 'asr353.json').exists())

    def test_ocr_recovers_only_remaining_rows_with_original_options(self):
        from recording import folder_for
        from test_resume_install import make_video
        self.src = self.home / '媒体' / '练习.mp4'
        make_video(self.src, self.folder / 'audio.wav')
        self.lesson = folder_for(str(self.src), home=self.home)
        lines = [[i, i+1, f'台詞{i}', False] for i in range(12)]
        self.lesson.mkdir()
        shutil.copyfile(self.folder / 'audio.wav', self.lesson / 'audio.wav')
        library.write(self.lesson / 'turbo10.json', lines)
        w = self.launch()
        w.precise.setChecked(True)

        def first(*args, **kwargs):
            w.stop.set()
            return ['前段'] * 10

        self.ocr.side_effect = first
        self.assertTrue(w.launch_analysis(str(self.src), 0, ('cpu', False, False, .5)))
        self.finish(w)
        self.assertTrue(w.close())
        key, data = self.record()
        self.assertEqual(data['stage'], 'ocr')
        w = self.launch()
        details = self.store.describe(w, key, data)
        self.assertIn('10 / 12', details[1])
        self.assertTrue(details[2])
        self.ocr.side_effect = None
        self.ocr.return_value = ['尾一', '尾二']
        self.assertTrue(self.store.resume(w, key, data))
        self.finish(w)
        self.transcribe.assert_not_called()
        self.assertEqual(self.ocr.call_args.args[1], lines[10:])
        self.assertEqual(self.ocr.call_args.args[4:6], (.5, True))
        self.assertEqual(w.zh, ['前段'] * 10 + ['尾一', '尾二'])
        self.assertFalse(self.store.records(self.home))

    def test_resuming_japanese_saves_unrelated_ocr_checkpoint_before_crossing_stages(self):
        key, data = self.interrupt(top=.7)
        path = self.lesson / 'ocr353.json'
        library.write(path, {'key': 'other-draft', 'hints': ['旧稿']})
        raw = path.read_bytes()
        w = self.launch()
        self.transcribe.return_value = ([segment(1, 2, '後半です。')], None)
        self.ocr.return_value = ['新的前半', '新的后半']
        self.assertTrue(self.store.resume(w, key, data))
        self.finish(w)
        backup = self.home / self.handlers.BACKUPS / ('ocr353-' + hashlib.sha256(raw).hexdigest() + '.json')
        self.assertEqual(backup.read_bytes(), raw)
        self.assertEqual(w.zh, self.ocr.return_value)
        self.assertFalse(self.store.records(self.home))

    def test_ocr_failure_after_japanese_success_keeps_recovery_without_retranscribing(self):
        w = self.launch()
        self.transcribe.return_value = ([segment(0, 2, '一番。')], None)
        self.ocr.side_effect = ValueError('unavailable')
        w.launch_analysis(str(self.src), 0, ('cpu', True, False, .7))
        self.finish(w)
        key, data = self.record()
        self.assertTrue((self.lesson / 'turbo10.json').exists())
        self.assertTrue(self.store.describe(w, key, data)[2])
        self.ocr.side_effect = None
        self.ocr.return_value = ['第一。']
        self.assertTrue(self.store.resume(w, key, data))
        self.finish(w)
        self.assertEqual(self.transcribe.call_count, 1)
        self.assertEqual(w.zh, ['第一。'])
        self.assertFalse(self.store.records(self.home))

    def test_interrupted_replacement_does_not_publish_or_retranscribe_the_new_draft(self):
        old = [[0, 3, '以前の記録。', False]]
        self.lesson.mkdir()
        library.write(self.lesson / 'turbo10.json', old)
        self.transcribe.return_value = ([segment(i, i+1, f'台詞{i}') for i in range(12)], None)
        w = self.launch()

        def first(*args, **kwargs):
            w.stop.set()
            return ['已识别'] * 10

        self.ocr.side_effect = first
        self.assertTrue(w.launch_analysis(str(self.src), 0, ('cpu', True, False, .7)))
        self.finish(w)
        self.assertTrue(w.close())
        self.assertEqual(library.read(self.lesson / 'turbo10.json', []), old)
        key, data = self.record()
        w = self.launch()
        self.assertIn('10 / 12', self.store.describe(w, key, data)[1])
        self.ocr.side_effect = None
        self.ocr.return_value = ['倒数第二', '最后']
        self.assertTrue(self.store.resume(w, key, data))
        self.finish(w)
        self.assertEqual(self.transcribe.call_count, 1)
        self.assertEqual(len(self.ocr.call_args.args[1]), 2)
        self.assertEqual(w.zh, ['已识别'] * 10 + ['倒数第二', '最后'])
        self.assertEqual(len(library.read(self.lesson / 'turbo10.json', [])), 12)
        self.assertFalse(self.store.records(self.home))

    def test_same_length_checkpoint_and_source_edits_with_restored_timestamp(self):
        key, data = self.interrupt()
        w = self.launch()
        for path in (self.lesson / 'asr353.json', self.src):
            before = path.read_bytes()
            st = path.stat()
            changed = (before.replace('前半'.encode(), '後半'.encode()) if path != self.src
                       else before[:60] + b'X' + before[61:])
            self.assertNotEqual(changed, before)
            self.assertEqual(len(changed), len(before))
            path.write_bytes(changed)
            os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
            self.assertFalse(self.store.resume(w, key, data))
            path.write_bytes(before)
            os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
            self.assertTrue(self.store.describe(w, key, data)[2])

    def test_changed_original_rejects_old_checkpoint_and_rechecks_confirmation(self):
        key, data = self.interrupt()
        w = self.launch()
        path = self.lesson / 'asr353.json'
        before = path.read_bytes()
        self.assertTrue(self.store.describe(w, key, data)[2])
        with self.src.open('ab') as out:
            out.write(b'changed')
        self.assertFalse(self.store.resume(w, key, data))
        self.assertIn('变化', self.store.describe(w, key, data)[1])
        self.assertEqual(self.transcribe.call_count, 1)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(self.record(), (key, data))
        self.src.rename(self.src.with_suffix('.moved'))
        self.assertEqual(self.store.describe(w, key, data)[2:], (False, False))

    def test_redo_preserves_damaged_checkpoint_and_aborts_if_backup_blocked(self):
        key, data = self.interrupt()
        path = self.lesson / 'asr353.json'
        damaged = b'{"frame":'
        path.write_bytes(damaged)
        w = self.launch()
        self.assertEqual(self.store.describe(w, key, data)[2:], (False, True))
        self.assertFalse(self.store.resume(w, key, data))
        backup = self.home / self.handlers.BACKUPS / ('asr353-' + hashlib.sha256(damaged).hexdigest() + '.json')
        backup.parent.mkdir()
        backup.write_bytes(b'other')
        self.assertFalse(self.store.resume(w, key, data, redo=True))
        self.assertEqual((backup.read_bytes(), path.read_bytes()), (b'other', damaged))
        backup.rename(backup.with_name('other'))
        self.transcribe.return_value = ([segment(0, 3, '最初から。')], None)
        self.assertTrue(self.store.resume(w, key, data, redo=True))
        self.finish(w)
        self.assertEqual(len(self.transcribe.call_args.args[0]), 12 * 16000)
        self.assertEqual(backup.read_bytes(), damaged)
        self.assertFalse(self.store.records(self.home))

    def test_scoped_sources_parameters_and_no_signed_links(self):
        h = self.handlers
        options = ('cpu', False, False, None)
        account = self.home / 'profiles365' / ('c' * 32)
        account.mkdir(parents=True)
        source = account / '节目.wav'
        shutil.copyfile(self.src, source)
        for home, bad in [(account, self.src), (self.home, source),
                          (self.home, 'https://example.invalid/a.mp4?signature=secret')]:
            self.assertIsNone(h.register(home, str(bad), options, True, False, 0, None))
        self.assertFalse(self.store.records(self.home) or self.store.records(account))
        key, data = h.register(self.home, str(self.src), options, True, False, 0, None)
        h.register(self.home, str(self.src), options, True, False, 0, None)
        self.assertEqual(self.record(), (key, data))
        self.assertEqual(h.describe(SimpleNamespace(study_home=account), key, data)[2:], (False, False))
        second, _ = h.register(self.home, str(self.src), ('cpu', False, False, .7), False, True, 0, None)
        self.assertNotEqual(second, key)
        page = 'https://www.bilibili.com/video/av123/?p=2&signature=secret'
        _, public = h.register(self.home, page, options, True, False, 0, None)
        self.assertEqual(public['source'], 'https://www.bilibili.com/video/av123/?p=2')
        self.assertNotIn('secret', (self.home / self.store.FILE).read_text('utf8'))
        h.observer(self.home, (key, data), lambda *_: None)('lesson', (self.lesson / 'audio.wav', [], 'CPU'))
        self.assertIn(second, self.store.records(self.home))
        self.assertNotIn(key, self.store.records(self.home))

    def test_same_external_original_does_not_make_tasks_interchangeable(self):
        with tempfile.TemporaryDirectory() as external:
            path = shutil.copyfile(self.src, Path(external) / 'external.wav')
            keys = set()
            homes = [self.home] + [self.home / 'profiles365' / (c * 32) for c in 'ab']
            for home in homes:
                home.mkdir(exist_ok=True, parents=True)
                key, data = self.handlers.register(home, str(path), ('cpu', False, False, None), True, False, 0)
                self.assertNotIn(key, keys)
                keys.add(key)
                for target in homes:
                    details = self.store.describe(SimpleNamespace(study_home=target), key, data)
                    self.assertEqual(details[2:], (False, home == target))
