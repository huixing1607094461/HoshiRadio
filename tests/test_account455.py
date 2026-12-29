"""Account navigation, local media and color transitions using temporary libraries."""
import sys
from threading import Event
import unittest
from unittest.mock import patch

import test_library as library
from courses import write


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class OnlineTracks(library.Fixtures):
    def setUp(self):
        super().setUp()
        from download_audio455 import collect
        self.collect = collect
        self.root = self.home / '下载视频'
        self.wav = self.folder / 'audio.wav'
        self.info = self.folder / 'course35.json'

    def test_cached_download_uses_title_and_no_extra_copy_after_rename(self):
        write(self.info, dict(audio=True, title='夜空の話', position=5100))
        original = self.info.read_bytes()
        self.assertEqual(self.collect(self.home), 0)
        saved = self.root / '夜空の話.wav'
        self.assertEqual(saved.read_bytes(), self.wav.read_bytes())
        self.assertEqual(self.info.read_bytes(), original)
        write(self.info, dict(audio=True, title='新的标题'))
        self.assertEqual(self.collect(self.home), 0)
        self.assertEqual(list(self.root.iterdir()), [saved])
        self.assertFalse(saved.samefile(self.wav))

    def test_copy_collision_and_failed_copy_never_modify_existing_audio(self):
        self.root.mkdir()
        other = self.root / '试听.wav'
        contents = b'x' * self.wav.stat().st_size
        other.write_bytes(contents)
        write(self.info, dict(audio=True, title='试听'))
        with patch('download_audio455.copy_one', side_effect=OSError):
            self.assertEqual(self.collect(self.home), 1)
        self.assertEqual(self.collect(self.home), 0)
        self.assertEqual(other.read_bytes(), contents)
        self.assertEqual((self.root / '试听 (2).wav').read_bytes(), self.wav.read_bytes())
        self.assertEqual(self.collect(self.home), 0)
        self.assertEqual(len(list(self.root.iterdir())), 2)

    def test_no_external_import_or_account_crossover_and_cancel(self):
        write(self.info, dict(audio=True, source=str(self.home / '外部.mp3')))
        peer = self.home / 'profiles365' / ('c' * 32) / 'lessons' / self.folder.name
        peer.mkdir(parents=True)
        write(peer / 'course35.json', dict(audio=True, title='其他库'))
        (peer / 'audio.wav').write_bytes(self.wav.read_bytes())
        self.assertEqual(self.collect(self.home), 0)
        self.assertFalse(self.root.exists())
        write(self.info, dict(audio=True, title='本库'))
        cancel = Event()
        cancel.set()
        with self.assertRaises(InterruptedError):
            self.collect(self.home, cancel)
        self.assertFalse(self.root.exists())

    def test_network_audio_is_published_before_recognition_without_network(self):
        import recording
        url = 'https://www.bilibili.com/video/av123/'
        audio = self.wav.read_bytes()
        with patch.object(recording, 'fetch', return_value='临时 / 节目'), patch.object(
                recording, 'decode', side_effect=lambda src, dest, *_: dest.write_bytes(audio)):
            wav, _, _ = recording.prepare(url, Event(), lambda *_: None,
                                           seed=[[0, 1, 'テスト', False]], home=self.home)
        self.assertEqual(wav.read_bytes(), audio)
        self.assertEqual((self.root / '临时 _ 节目.wav').read_bytes(), audio)
        self.assertEqual(len(list(self.root.iterdir())), 1)


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class AccountTabs(library.Fixtures):
    launch = library.Interface.launch
    wait_for = library.Interface.wait_for

    def setUp(self):
        super().setUp()
        from Hasu import QApplication
        self.app = QApplication.instance() or QApplication([])
        self.enterContext(patch('workspace35.HOME', self.home))
        self.enterContext(patch('Hasu.HOME', self.home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.home / 'fake.dpapi'))

    def test_menu_opens_and_closes_without_switching_or_interrupting_playback(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        w = self.launch()
        w.switch('studio')
        anchor, page = w.nav['account'], w.account_page
        with patch.object(w, 'silence') as silence:
            anchor.click()
            self.assertTrue(page.menu.isVisible())
            self.assertFalse(anchor.isChecked())
            self.assertEqual([a.text() for a in page.menu.actions()], ['个人中心', '外观', '我的下载'])
            anchor.click()
            self.assertFalse(page.menu.isVisible())
            QTest.keyClick(anchor, Qt.Key_Down)
            self.assertTrue(page.menu.isVisible())
            QTest.keyClick(page.menu, Qt.Key_Escape)
            self.assertFalse(page.menu.isVisible())
            self.assertEqual(w.current_page(), 'studio')
            silence.assert_not_called()
        QTest.keyClick(anchor, Qt.Key_Return)
        self.assertIs(page.menu.activeAction(), page.overview_btn)
        QTest.keyClick(page.menu, Qt.Key_Down)
        QTest.keyClick(page.menu, Qt.Key_Return)
        self.assertEqual(w.current_page(), 'account')
        self.assertTrue(anchor.isChecked())
        self.assertTrue(w.appearance.dialog.isVisible())
        self.assertFalse(page.menu.isVisible())
        anchor.click()
        self.assertIs(page.menu.activeAction(), page.appearance_btn)
        QTest.keyClick(page.menu, Qt.Key_Escape)
        self.assertTrue(w.appearance.dialog.isVisible())

    def test_blocked_navigation_does_not_open_a_hidden_draft_or_downloads(self):
        w = self.launch()
        page = w.account_page
        with patch.object(w, 'processing', True):
            for item in (page.appearance_btn, page.downloads_btn):
                w.nav['account'].click()
                item.trigger()
                self.assertEqual(w.current_page(), 'home')
                self.assertTrue(page.overview_btn.isChecked())
                self.assertFalse(page.menu.isVisible())
        self.assertIsNone(page.downloads)
        self.assertIsNone(w.appearance.dialog)

    def test_switch_to_my_downloads_keeps_theme_but_discards_background_draft(self):
        from appearance450 import Settings, load
        from test_appearance450 import picture
        from PySide6.QtWidgets import QDialog
        write(self.folder / 'course35.json', dict(title='音声', audio=True))
        root = self.home / '下载视频'
        root.mkdir()
        (root / '节目.mp4').write_bytes(b'fixture')
        w = self.launch()
        a = w.account_page
        self.assertFalse(a.menu.isVisible())
        w.nav['account'].click()
        w.appearance_btn.trigger()
        page = w.appearance.dialog
        self.assertIs(page.window(), w)
        self.assertNotIsInstance(page, QDialog)
        self.assertTrue(a.isAncestorOf(page))
        picture(self.home / '彩.png', '#123456')
        page.request(Settings(folder=str(self.home), name='彩.png'))
        self.wait_for(lambda: page.slide is not None)
        page.themes['dark'].click()
        w.nav['account'].click()
        a.downloads_btn.trigger()
        self.wait_for(lambda: not a.downloads.busy)
        self.assertIsNone(w.appearance.dialog)
        self.assertEqual(load(self.home), Settings(theme='dark'))
        self.assertTrue(w.property('dark'))
        self.assertEqual({r.name for r in a.downloads.items}, {'音声.wav', '节目.mp4'})
        self.assertTrue(a.downloads_btn.isChecked())
        w.switch('home')
        w.switch('account')
        self.assertTrue(a.overview.isVisible() and a.overview_btn.isChecked())
        w.close()
        self.assertTrue(a.downloads.closed)

    def test_pending_picture_cannot_overwrite_new_theme_or_commit_early(self):
        from appearance450 import Settings, load
        from test_appearance450 import picture
        picture(self.home / '彩.png', '#123456')
        w = self.launch()
        w.nav['account'].click()
        w.appearance_btn.trigger()
        page = w.appearance.dialog
        page.request(Settings(folder=str(self.home), name='彩.png'))
        self.assertTrue(page.loader.busy)
        page.themes['dark'].click()
        self.wait_for(lambda: page.slide is not None)
        self.assertEqual(load(self.home), Settings(theme='dark'))
        self.assertEqual(page.slide.settings.theme, 'dark')
        page.apply_btn.click()
        self.assertIsNone(w.appearance.dialog)
        self.assertEqual(load(self.home), Settings(folder=str(self.home), name='彩.png', theme='dark'))

    def test_system_recolor_keeps_selection_and_does_not_restore_hidden_answers(self):
        from PySide6.QtCore import Qt
        w = self.launch()
        browser = w.collection.answer
        w.appearance._system_changed(Qt.ColorScheme.Light)
        browser.setHtml('<p style="color:#242847">日本語 #242847</p>')
        browser.selectAll()
        w.appearance._system_changed(Qt.ColorScheme.Dark)
        self.assertEqual(browser.textCursor().selectedText(), '日本語 #242847')
        self.assertIn('#eef0fc', browser.toHtml())
        browser.clear()
        w.appearance._system_changed(Qt.ColorScheme.Light)
        self.assertEqual(browser.toPlainText(), '')
