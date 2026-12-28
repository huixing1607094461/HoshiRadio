"""First-run checks with an empty model directory, temporary lessons and no network."""
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import resource_setup as setup


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class FirstRun(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.network = self.enterContext(patch.object(setup, '_download',
                                                      side_effect=AssertionError('offline test')))
        self.addCleanup(self.network.assert_not_called)

    def wait_for(self, predicate):
        end = time.monotonic() + 5
        while not predicate():
            self.assertLess(time.monotonic(), end, 'Timed out waiting for the resource dialog')
            self.app.processEvents()
            time.sleep(.01)

    def dialog(self):
        from PySide6.QtCore import Qt
        from resource_ui import ResourceDialog
        dialog = ResourceDialog(self.root)
        dialog.setAttribute(Qt.WA_DontShowOnScreen)
        dialog.show()

        def finish():
            if dialog.busy:
                dialog.stop.set()
                self.wait_for(lambda: not dialog.busy)
            dialog.close()
            dialog.deleteLater()
            self.app.processEvents()

        self.addCleanup(finish)
        return dialog

    def test_initial_check_can_be_skipped_without_preparing_anything(self):
        from PySide6.QtWidgets import QLabel
        with patch.object(setup, 'prepare') as prepare:
            dialog = self.dialog()
            self.wait_for(lambda: not dialog.busy)
            self.assertFalse(dialog.report.asr_ready)
            self.assertIn('model.bin', dialog.message.text())
            self.assertIn('可用空间', dialog.space.text())
            self.assertTrue(any(str(self.root / 'model') in w.text() for w in dialog.findChildren(QLabel)))
            dialog.verify.click()
            self.wait_for(lambda: not dialog.busy)
            dialog.leave.click()
            self.assertFalse(dialog.isVisible())
            prepare.assert_not_called()
        self.assertFalse(list(self.root.iterdir()))

    def test_insufficient_space_blocks_download_but_not_local_import(self):
        with patch.object(setup, '_free', return_value=1):
            dialog = self.dialog()
            self.wait_for(lambda: not dialog.busy)
            self.assertIn('空间不足', dialog.message.text())
            self.assertFalse(dialog.online.isEnabled())
            self.assertTrue(dialog.local.isEnabled())

    def test_progress_failure_and_user_initiated_retry(self):
        proceed = threading.Event()

        def prepare(root, *, source, gpu, progress, stop):
            if not proceed.is_set():
                progress('下载', 'model/model.bin', 1, 4)
                proceed.wait(5)
                raise setup.ResourceError('model/model.bin 下载中断')
            return setup.Report((), (), 10**10)

        with patch.object(setup, '_free', return_value=10**10), \
                patch.object(setup, 'prepare', side_effect=prepare) as run:
            dialog = self.dialog()
            self.addCleanup(proceed.set)
            self.wait_for(lambda: not dialog.busy)
            dialog.gpu.setChecked(True)
            dialog.online.click()
            self.wait_for(lambda: dialog.progress.value() == 25)
            self.assertIn('model/model.bin', dialog.message.text())
            self.assertFalse(dialog.verify.isEnabled() or dialog.online.isEnabled())
            self.assertIsNone(run.call_args.kwargs['source'])
            self.assertFalse(run.call_args.kwargs['gpu'])
            proceed.set()
            self.wait_for(lambda: not dialog.busy)
            self.assertIn('下载中断', dialog.message.text())
            self.assertIn('重试', dialog.online.text())
            self.assertEqual(run.call_count, 1)
            dialog.online.click()
            self.wait_for(lambda: not dialog.busy)
            self.assertEqual(run.call_count, 2)
            self.assertTrue(dialog.report.asr_ready)
            self.assertIn('已就绪', dialog.space.text())
            self.assertFalse(dialog.online.isEnabled())

    def test_cancel_import_then_check_again(self):
        source = self.root / '旧版'
        source.mkdir()
        started = threading.Event()

        def prepare(root, *, source, gpu, progress, stop):
            started.set()
            if stop.wait(5):
                raise InterruptedError('已停止准备')
            raise AssertionError('missing cancellation')

        with patch('resource_ui.QFileDialog.getExistingDirectory', return_value=str(source)), \
                patch.object(setup, 'prepare', side_effect=prepare) as run:
            dialog = self.dialog()
            self.wait_for(lambda: not dialog.busy)
            dialog.gpu.setChecked(True)
            dialog.local.click()
            self.wait_for(started.is_set)
            self.assertEqual(run.call_args.kwargs['source'], source)
            self.assertTrue(run.call_args.kwargs['gpu'])
            dialog.leave.click()
            self.wait_for(lambda: not dialog.busy)
            self.assertTrue(dialog.stop.is_set())
            self.assertIn('停止', dialog.message.text())
            self.assertTrue(dialog.isVisible())
            dialog.verify.click()
            self.wait_for(lambda: not dialog.busy)
            self.assertFalse(dialog.stop.is_set())
            self.assertFalse(dialog.report.asr_ready)
            run.assert_called_once()

    def test_skip_during_initial_check_waits_for_worker(self):
        def check(root, *, progress, stop):
            if stop.wait(5):
                raise InterruptedError('已停止校验')
            raise AssertionError('missing cancellation')

        with patch.object(setup, 'check', side_effect=check):
            dialog = self.dialog()
            dialog.leave.click()
            self.assertTrue(dialog.stop.is_set())
            self.wait_for(lambda: not dialog.busy)
            self.assertFalse(dialog.isVisible())

    def test_cpu_defaults_and_cached_vocals_without_separator(self):
        from Hasu import Window
        for name in ('workspace35.HOME', 'Hasu.HOME', 'recording.HOME'):
            self.enterContext(patch(name, self.root))
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.root / 'fake.dpapi'))
        window = Window(self.root, startup=False)
        self.addCleanup(window.close)
        self.assertEqual(window.analysis_options(), ('cpu', False, False, None))
        self.assertFalse(window.vocal.isEnabled())
        window.busy(True)
        window.busy(False)
        self.assertFalse(window.vocal.isEnabled())
        lesson = self.root / 'lessons' / 'old'
        lesson.mkdir(parents=True)
        (lesson / 'turbo10.json').write_bytes(b'[]')
        window.prepare_course(lesson / 'audio.wav', '', '', True, {'clean': True, 'title': '测试'})
        self.assertTrue(window.info['clean'])
        self.assertFalse(window.vocal.isChecked())
        self.assertFalse(window.analysis_options()[2])
        with patch('resource_ui.ResourceDialog') as create:
            window.start.setEnabled(False)
            window.recognition_resources()
            create.assert_not_called()
            window.start.setEnabled(True)
            create.return_value.report = setup.Report((), (), 10**10)
            window.recognition_resources()
            create.assert_called_once_with(self.root, window.settings)
            self.assertTrue(window.vocal.isEnabled())
            self.assertFalse(window.vocal.isChecked())


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class TranscriptionGuard(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch('recording.HOME', self.root))
        self.model = self.enterContext(patch('recording.WhisperModel'))
        get = self.enterContext(patch.object(setup, '_download'))
        self.addCleanup(get.assert_not_called)

    def test_load_whisper_never_loads_missing_or_cancelled_models(self):
        from recording import load_whisper
        with self.assertRaisesRegex(setup.ResourceError, 'config.json.*设置 → 识别资源'):
            load_whisper('cpu')
        stop = threading.Event()
        stop.set()
        with self.assertRaises(InterruptedError):
            load_whisper('cuda', stop)
        self.model.assert_not_called()

    def test_verified_model_uses_local_directory_for_both_devices(self):
        from recording import load_whisper
        stop = threading.Event()
        for device, kind in (('cpu', 'int8'), ('cuda', 'float16')):
            with self.subTest(device=device), patch('recording.verify_asr') as verify:
                load_whisper(device, stop)
                verify.assert_called_once_with(self.root, stop=stop)
                kwargs = self.model.call_args.kwargs
                self.assertEqual(self.model.call_args.args, (str(self.root / 'model'),))
                self.assertTrue(kwargs['local_files_only'])
                self.assertEqual((kwargs['device'], kwargs['compute_type']), (device, kind))

    def test_subtitles_and_cached_lessons_work_without_asr(self):
        from recording import prepare
        path = self.root / 'sample.wav'
        with wave.open(str(path), 'wb') as f:
            f.setparams((1, 2, 16000, 0, 'NONE', ''))
            f.writeframes(bytes(8000))
        seed = [[0., .2, 'はい', False, '好']]
        args = (str(path), threading.Event(), lambda *_: None)
        with patch('recording.verify_asr') as verify:
            _, lines, _ = prepare(*args, seed=seed, home=self.root)
            _, cached, _ = prepare(*args, home=self.root)
            self.assertEqual(lines, [seed[0][:4]])
            self.assertEqual(cached, lines)
            verify.assert_not_called()
            self.model.assert_not_called()


if __name__ == '__main__':
    unittest.main()
