"""Immediate theme changes and independent background drafts in disposable study libraries."""
from contextlib import closing
from dataclasses import asdict, replace
import json
from unittest.mock import patch

import test_appearance450 as local
import test_playlist424 as clips


KEYS = ('light', 'dark', 'system')
LEGACY = ('rainbow', 'sakura', 'sky', 'lotus', 'star', 'midnight')


class Presets(local.Images):
    def test_theme_changes_only_colors_and_survives_rotation(self):
        import design
        from themes454 import THEMES, effective, preset, stylesheet
        self.assertEqual(tuple(THEMES), KEYS)
        self.assertEqual(stylesheet('light'), design.STYLE)
        source = replace(self.first, shuffle=True, startup=True, minutes=15)
        custom = replace(source, brightness=32, mask=47, blur=11, font='serif',
                         size=4, compact=True, simple=True, theme='dark')
        self.assertEqual(self.default.theme, 'system')
        self.assertEqual(len({stylesheet(key) for key in KEYS}), 2)
        for key in THEMES:
            with self.subTest(theme=key):
                chosen = preset(custom, key)
                self.assertEqual(chosen.theme, key)
                self.assertEqual(chosen, replace(custom, theme=key))
                theme = THEMES[effective(key)]
                self.assertEqual(preset(chosen, key), chosen)
                self.assertIn(theme.accent.lower(), stylesheet(key).lower())
                self.assertIn(theme.surface.lower(), stylesheet(key).lower())
                self.files.save(self.home, chosen)
                self.assertEqual(self.files.load(self.home), chosen)
                self.assertEqual(self.files.next_slide(chosen).settings, replace(chosen, name=self.blue.name))

    def test_old_schema_loads_without_rewriting_and_invalid_themes_cannot_supply_styles(self):
        from themes454 import preset, stylesheet
        previous = replace(self.first, minutes=5, size=2, simple=True, blur=7)
        old = dict(v=1, **asdict(previous))
        old.pop('theme')
        self.config.write_text(json.dumps(old), encoding='utf8')
        before = self.config.read_bytes()
        self.assertEqual(self.files.load(self.home), previous)
        self.assertEqual(self.config.read_bytes(), before)
        for name in LEGACY:
            self.config.write_text(json.dumps(dict(old, theme=name)), encoding='utf8')
            raw = self.config.read_bytes()
            self.assertEqual(self.files.load(self.home), previous)
            self.assertEqual(self.config.read_bytes(), raw)
            with self.assertRaises(ValueError):
                self.files.save(self.home, replace(previous, theme=name))
        for key in ('', 'unknown', 'sky {color:red}', None, 0, [], {}):
            with self.subTest(key=key):
                self.config.write_text(json.dumps(dict(old, theme=key)), encoding='utf8')
                raw = self.config.read_bytes()
                self.assertEqual(self.files.load(self.home), self.default)
                with self.assertRaises(ValueError):
                    self.files.save(self.home, replace(previous, theme=key))
                self.assertEqual(self.config.read_bytes(), raw)
                with self.assertRaises(ValueError):
                    preset(previous, key)
                with self.assertRaises(ValueError):
                    stylesheet(key)


