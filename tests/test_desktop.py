"""Local playback, download and settings regression tests. No account or real API needed."""
import sys
import tempfile
import threading
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class Desktop(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from Hasu import QApplication
        except ImportError as exc:
            raise unittest.SkipTest(str(exc))
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(patch('workspace35.HOME', self.root))
        self.path = self.root / 'teaching.dpapi'
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.path))

    def window(self):
        from Hasu import Window, Qt
        w = Window()
        w.setAttribute(Qt.WA_DontShowOnScreen)
        w.show()
        self.app.processEvents()
        self.addCleanup(w.close)
        return w

    def test_key_bindings_and_editors(self):
        from Hasu import Qt, QDialog, QLineEdit
        from PySide6.QtTest import QTest
        w = self.window()
        wav = self.root / 'audio.wav'
        with wave.open(str(wav), 'wb') as f:
            f.setparams((1, 2, 16000, 0, 'NONE', ''))
            f.writeframes(bytes(16000 * 2 * 7))
        w.audio.setMuted(True)
        w.load(wav, [(i,i+1,str(i),False) for i in range(5)],'test')
        QTest.qWait(250)
        def press(target, key):
            target.setFocus()
            QTest.keyClick(target, key)
        press(w.lines, Qt.Key_Space)
        self.assertTrue(w.player.isPlaying())
        press(w.track, Qt.Key_Space)
        self.assertFalse(w.player.isPlaying())
        press(w.lines, Qt.Key_Up)
        self.assertEqual((w.vol.value(),w.lines.currentRow()),(75,0))
        press(w.vol, Qt.Key_Down)
        self.assertEqual(w.vol.value(),70)
        press(w.follow, Qt.Key_Space)
        self.assertTrue(w.player.isPlaying())
        self.assertTrue(w.follow.isChecked())
        w.lines.item(1).setHidden(True)
        press(w.track, Qt.Key_Right)
        self.assertEqual(w.lines.currentRow(),2)
        press(w.lines, Qt.Key_Left)
        self.assertEqual(w.lines.currentRow(),0)
        w.silence()
        w.edit.setText('ab')
        press(w.edit, Qt.Key_Left)
        press(w.edit, Qt.Key_Space)
        self.assertEqual(w.edit.text(),'a b')
        press(w.edit, Qt.Key_Up)
        press(w.speed, Qt.Key_Down)
        self.assertEqual(w.vol.value(),70)
        self.assertFalse(w.player.isPlaying())
        dialog = QDialog(w)
        field = QLineEdit(dialog)
        QTest.keyClick(field, Qt.Key_Space)
        self.assertEqual(field.text(),' ')

    def test_settings_reopen_and_clear(self):
        from PySide6.QtTest import QTest
        w=self.window()
        w.provider.setCurrentIndex(1)
        w.key.setText('test-only-123')
        w.provider.setCurrentIndex(2)
        w.url.setText('https://example.invalid/api')
        w.model.setText('test-model')
        w.key.setText('test-only-456')
        QTest.qWait(850)
        blob=self.path.read_bytes()
        self.assertNotIn(b'test-only',blob)
        self.assertNotIn(b'example.invalid',blob)
        w.close()
        w=self.window()
        self.assertEqual((w.provider.currentIndex(),w.url.text(),w.model.text(),w.key.text()),
                         (2,'https://example.invalid/api','test-model','test-only-456'))
        w.url.setText('https://other.invalid/api')
        self.assertEqual(w.key.text(),'')
        w.provider.setCurrentIndex(1)
        self.assertEqual(w.key.text(),'test-only-123')
        w.teaching.clear_key()
        w.close()
        w=self.window()
        self.assertEqual((w.provider.currentIndex(),w.key.text()),(1,''))
        self.assertFalse(w.auto.isChecked())

    def test_save_failure_never_writes_plaintext(self):
        w=self.window()
        with patch('teaching_settings.protect',side_effect=OSError):
            w.key.setText('not-real')
            w.teaching.flush(explicit=True)
            self.assertFalse(self.path.exists())
            self.assertIn('失败',w.status.text())
            w.close()

    def test_progress(self):
        from download import transfer_tracks
        w=self.window()
        w.previous_page = w.stack.currentWidget()
        w.stack.setCurrentWidget(w.download_panel)
        w.downloading=True
        items=[]
        data={'v':b'v'*350000, 'a':b'a'*200000}
        def receive(page,url,start,end):
            raw=data[url[-1]]
            return raw[start:end+1],len(raw)
        def track(name):
            return dict(id=32,baseUrl='https://example.bilivideo.com/'+name)
        def report(kind,value):
            w.emit(kind,value)
            w.tick()
            items.append(w.download_panel.bar.value())
        with patch('download.read_range',side_effect=receive):
            transfer_tracks(None,track('v'),track('a'),self.root/'v',self.root/'a',
                            threading.Event(),report)
        self.assertEqual(items,sorted(items))
        self.assertEqual(items[-1],100)
        self.assertTrue(any(0<i<100 for i in items))
        self.assertEqual((self.root/'a').read_bytes(),data['a'])
        w.emit('download_stage','合并中')
        w.tick()
        self.assertEqual(w.download_panel.bar.maximum(),0)
        w.download_result('download_error','已取消')
        self.assertIs(w.stack.currentWidget(),w.previous_page)


    def test_player_reload(self):
        from download import BrowserError, public_media
        from unittest.mock import MagicMock
        link = 'https://www.bilibili.com/video/BV1Test00001/'
        track = dict(id=32, baseUrl='https://example.bilivideo.com/v')
        state = dict(play=dict(dash=dict(video=[track], audio=[track])))
        page = MagicMock()
        page.url = link
        page.evaluate.side_effect = [BrowserError('Execution context was destroyed'), state]
        with patch('download.edge') as browser:
            browser.return_value.__enter__.return_value = page
            with public_media(link, threading.Event(), lambda *_: None, 32) as media:
                self.assertEqual(media[1], track)
            page.wait_for_load_state.assert_called_once()
            def switch_part(*args):
                page.url = link + '?p=2'
                return state
            page.evaluate.side_effect = switch_part
            with self.assertRaisesRegex(ValueError, '分 P'):
                with public_media(link, threading.Event(), lambda *_: None, 32):
                    self.fail('wrong episode')
