"""Run the guest subtitle route with real Qt dialogs and synthetic local media."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave

import test_library as library
from test_resume_install import make_video

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class FirstProgram(unittest.TestCase):
    wait_for = library.Interface.wait_for
    launch = library.Interface.launch

    def setUp(self):
        from Hasu import QApplication
        self.app = QApplication.instance() or QApplication([])
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.home = tmp / '便携版'
        self.home.mkdir()
        for name in ('workspace35.HOME', 'recording.HOME', 'Hasu.HOME'):
            self.enterContext(patch(name, self.home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=tmp / 'fake.dpapi'))
        self.enterContext(patch('bili_session.data_root', return_value=tmp / 'browser'))
        for name in ('socket.socket.connect', 'socket.getaddrinfo', 'resource_setup._download',
                     'recording.platform_title', 'recording.analyze', 'recording.load_whisper',
                     'resume353.recognize_zh'):
            denied = self.enterContext(patch(name, side_effect=AssertionError('offline subtitle route')))
            self.addCleanup(denied.assert_not_called)

        audio = tmp / 'silence.wav'
        with wave.open(str(audio), 'wb') as stream:
            stream.setparams((1, 2, 16000, 0, 'NONE', ''))
            stream.writeframes(bytes(16000 * 2 * 10))
        self.media = tmp / '素材' / '练习.mp4'
        make_video(self.media, audio)
        self.captions = self.media.with_suffix('.srt')
        self.captions.write_text('1\n00:00:01,000 --> 00:00:03,000\nおはよう。\n\n'
                                 '2\n00:00:04,000 --> 00:00:08,000\nまた明日。\n', encoding='utf-8')

    def dialog(self, start, interact):
        """Drive a nested dialog event loop and propagate failures to unittest."""
        from PySide6.QtCore import QTimer
        failures = []
        timer = QTimer()
        timer.setSingleShot(True)

        def respond():
            widget = self.app.activeModalWidget()
            try:
                self.assertIsNotNone(interact, 'Unexpected dialog on restart')
                interact(widget)
            except Exception as error:
                failures.append(error)
                if widget:
                    widget.reject()

        timer.timeout.connect(respond)
        timer.start(20)
        result = start()
        shown = not timer.isActive()
        timer.stop()
        if failures:
            raise failures[0]
        self.assertEqual(shown, interact is not None)
        return result

    def open_guest(self, first):
        from Hasu import APP_VERSION
        from portable_ui import first_run
        from resource_setup import present
        from resource_ui import ResourceDialog

        def welcome(dialog):
            self.assertEqual(dialog.next.text(), '全新开始')
            if self.separate:
                self.assertEqual(dialog.destination, self.home)
                with patch('portable_ui.QFileDialog.getExistingDirectory', return_value=str(self.home.parent)):
                    dialog.browse.click()
                self.library = self.home.parent / f'HoshiRadio-学习资料-{APP_VERSION}'
                self.assertEqual(dialog.destination, self.library)
                self.assertFalse(self.library.exists())
            dialog.next.click()

        def skip(dialog):
            self.assertEqual(dialog.leave.text(), '暂时跳过')
            dialog.leave.click()

        self.assertTrue(self.dialog(lambda: first_run(self.home, APP_VERSION), welcome if first else None))
        self.assertFalse(present(self.home))
        resources = ResourceDialog(self.home)
        self.dialog(resources.exec, skip)
        resources.deleteLater()
        window = self.launch()
        window.restore_account()
        self.assertTrue(window.isVisible())
        self.assertEqual(window.current_page(), 'home')
        self.assertEqual(window.study_home, self.library)
        window.db_path = self.library / '收藏.sqlite3'
        self.assertIsNone(window.account_page.session)
        return window

    def apply_subtitles(self, dialog):
        from PySide6.QtWidgets import QComboBox, QPlainTextEdit, QPushButton
        self.assertEqual(dialog.windowTitle(), '导入外挂字幕')
        order = next(c for c in dialog.findChildren(QComboBox) if c.findText('仅日语') >= 0)
        order.setCurrentText('仅日语')
        preview = dialog.findChild(QPlainTextEdit).toPlainText()
        self.assertIn('おはよう。', preview)
        self.assertIn('また明日。', preview)
        apply = next(b for b in dialog.findChildren(QPushButton) if b.text() == '应用字幕')
        self.assertTrue(apply.isEnabled())
        apply.click()

    def test_skip_drag_pair_replay_and_reopen(self):
        self.exercise_guest(False)

    def test_separate_library_drag_pair_replay_and_reopen(self):
        self.exercise_guest(True)
        self.assertTrue((self.library / 'lessons').is_dir())
        for name in ('lessons', 'today360.sqlite3', '收藏.sqlite3', 'ai_usage362.sqlite3'):
            self.assertFalse((self.home / name).exists())

    def exercise_guest(self, separate):
        self.separate = separate
        self.library = self.home
        from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
        from PySide6.QtGui import QDragEnterEvent, QDropEvent
        from PySide6.QtTest import QTest

        self.assertFalse(list(self.home.iterdir()))
        window = self.open_guest(first=True)
        self.assertEqual(window.today.resume.text(), '选择本地文件')
        self.assertEqual(window.device.currentText(), 'CPU · Turbo')
        # Simulate the default OCR option on bundles that include Chinese recognition.
        window.ocr.setCurrentIndex(0)
        data = QMimeData()
        data.setUrls([QUrl.fromLocalFile(str(p)) for p in (self.media, self.captions)])
        args = (Qt.CopyAction, data, Qt.LeftButton, Qt.NoModifier)
        enter = QDragEnterEvent(QPointF(20, 20), *args)
        self.app.sendEvent(window, enter)
        self.assertTrue(enter.isAccepted())
        drop = QDropEvent(QPointF(20, 20), *args)
        self.dialog(lambda: self.app.sendEvent(window, drop), self.apply_subtitles)
        self.assertTrue(drop.isAccepted())
        self.wait_for(lambda: not window.analyzing and window.player.duration() > 0)
        self.assertEqual(window.current_page(), 'studio')
        self.assertEqual(window.lines.count(), 2)
        self.assertTrue(window.player.hasVideo() and window.player.hasAudio())
        line = window.lines.visualItemRect(window.lines.item(1)).center()
        QTest.mouseClick(window.lines.viewport(), Qt.LeftButton, pos=line)
        self.assertEqual(window.edit.text(), 'また明日。')
        window.replay.click()
        self.wait_for(lambda: window.player.isPlaying() and window.player.position() > 4600
                      and window.player.videoSink().videoFrame().isValid())
        window.pause.click()
        self.assertFalse(window.player.isPlaying())
        position = window.player.position()
        window.learned.click()
        self.assertTrue(window.learned.isChecked())
        self.assertTrue(window.close())

        window = self.open_guest(first=False)
        self.assertEqual(window.today.resume.text(), '继续学习')
        window.today.resume.click()
        self.wait_for(lambda: window.player.duration() > 0 and window.resume_at is None)
        self.assertEqual(window.current_page(), 'studio')
        self.assertEqual(window.lines.currentRow(), 1)
        self.assertEqual(window.edit.text(), 'また明日。')
        self.assertTrue(window.learned.isChecked())
        self.assertAlmostEqual(window.player.position(), position, delta=250)
        self.assertEqual(Path(window.player.source().toLocalFile()), self.media)
