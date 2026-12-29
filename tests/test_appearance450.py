"""Synthetic pictures and isolated settings for the Windows background picker."""
from contextlib import contextmanager
import sys
from threading import Event, current_thread
import unittest
from unittest.mock import patch

import test_library as library
import test_playlist424 as clips


def picture(path, color, width=72):
    from PySide6.QtGui import QColor, QImage
    image = QImage(width, 48, QImage.Format_RGB32)
    image.fill(QColor(color))
    if not image.save(str(path)):
        raise AssertionError('Could not create the synthetic image')
    return path


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class Images(library.Fixtures):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        import appearance450
        cls.app = QApplication.instance() or QApplication([])
        cls.files = appearance450

    def setUp(self):
        super().setUp()
        self.photos = self.home/'背景 #1'
        self.photos.mkdir()
        self.red = picture(self.photos/'A 赤.PNG', 'red')
        self.blue = picture(self.photos/'b 青.png', 'blue')
        self.config = self.home/self.files.FILE
        self.default = self.files.Settings()
        self.first = self.files.Settings(str(self.photos), self.red.name)
        self.second = self.files.Settings(str(self.photos), self.blue.name)


class Pictures(Images):
    def test_missing_or_bad_config_uses_default_without_rewriting_it(self):
        self.assertEqual(self.files.load(self.home), self.default)
        self.assertFalse(self.config.exists())
        for raw in (b'{', b'[]', b'\xff', b'{"v":1,"folder":"relative","name":"x.png"}'):
            self.config.write_bytes(raw)
            self.assertEqual(self.files.load(self.home), self.default)
            self.assertEqual(self.config.read_bytes(), raw)

    def test_failed_commit_keeps_the_previous_settings_and_original_pictures(self):
        from PySide6.QtCore import QSaveFile
        self.files.save(self.home, self.first)
        before = self.config.read_bytes()
        self.assertEqual(self.files.load(self.home), self.first)
        with patch.object(QSaveFile, 'commit', return_value=False):
            with self.assertRaises(OSError):
                self.files.save(self.home, self.second)
        self.assertEqual(self.config.read_bytes(), before)
        self.files.save(self.home, self.default)
        self.assertEqual(self.files.load(self.home), self.default)
        self.assertEqual(set(self.photos.iterdir()), {self.red, self.blue})

    def test_single_directory_skips_bad_first_file_but_explicit_bad_name_does_not_substitute(self):
        from PySide6.QtGui import QImageReader
        nested = self.photos/'nested'
        nested.mkdir()
        picture(nested/'0.png', 'green')
        (self.photos/'text.txt').write_bytes(self.blue.read_bytes())
        broken = self.photos/'0.png'
        broken.write_bytes(self.red.read_bytes()[:33])
        self.assertTrue(QImageReader(str(broken)).canRead())
        slide = self.files.load_slide(self.files.Settings(str(self.photos)))
        self.assertEqual(slide.names, (broken.name, self.red.name, self.blue.name))
        self.assertEqual(slide.settings, self.first)
        self.assertEqual(slide.image.pixelColor(0, 0).name(), '#ff0000')
        for name in (broken.name, 'missing.png', '../'+self.red.name):
            with self.assertRaises((ValueError, OSError)):
                self.files.load_slide(self.files.Settings(str(self.photos), name))

    def test_missing_empty_and_unreadable_pictures_leave_no_slide(self):
        folder = self.home/'empty'
        settings = self.files.Settings(str(folder))
        with self.assertRaises((ValueError, OSError)):
            self.files.load_slide(settings)
        folder.mkdir()
        with self.assertRaises((ValueError, OSError)):
            self.files.load_slide(settings)
        (folder/'x.jpg').write_bytes(b'no image')
        with self.assertRaises((ValueError, OSError)):
            self.files.load_slide(settings)
        stop = Event()
        stop.set()
        self.assertIsNone(self.files.load_slide(self.first, cancel=stop))

    def test_decoded_size_is_bounded_and_replaced_file_invalidates_preview(self):
        picture(self.blue, 'blue', width=3200)
        slide = self.files.load_slide(self.second)
        self.assertTrue(self.files.valid(slide))
        self.assertLessEqual(slide.image.width(), 2560)
        self.assertEqual(slide.image.pixelColor(0, 0).name(), '#0000ff')
        picture(self.blue, 'green')
        self.assertFalse(self.files.valid(slide))

    def test_painted_background_is_dimmed_and_clearing_it_restores_the_same_artwork(self):
        from twilight import Landscape
        wide, cover = Landscape(wide=True), Landscape()
        wide.resize(392, 146)
        original = wide.grab().toImage()
        for choice, channel in ((self.first, 'red'), (self.second, 'blue')):
            image = self.files.load_slide(choice).image
            cover.set_background(image)
            self.assertIsNone(cover.background)
            wide.set_background(image)
            rendered = wide.grab().toImage()
            c = rendered.pixelColor(rendered.width()//2, rendered.height()//2)
            dominant = getattr(c, channel)()
            self.assertEqual(dominant, max(c.red(), c.green(), c.blue()))
            self.assertLess(dominant, 255)
            self.assertGreater(dominant, c.green())
        wide.set_background(None)
        self.assertEqual(wide.grab().toImage(), original)


class Picker(Images):
    launch = library.Interface.launch
    wait_for = library.Interface.wait_for

    def setUp(self):
        super().setUp()
        self.enterContext(patch('workspace35.HOME', self.home))
        self.enterContext(patch('Hasu.HOME', self.home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.home/'fake.dpapi'))
        self.addCleanup(clips.Playlist.check_callbacks, self, self.enterContext(patch('sys.excepthook')))

    def start(self):
        self.w = self.launch()
        self.controller = self.w.appearance
        self.wait_for(lambda: not self.controller.loader.busy)
        self.assertTrue(self.w.appearance_btn.isEnabled())
        self.assertFalse(self.w.appearance_btn.isChecked())

    def dialog(self):
        self.w.nav['account'].click()
        self.assertEqual(self.w.current_page(), 'account')
        self.assertTrue(self.w.appearance_btn.isVisible())
        self.w.appearance_btn.click()
        self.assertTrue(self.w.appearance_btn.isChecked())
        d = self.controller.dialog
        self.assertTrue(d and d.isVisible())
        self.assertIs(d.window(), self.w)
        self.assertTrue(self.w.account_page.isAncestorOf(d))
        self.wait_for(lambda: not d.loader.busy)
        return d

    def choose(self, d, directory, wait=True):
        with patch('appearance_ui.QFileDialog.getExistingDirectory', return_value=str(directory)) as ask:
            d.choose.click()
            ask.assert_called_once()
        if wait:
            self.wait_for(lambda: not d.loader.busy)

    def banners(self, color=None):
        from twilight import Landscape
        banners = self.controller.banners
        self.assertIn(self.w.shelf.hero, banners)
        self.assertIn(self.w.collection.cover, banners)
        self.assertGreaterEqual(len(banners), 5)
        for banner in banners:
            if color is None:
                self.assertIsNone(banner.background)
            else:
                self.assertEqual(banner.background.pixelColor(0, 0).name(), color)
        for art in self.w.findChildren(Landscape):
            if not art.wide:
                self.assertIsNone(art.background)

    def test_default_and_cancelled_directory_chooser_never_scan_the_working_directory(self):
        with patch('appearance450.load_slide') as load_slide:
            self.start()
            d = self.dialog()
            self.choose(d, '')
            self.assertIsNone(d.slide)
            self.assertIsNone(d.preview.background)
            d.cancel_btn.click()
            load_slide.assert_not_called()
        self.assertFalse(self.config.exists())
        self.banners()

    def test_theme_tiles_have_one_tab_stop_and_save_keyboard_changes_before_escape(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        self.start()
        d = self.dialog()
        self.assertEqual(list(d.themes), ['light', 'dark', 'system'])
        self.assertEqual(d.theme, 'system')
        self.assertNotIn('固定彩羽', d.message.text())
        for key, expected in ((Qt.Key_Right, 'light'), (Qt.Key_Left, 'system'),
                              (Qt.Key_Home, 'light'), (Qt.Key_Down, 'dark'),
                              (Qt.Key_End, 'system'), (Qt.Key_Up, 'dark')):
            QTest.keyClick(d.themes[d.theme], key)
            self.assertEqual(self.files.load(self.home).theme, expected)
            self.assertEqual(d.theme, expected)
            self.assertIs(self.w.focusWidget(), d.themes[expected])
            for name, tile in d.themes.items():
                self.assertEqual(tile.accessibleName(), tile.text())
                self.assertEqual(tile.isChecked(), name == expected)
                self.assertEqual(bool(tile.focusPolicy() & Qt.TabFocus), name == expected)
        with patch('appearance450.save') as save:
            QTest.keyClick(d.themes['dark'], Qt.Key_Space)
            save.assert_not_called()
        QTest.keyClick(d.themes['dark'], Qt.Key_Escape)
        self.assertIsNone(self.controller.dialog)
        self.assertTrue(self.dialog().themes['dark'].isChecked())

    def test_appearance_uses_the_account_scroll_area_and_keeps_actions_reachable(self):
        from PySide6.QtWidgets import QScrollArea
        self.start()
        self.w.resize(1120, 670)
        d = self.dialog()
        self.assertEqual(d.findChildren(QScrollArea), [])
        areas = [a for a in self.w.account_page.findChildren(QScrollArea) if a.isAncestorOf(d)]
        self.assertEqual(len(areas), 1)
        area = areas[0]
        view = area.viewport()
        self.wait_for(lambda: view.rect().contains(d.apply_btn.mapTo(view, d.apply_btn.rect().bottomRight())))
        self.assertTrue(view.rect().contains(self.w.appearance_btn.mapTo(view, self.w.appearance_btn.rect().topLeft())))
        self.choose(d, self.photos)
        for width in (1120, 1480, 1120):
            self.w.resize(width, 670)
            self.app.processEvents()
            self.assertEqual(area.horizontalScrollBar().maximum(), 0)
            self.assertGreaterEqual(d.width(), d.minimumSizeHint().width())
            self.assertGreaterEqual(d.height(), d.heightForWidth(d.width()))
            area.ensureWidgetVisible(d.apply_btn)
            center = d.apply_btn.mapTo(area.viewport(), d.apply_btn.rect().center())
            self.assertTrue(area.viewport().rect().contains(center))

    def test_preview_is_isolated_until_apply_then_restart_and_restore_fixed_art(self):
        files = {p: p.read_bytes() for p in self.photos.iterdir()}
        self.start()
        d = self.dialog()
        self.choose(d, self.photos)
        self.assertNotIn(d.preview, self.controller.banners)
        self.assertEqual(d.slide.settings, self.first)
        self.assertEqual(d.preview.background.pixelColor(0, 0).name(), '#ff0000')
        index = d.picker.findData(self.blue.name)
        self.assertGreaterEqual(index, 0)
        d.picker.setCurrentIndex(index)
        self.wait_for(lambda: not d.loader.busy)
        self.assertEqual(d.preview.background.pixelColor(0, 0).name(), '#0000ff')
        self.assertFalse(self.config.exists())
        self.banners()
        self.choose(d, '')
        self.assertEqual(d.slide.settings, self.second)
        d.apply_btn.click()
        self.assertIsNone(self.controller.dialog)
        self.banners('#0000ff')
        self.assertEqual(self.files.load(self.home), self.second)
        self.assertTrue(self.w.close())
        self.start()
        self.banners('#0000ff')
        d = self.dialog()
        d.reset.click()
        self.assertIsNone(d.preview.background)
        self.banners('#0000ff')
        d.apply_btn.click()
        self.banners()
        self.assertEqual(self.files.load(self.home), self.default)
        self.assertEqual({p: p.read_bytes() for p in self.photos.iterdir()}, files)

    def test_cancel_escape_close_and_leaving_my_page_discard_every_pending_change(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        self.files.save(self.home, self.second)
        previous = self.config.read_bytes()
        self.start()
        for action in ('cancel', 'escape', 'close', 'leave'):
            with self.subTest(action=action):
                d = self.dialog()
                self.assertEqual(d.slide.settings, self.second)
                if action == 'cancel':
                    d.reset.click()
                    d.cancel_btn.click()
                else:
                    self.choose(d, self.photos)
                    self.assertEqual(d.slide.settings, self.first)
                    if action == 'escape':
                        QTest.keyClick(d, Qt.Key_Escape)
                    elif action == 'leave':
                        self.w.switch('home')
                    else:
                        d.close()
                self.assertIsNone(self.controller.dialog)
                self.banners('#0000ff')
                self.assertEqual(self.config.read_bytes(), previous)

    def test_bad_preview_and_failure_to_save_leave_current_background_and_allow_retry(self):
        self.files.save(self.home, self.first)
        self.start()
        d = self.dialog()
        self.choose(d, self.home/'missing')
        self.assertFalse(d.apply_btn.isEnabled())
        self.assertNotIn(str(self.home), d.message.text())
        failed_preview = d.message.text()
        with patch('appearance450.save', side_effect=OSError(str(self.config))):
            d.themes['dark'].click()
        self.assertEqual(d.message.text(), failed_preview)
        self.assertIn('失败', d.theme_note.text())
        self.assertTrue(d.themes['system'].isChecked())
        self.assertFalse(d.apply_btn.isEnabled())
        self.banners('#ff0000')
        self.choose(d, self.photos)
        d.picker.setCurrentIndex(d.picker.findData(self.blue.name))
        self.wait_for(lambda: not d.loader.busy)
        with patch('appearance450.save', side_effect=OSError(str(self.config))):
            d.apply_btn.click()
        self.assertTrue(d.isVisible())
        self.assertIn('无法应用', d.message.text())
        self.assertNotIn(str(self.home), d.message.text())
        self.banners('#ff0000')
        self.assertEqual(self.files.load(self.home), self.first)
        d.apply_btn.click()
        self.banners('#0000ff')

    def test_replaced_preview_cannot_apply_and_lost_committed_image_falls_back_on_restart(self):
        self.files.save(self.home, self.second)
        self.start()
        d = self.dialog()
        self.choose(d, self.photos)
        self.assertEqual(d.slide.settings, self.first)
        self.red.write_bytes(b'broken')
        d.apply_btn.click()
        self.assertTrue(d.isVisible())
        self.assertIn('无法应用', d.message.text())
        self.banners('#0000ff')
        d.cancel_btn.click()
        self.blue.write_bytes(b'broken')
        d = self.dialog()
        self.assertTrue(self.controller.failed)
        self.banners()
        d.reject()
        self.assertTrue(self.w.close())
        self.start()
        self.assertTrue(self.controller.failed)
        self.banners()
        self.assertEqual(self.files.load(self.home), self.second)

    def test_library_change_prevents_an_old_page_writing_either_library(self):
        other = self.home/'other'
        other.mkdir()
        self.files.save(self.home, self.second)
        self.start()
        d = self.dialog()
        self.choose(d, self.photos)
        with patch.object(self.w, 'study_home', other):
            d.apply_btn.click()
            self.assertTrue(d.isVisible())
            self.assertFalse((other/self.files.FILE).exists())
            self.assertEqual(self.files.load(self.home), self.second)
            self.banners('#0000ff')
        d.reject()

    @contextmanager
    def delayed_load(self):
        original = self.files.load_slide
        slide = original(self.first)
        started, release = Event(), Event()
        workers = []

        def delayed(settings, *, cancel=None):
            if settings.folder != self.first.folder:
                return original(settings, cancel=cancel)
            workers.append(current_thread())
            started.set()
            release.wait(10)
            return slide

        with patch('appearance450.load_slide', side_effect=delayed):
            try:
                yield started, slide
            finally:
                release.set()
                self.wait_for(lambda: not any(worker.is_alive() for worker in workers))
                self.app.processEvents()

    def test_closing_during_startup_cancels_the_load_and_discards_its_result(self):
        self.files.save(self.home, self.first)
        with self.delayed_load() as (started, slide):
            self.w = self.launch()
            self.controller = self.w.appearance
            self.wait_for(started.is_set)
            token = self.controller.loader.task
            self.assertFalse(self.w.appearance_btn.isEnabled())
            self.assertTrue(self.w.close())
            self.assertTrue(token.is_set())
            self.controller.loader.finished.emit(token, slide)
        self.assertIsNone(self.controller.slide)
        self.banners()

    def test_old_worker_cannot_replace_a_newer_directory_preview(self):
        self.start()
        d = self.dialog()
        other = self.home/'other'
        other.mkdir()
        new = picture(other/'new.png', 'green')
        with self.delayed_load() as (started, old):
            self.choose(d, self.photos, wait=False)
            self.wait_for(started.is_set)
            token = d.loader.task
            self.assertFalse(d.apply_btn.isEnabled())
            self.choose(d, other)
            self.assertTrue(token.is_set())
            d.loader.finished.emit(token, old)
        self.assertEqual(d.slide.settings.name, new.name)
        self.assertEqual(d.picker.currentData(), new.name)
        d.cancel_btn.click()
        self.banners()
        self.assertFalse(self.config.exists())

    def test_collapse_during_preview_discards_late_results_after_reopening(self):
        self.files.save(self.home, self.second)
        self.start()
        d = self.dialog()
        with self.delayed_load() as (started, old):
            self.choose(d, self.photos, wait=False)
            self.wait_for(started.is_set)
            token = d.loader.task
            self.w.account_page.downloads_btn.click()
            self.wait_for(lambda: not self.w.account_page.downloads.busy)
            self.assertIs(self.controller.dialog, d)
            self.assertFalse(token.is_set())
            # Queue a late completion before its sender is scheduled for deletion.
            d.loader.finished.emit(token, old)
            self.w.appearance_btn.click()
            self.assertTrue(token.is_set())
            self.assertIsNone(self.controller.dialog)
            self.assertFalse(self.w.appearance_btn.isChecked())
            self.w.appearance_btn.click()
            reopened = self.controller.dialog
            self.assertIsNot(reopened, d)
        self.assertEqual(reopened.settings, self.second)
        self.assertEqual(reopened.preview.background.pixelColor(0, 0).name(), '#0000ff')
        self.assertEqual(self.files.load(self.home), self.second)
        self.banners('#0000ff')
