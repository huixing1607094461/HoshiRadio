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
class AccountSections(library.Fixtures):
    launch = library.Interface.launch
    wait_for = library.Interface.wait_for

    def setUp(self):
        super().setUp()
        from Hasu import QApplication
        self.app = QApplication.instance() or QApplication([])
        self.enterContext(patch('workspace35.HOME', self.home))
        self.enterContext(patch('Hasu.HOME', self.home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.home / 'fake.dpapi'))

    def test_one_click_shows_profile_then_four_full_width_sections(self):
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QPushButton, QScrollArea
        w = self.launch()
        w.resize(1120, 670)
        w.switch('studio')
        anchor, page = w.nav['account'], w.account_page
        anchor.click()
        self.app.processEvents()
        self.assertEqual(w.current_page(), 'account')
        self.assertTrue(anchor.isChecked())
        self.assertTrue(page.title.isVisible() and page.settings.isVisible())
        self.assertIs(w.appearance_btn, page.appearance_btn)
        area = page.overview
        self.assertIsInstance(area, QScrollArea)
        self.assertEqual(area.verticalScrollBar().value(), 0)
        self.assertEqual(area.horizontalScrollBar().maximum(), 0)
        self.assertIsNone(w.appearance.dialog)
        self.assertIsNone(page.downloads)
        self.assertIsNone(page.backup_panel)
        self.assertIsNone(page.storage_panel)
        body = area.widget()
        self.assertFalse(any(b.text() == '备份学习数据' for b in body.findChildren(QPushButton)))
        previous_bottom = page.state.mapTo(body, page.state.rect().bottomLeft()).y()
        sections = (page.appearance_btn, page.downloads_btn, page.backup_btn, page.storage_btn)
        for btn, title in zip(sections, ('外观', '我的资源', '备份与恢复', '存储管理')):
            self.assertIsInstance(btn, QPushButton)
            self.assertEqual(btn.text(), title)
            self.assertEqual(btn.accessibleName(), title)
            self.assertFalse(btn.isChecked())
            self.assertGreater(btn.mapTo(body, QPoint()).y(), previous_bottom)
            self.assertGreater(btn.width(), area.viewport().width() * .85)
            previous_bottom = btn.mapTo(body, btn.rect().bottomLeft()).y()
        for btn in sections:
            for x, opened in ((20, True), (btn.width() - 32, False)):
                area.ensureWidgetVisible(btn)
                point = QPoint(x, btn.height() // 2)
                self.assertTrue(area.viewport().rect().contains(btn.mapTo(area.viewport(), point)))
                QTest.mouseClick(btn, Qt.LeftButton, pos=point)
                self.app.processEvents()
                if opened and btn is page.storage_btn:
                    self.wait_for(lambda: page.storage_panel.job is None)
                self.assertEqual(btn.isChecked(), opened)
                self.assertIn('收起' if opened else '展开', btn.accessibleDescription())
                self.assertTrue(page.overview.isVisible() and page.title.isVisible())
        self.assertIsNone(w.appearance.dialog)
        self.assertFalse(page.downloads.isVisible())
        self.assertFalse(page.backup_panel.isVisible())
        self.assertFalse(page.storage_panel.isVisible())

    def test_keyboard_opens_and_closes_each_section_independently_in_one_scroll_area(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        w = self.launch()
        w.resize(1120, 670)
        w.nav['account'].click()
        page = w.account_page
        area = page.overview
        self.app.processEvents()
        collapsed = area.verticalScrollBar().maximum()
        for button, key, appearance, resources in (
                (page.appearance_btn, Qt.Key_Space, True, False),
                (page.downloads_btn, Qt.Key_Return, True, True),
                (page.appearance_btn, Qt.Key_Enter, False, True),
                (page.downloads_btn, Qt.Key_Space, False, False)):
            area.ensureWidgetVisible(button)
            button.setFocus()
            QTest.keyClick(button, key)
            self.app.processEvents()
            self.assertIs(w.focusWidget(), button)
            self.assertEqual(page.appearance_btn.isChecked(), appearance)
            self.assertEqual(page.downloads_btn.isChecked(), resources)
            self.assertEqual(w.appearance.dialog is not None, appearance)
            self.assertEqual(page.downloads is not None and page.downloads.isVisible(), resources)
            self.assertEqual(area.horizontalScrollBar().maximum(), 0)
            if button.isChecked():
                self.assertGreater(area.verticalScrollBar().maximum(), collapsed)
                self.assertTrue(area.viewport().rect().contains(button.mapTo(area.viewport(), button.rect().center())))
        self.wait_for(lambda: area.verticalScrollBar().maximum() == collapsed)

    def test_tab_enters_the_section_below_its_header_in_reverse_open_order(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        w = self.launch()
        w.nav['account'].click()
        page = w.account_page
        page.storage_btn.click()
        self.wait_for(lambda: page.storage_panel.job is None)
        page.backup_btn.click()
        page.downloads_btn.click()
        self.wait_for(lambda: not page.downloads.busy)
        for theme in ('system', 'dark'):
            with self.subTest(theme=theme):
                page.appearance_btn.click()
                self.app.processEvents()
                draft = w.appearance.dialog
                chosen = draft.themes[theme]
                self.assertTrue(chosen.isChecked())
                for header, first in ((page.appearance_btn, chosen),
                                      (page.downloads_btn, page.downloads.refresh_btn),
                                      (page.backup_btn, page.backup_panel.backup_btn),
                                      (page.storage_btn, page.storage_panel.refresh_btn)):
                    header.setFocus()
                    QTest.keyClick(header, Qt.Key_Tab)
                    self.assertIs(w.focusWidget(), first)
                    QTest.keyClick(first, Qt.Key_Backtab, Qt.ShiftModifier)
                    self.assertIs(w.focusWidget(), header)
                draft.themes['dark'].click()
                page.appearance_btn.click()
                self.assertIsNone(w.appearance.dialog)
                self.assertTrue(page.downloads.isVisible())

    def test_blocked_navigation_does_not_open_a_hidden_draft_or_downloads(self):
        w = self.launch()
        page = w.account_page
        with patch.object(w, 'processing', True):
            w.nav['account'].click()
            self.assertEqual(w.current_page(), 'home')
            for item in (page.appearance_btn, page.downloads_btn, page.backup_btn, page.storage_btn):
                item.click()
                self.assertFalse(item.isChecked())
        w.nav['account'].click()
        page.freeze(True)
        try:
            for item in (page.appearance_btn, page.downloads_btn, page.backup_btn, page.storage_btn):
                item.click()
                self.assertFalse(item.isChecked())
        finally:
            page.freeze(False)
        self.assertIsNone(page.downloads)
        self.assertIsNone(page.backup_panel)
        self.assertIsNone(page.storage_panel)
        self.assertIsNone(w.appearance.dialog)

    def test_resources_keep_background_draft_until_leaving_my_page(self):
        from appearance450 import Settings, load
        from test_appearance450 import picture
        from PySide6.QtWidgets import QDialog
        write(self.folder / 'course35.json', dict(title='音声', audio=True))
        root = self.home / '下载视频'
        root.mkdir()
        (root / '节目.mp4').write_bytes(b'fixture')
        w = self.launch()
        a = w.account_page
        w.nav['account'].click()
        w.appearance_btn.click()
        page = w.appearance.dialog
        self.assertIs(page.window(), w)
        self.assertNotIsInstance(page, QDialog)
        self.assertTrue(a.isAncestorOf(page))
        picture(self.home / '彩.png', '#123456')
        page.request(Settings(folder=str(self.home), name='彩.png'))
        self.wait_for(lambda: page.slide is not None)
        page.themes['dark'].click()
        draft = page.slide
        a.downloads_btn.click()
        self.wait_for(lambda: not a.downloads.busy)
        self.assertIs(w.appearance.dialog, page)
        self.assertIs(page.slide, draft)
        self.assertTrue(a.appearance_btn.isChecked() and a.downloads_btn.isChecked())
        self.assertEqual(load(self.home), Settings(theme='dark'))
        self.assertTrue(w.property('dark'))
        self.assertEqual({r.name for r in a.downloads.items}, {'音声.wav', '节目.mp4'})
        w.nav['home'].click()
        self.assertIsNone(w.appearance.dialog)
        self.assertEqual(load(self.home), Settings(theme='dark'))
        w.nav['account'].click()
        self.app.processEvents()
        self.assertTrue(a.overview.isVisible())
        self.assertEqual(a.overview.verticalScrollBar().value(), 0)
        self.assertFalse(a.appearance_btn.isChecked() or a.downloads_btn.isChecked())
        self.assertFalse(a.downloads.isVisible())
        w.appearance_btn.click()
        self.assertIsNone(w.appearance.dialog.slide)
        w.close()
        self.assertTrue(a.downloads.closed)

    def test_pending_picture_cannot_overwrite_new_theme_or_commit_early(self):
        from appearance450 import Settings, load
        from test_appearance450 import picture
        picture(self.home / '彩.png', '#123456')
        w = self.launch()
        w.nav['account'].click()
        w.appearance_btn.click()
        page = w.appearance.dialog
        page.request(Settings(folder=str(self.home), name='彩.png'))
        self.assertTrue(page.loader.busy)
        page.themes['dark'].click()
        self.wait_for(lambda: page.slide is not None)
        self.assertEqual(load(self.home), Settings(theme='dark'))
        self.assertEqual(page.slide.settings.theme, 'dark')
        page.apply_btn.click()
        self.assertIsNone(w.appearance.dialog)
        self.assertFalse(w.appearance_btn.isChecked())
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