class ThemeWindow(local.Images):
    launch = local.Picker.launch
    wait_for = local.Picker.wait_for
    start = local.Picker.start
    dialog = local.Picker.dialog
    choose = local.Picker.choose
    banners = local.Picker.banners
    delayed_load = local.Picker.delayed_load

    def setUp(self):
        super().setUp()
        self.enterContext(patch('workspace35.HOME', self.home))
        self.enterContext(patch('Hasu.HOME', self.home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.home/'fake.dpapi'))
        self.addCleanup(clips.Playlist.check_callbacks, self, self.enterContext(patch('sys.excepthook')))
        self.rotation = replace(self.first, shuffle=True, minutes=5, size=4, mask=45, compact=True)
        self.global_style = self.app.styleSheet()

    def themes(self):
        d = self.dialog()
        self.assertEqual(tuple(d.themes), KEYS)
        return d

    def check_live(self, expected):
        from PySide6.QtCore import QRect
        from themes454 import THEMES, effective, stylesheet
        self.app.processEvents()
        w = self.w
        self.assertEqual(self.controller.settings, expected)
        self.assertEqual(self.files.load(self.home), expected)
        self.assertEqual(w.styleSheet(), stylesheet(expected.theme))
        self.assertEqual(self.app.styleSheet(), self.global_style)
        # The bottom margin exposes the root background.
        swatch = w.grab(QRect(0, w.height()-3, 3, 3)).toImage()
        self.assertEqual(swatch.pixelColor(1, 1).name(), THEMES[effective(expected.theme)].surface.lower())
        self.assertEqual(w.jp_caption.font().pixelSize(), 17+expected.size)
        self.assertEqual(w.nav_frame.layout().contentsMargins().top(), 9)
        self.assertTrue(all(b.window() is w for b in (w.loop_button, w.pause_each, w.ab_menu)))
        for banner in self.controller.banners:
            self.assertEqual(banner.effects, (expected.brightness, expected.mask, expected.blur))

    def test_each_theme_applies_once_and_only_saves_the_selected_color_mode(self):
        from themes454 import THEMES, preset
        self.files.save(self.home, self.rotation)
        self.start()
        d = self.themes()
        d.startup.setChecked(True)
        for key in KEYS[1:] + KEYS[:1]:
            with self.subTest(key=key), patch('appearance450.save', wraps=self.files.save) as save:
                d.themes[key].click()
                self.assertIn(THEMES[key].name, d.themes[key].text())
                self.assertEqual([k for k, b in d.themes.items() if b.isChecked()], [key])
                expected = preset(self.rotation, key)
                self.assertEqual(d.settings, replace(expected, startup=True))
                self.assertEqual(d.slide.settings, d.settings)
                self.assertEqual(self.controller.slide.settings, expected)
                self.assertEqual(d.preview.effects, (expected.brightness, expected.mask, expected.blur))
                self.assertEqual(d.preview.background.pixelColor(0, 0).name(), '#ff0000')
                self.check_live(expected)
                d.themes[key].click()
                save.assert_called_once_with(self.home, expected)
                self.banners('#ff0000')
        d.cancel_btn.click()
        self.assertIsNone(self.controller.dialog)
        self.assertTrue(self.controller.timer.isActive())
        self.check_live(preset(self.rotation, 'light'))

    def test_cancel_escape_and_close_keep_new_theme_and_resume_existing_timer(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        old = replace(self.rotation, theme='dark')
        self.files.save(self.home, old)
        self.start()
        for action in ('cancel', 'escape', 'close'):
            with self.subTest(action=action), patch('appearance450.save', wraps=self.files.save) as save:
                timer = self.controller.timer
                timer.start(15000)
                d = self.themes()
                self.assertFalse(timer.isActive())
                d.stop.click()
                d.themes['system'].click()
                d.themes['light'].click()
                expected = replace(old, theme='light')
                self.check_live(expected)
                original = self.config.read_bytes()
                save.reset_mock()
                if action == 'cancel':
                    d.cancel_btn.click()
                elif action == 'escape':
                    QTest.keyClick(d, Qt.Key_Escape)
                else:
                    d.reset.click()
                    self.assertEqual(d.settings, replace(self.default, size=4, mask=45, theme='light', compact=True))
                    d.close()
                save.assert_not_called()
                self.assertIsNone(self.controller.dialog)
                self.assertTrue(0 < timer.remainingTime() < 20000)
                self.assertEqual(self.config.read_bytes(), original)
                self.check_live(expected)
                self.banners('#ff0000')

    def test_save_failure_is_retryable_and_startup_rotation_keeps_manual_adjustments(self):
        from PySide6.QtCore import QSaveFile
        from themes454 import preset
        self.files.save(self.home, self.rotation)
        self.start()
        original = self.config.read_bytes()
        d = self.themes()
        d.startup.setChecked(True)
        with patch.object(QSaveFile, 'commit', return_value=False):
            d.themes['dark'].click()
        self.assertIn('失败', d.theme_note.text())
        self.assertTrue(d.themes['system'].isChecked() and d.startup.isChecked())
        self.assertEqual(d.settings, replace(self.rotation, startup=True))
        self.assertEqual(self.config.read_bytes(), original)
        self.check_live(self.rotation)
        d.themes['dark'].click()
        self.assertNotIn('失败', d.theme_note.text())
        saved = preset(self.rotation, 'dark')
        self.check_live(saved)
        original = self.config.read_bytes()
        expected = replace(saved, startup=True)
        self.assertEqual(d.settings, expected)
        with patch.object(QSaveFile, 'commit', return_value=False):
            d.apply_btn.click()
        self.assertTrue(d.isVisible() and d.apply_btn.isEnabled())
        self.assertIn('无法应用', d.message.text())
        self.assertEqual(self.config.read_bytes(), original)
        self.check_live(saved)
        d.apply_btn.click()
        self.check_live(expected)
        self.assertTrue(self.w.close())
        self.start()
        self.check_live(replace(expected, name=self.blue.name))
        self.banners('#0000ff')
        d = self.themes()
        self.assertTrue(d.themes['dark'].isChecked())
        d.reject()

    def test_background_reset_keeps_theme_images_lesson_grades_and_account_preferences(self):
        from profiles365 import LoginStore
        import review354
        account = LoginStore(self.home)
        self.assertTrue(account.save_method('phone'))
        old = replace(self.rotation, theme='dark', simple=True, blur=7, brightness=-10, font='serif')
        restored = replace(old, folder='', name='', shuffle=False, minutes=0)
        self.files.save(self.home, old)
        self.start()
        self.w.save_card(self.folder.name, '', 4, 8, 'ご飯を食べた。', '吃过饭了。', '笔记', b'')
        with closing(self.w.connect_cards()) as db:
            review354.grade_card(db, 1, 2, 1800000000)
            history = tuple(db.iterdump())
        paths = [*self.photos.iterdir(), *self.folder.iterdir(), account.method_path]
        originals = {path: path.read_bytes() for path in paths if path.is_file()}
        d = self.themes()
        d.reset.click()
        self.assertEqual(d.settings, restored)
        self.assertIsNone(d.slide)
        self.assertIsNone(d.preview.background)
        self.assertEqual(d.interval.currentData(), 0)
        self.assertFalse(d.startup.isChecked())
        self.check_live(old)
        self.banners('#ff0000')
        d.apply_btn.click()
        self.check_live(restored)
        self.assertFalse(self.controller.timer.isActive())
        self.banners()
        self.assertTrue(self.w.close())
        self.start()
        self.check_live(restored)
        self.banners()
        self.assertEqual({p: p.read_bytes() for p in originals}, originals)
        with closing(self.w.connect_cards()) as db:
            self.assertEqual(tuple(db.iterdump()), history)

    def test_reset_cancels_an_unfinished_image_and_discards_a_late_result(self):
        from themes454 import preset
        self.start()
        d = self.themes()
        d.themes['dark'].click()
        with self.delayed_load() as (started, slide):
            self.choose(d, self.photos, wait=False)
            self.wait_for(started.is_set)
            token = d.loader.task
            d.reset.click()
            self.assertTrue(token.is_set())
            self.assertEqual(d.settings, preset(self.default, 'dark'))
            d.themes['light'].click()
            d.loader.finished.emit(token, slide)
        self.assertIsNone(d.slide)
        self.assertIsNone(d.preview.background)
        self.check_live(preset(self.default, 'light'))
        d.apply_btn.click()
        self.check_live(preset(self.default, 'light'))
        self.banners()

    def test_instant_change_and_reset_are_local_to_the_current_library_and_window(self):
        from themes454 import preset, stylesheet
        other = self.home/'profiles365'/('a'*32)
        other.mkdir(parents=True)
        peer_settings = preset(self.default, 'dark')
        self.files.save(other, peer_settings)
        with (patch.object(self, 'home', other), patch('workspace35.HOME', other),
              patch('Hasu.HOME', other), patch('teaching_settings.settings_path', return_value=other/'fake.dpapi')):
            peer = self.launch()
        self.assertEqual(peer.study_home, other)
        self.files.save(self.home, preset(self.default, 'light'))
        self.start()
        d = self.themes()
        d.themes['system'].click()
        self.check_live(self.default)
        d.reset.click()
        d.apply_btn.click()
        self.check_live(self.default)
        self.assertEqual(peer.styleSheet(), stylesheet('dark'))
        self.assertEqual(peer.appearance.settings, peer_settings)
        self.assertEqual(self.files.load(other), peer_settings)

    def test_theme_can_be_saved_while_an_existing_background_is_unavailable(self):
        old = replace(self.rotation, name='missing.png')
        self.files.save(self.home, old)
        self.start()
        d = self.themes()
        self.assertFalse(d.apply_btn.isEnabled())
        d.themes['dark'].click()
        d.cancel_btn.click()
        expected = replace(old, theme='dark')
        self.assertEqual(self.files.load(self.home), expected)
        self.assertTrue(self.w.close())
        self.start()
        self.assertTrue(self.controller.failed)
        self.check_live(expected)
        self.banners()

    def test_invalid_or_stale_commands_do_not_change_the_library(self):
        self.start()
        with patch('appearance450.save') as save:
            self.assertFalse(self.controller.set_theme('invalid'))
            with patch.object(self.w, 'archiving', True):
                self.assertFalse(self.controller.set_theme('dark'))
            with patch.object(self.w, 'retired', True):
                self.assertFalse(self.controller.set_theme('light'))
            self.assertTrue(self.w.close())
            self.assertFalse(self.controller.set_theme('dark'))
            save.assert_not_called()
        self.assertFalse(self.config.exists())

    def test_qt_color_notifications_keep_system_preference_after_restart(self):
        from PySide6.QtCore import Qt
        from themes454 import THEMES, effective, is_dark, stylesheet
        self.files.save(self.home, replace(self.default, theme='light'))
        self.start()
        hints = self.app.styleHints()
        # The Windows plugin can exercise Qt's entire palette update in this
        # process. Headless plugins and high contrast may only report Unknown.
        native = self.app.platformName() == 'windows' and hints.colorScheme() != Qt.ColorScheme.Unknown

        def switch(scheme):
            if native:
                hints.setColorScheme(scheme)
                self.assertEqual(hints.colorScheme(), scheme)
            else:
                hints.colorSchemeChanged.emit(scheme)
            self.app.processEvents()

        try:
            switch(Qt.ColorScheme.Dark)
            self.check_live(replace(self.default, theme='light'))
            self.assertTrue(self.controller.set_theme('system'))
            self.check_live(self.default)
            saved = self.config.read_bytes()
            self.assertTrue(self.w.close())
            self.start()
            self.check_live(self.default)
            page = self.themes()
            self.choose(page, self.photos)
            page.startup.setChecked(True)
            changes = []
            self.controller.changed.connect(changes.append)
            for scheme in (Qt.ColorScheme.Light, Qt.ColorScheme.Dark, Qt.ColorScheme.Light):
                switch(scheme)
                mode = effective('system', scheme)
                self.assertEqual(self.controller.colors.mode, mode)
                self.assertEqual(self.w.styleSheet(), stylesheet(mode))
                self.assertEqual(is_dark(self.w.jp_caption), mode == 'dark')
                self.assertEqual(self.w.lines.palette().base().color().lightness() < 100, mode == 'dark')
                self.assertEqual(self.controller.settings.theme, 'system')
                self.assertTrue(page.themes['system'].isChecked() and page.startup.isChecked())
                self.assertEqual(page.slide.settings, replace(self.first, startup=True))
                self.assertIn(THEMES[mode].name, page.theme_note.text())
                self.assertEqual(self.config.read_bytes(), saved)
            self.assertEqual(changes[-2:], ['dark', 'light'])
        finally:
            if native:
                hints.setColorScheme(Qt.ColorScheme.Unknown)
                self.app.processEvents()

    def test_system_tracks_live_changes_but_manual_modes_and_closed_windows_ignore_them(self):
        from PySide6.QtCore import QObject, Qt, Signal
        from PySide6.QtGui import QGuiApplication
        from themes454 import effective, is_dark, stylesheet

        class Hints(QObject):
            colorSchemeChanged = Signal(object)
            scheme = Qt.ColorScheme.Unknown

            def colorScheme(self):
                return self.scheme

            def switch(self, scheme):
                self.scheme = scheme
                self.colorSchemeChanged.emit(scheme)

        hints = Hints()
        self.enterContext(patch.object(QGuiApplication, 'styleHints', return_value=hints))
        self.start()
        self.assertEqual(effective('system'), 'light')
        changes = []
        self.controller.changed.connect(changes.append)
        hints.switch(Qt.ColorScheme.Dark)
        self.app.processEvents()
        self.assertTrue(is_dark(self.w.jp_caption))
        self.assertEqual(self.w.styleSheet(), stylesheet('dark'))
        self.assertFalse(self.config.exists())
        hints.switch(Qt.ColorScheme.Dark)
        self.assertEqual(changes, ['dark'])
        self.assertTrue(self.controller.apply(None, replace(self.default, theme='light')))
        hints.switch(Qt.ColorScheme.Light)
        hints.switch(Qt.ColorScheme.Dark)
        self.assertFalse(is_dark(self.w.jp_caption))
        self.assertEqual(changes, ['dark', 'light'])
        self.assertTrue(self.controller.apply(None, self.default))
        self.assertTrue(is_dark(self.w))
        self.assertTrue(self.w.close())
        hints.switch(Qt.ColorScheme.Light)
        self.assertEqual(changes, ['dark', 'light', 'dark'])

    def test_dark_stats_dialog_keeps_semantic_heatmap_pairs_readable(self):
        from PySide6.QtGui import QPalette
        from stats_ui import StudyStats
        self.files.save(self.home, replace(self.default, theme='dark'))
        self.start()
        stats = StudyStats(self.w)
        stats.show()
        self.wait_for(lambda: bool(stats.heat.buttons))
        self.assertLess(stats.day.palette().color(QPalette.Base).lightness(), 100)
        self.assertGreater(stats.day.palette().color(QPalette.Text).lightness(), 170)
        blank = next(iter(stats.heat.buttons.values()))
        colors = blank.palette()
        self.assertGreater(abs(colors.color(QPalette.ButtonText).lightness()
                               - colors.color(QPalette.Button).lightness()), 110)
        stats.reject()

    def test_dark_controls_and_late_dialogs_remain_readable_then_restore_their_local_styles(self):
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QPalette
        from PySide6.QtWidgets import QDialog, QPlainTextEdit, QVBoxLayout
        from themes454 import is_dark
        self.files.save(self.home, replace(self.default, theme='light'))
        self.start()
        old = self.w.guide.styleSheet()
        self.assertTrue(self.controller.apply(None, replace(self.default, theme='dark')))
        d = QDialog(self.w)
        d.setAttribute(Qt.WA_DontShowOnScreen)
        box = QVBoxLayout(d)
        edit = QPlainTextEdit()
        edit.setStyleSheet('padding:6px;background:white;border:1px solid #c7c1f4')
        box.addWidget(edit)
        d.show()
        self.app.processEvents()
        self.assertTrue(is_dark(edit))
        for widget, foreground, background in (
            (d, QPalette.WindowText, QPalette.Window),
            (edit, QPalette.Text, QPalette.Base),
            (self.w.lines, QPalette.Text, QPalette.Base),
            (self.w.ocrline, QPalette.Text, QPalette.Base),
        ):
            colors = widget.palette()
            self.assertLess(colors.color(background).lightness(), 100)
            self.assertGreater(colors.color(foreground).lightness(), 170)
        self.assertNotIn('background:white', edit.styleSheet())
        self.assertTrue(self.controller.apply(None, replace(self.default, theme='light')))
        self.app.processEvents()
        self.assertEqual(self.w.guide.styleSheet(), old)
        self.assertIn('background:white', edit.styleSheet())
        self.assertFalse(is_dark(d))
        d.reject()
