"""Theme previews, window-local styling and reset in disposable study libraries."""
from contextlib import closing
from dataclasses import asdict, replace
import json
from unittest.mock import patch

import test_appearance450 as local
import test_playlist424 as clips


KEYS = ('rainbow', 'sakura', 'sky', 'lotus', 'star', 'midnight')


class Presets(local.Images):
    def test_every_preset_is_stable_and_keeps_only_the_photo_and_rotation_options(self):
        import design
        from themes454 import THEMES, preset, stylesheet
        self.assertEqual(tuple(THEMES), KEYS)
        self.assertEqual(stylesheet('rainbow'), design.STYLE)
        source = replace(self.first, shuffle=True, startup=True, minutes=15)
        custom = replace(source, brightness=32, mask=47, blur=11, font='serif',
                         size=4, compact=True, simple=True, theme='sky')
        self.assertEqual(preset(custom, 'rainbow'), source)
        self.assertEqual(len({stylesheet(key) for key in KEYS}), len(KEYS))
        for key, theme in THEMES.items():
            with self.subTest(theme=key):
                chosen = preset(custom, key)
                self.assertEqual(chosen.theme, key)
                self.assertEqual(chosen, replace(preset(self.default, key), folder=source.folder,
                                                name=source.name, shuffle=True, startup=True, minutes=15))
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
        for key in ('', 'unknown', 'sky {color:red}', None, 0):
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
        self.assertEqual(d.tabs.tabText(3), '主题')
        d.tabs.setCurrentIndex(3)
        self.assertEqual(tuple(d.themes), KEYS)
        return d

    def check_live(self, expected):
        from PySide6.QtCore import QRect
        from themes454 import THEMES, stylesheet
        self.app.processEvents()
        w = self.w
        self.assertEqual(self.controller.settings, expected)
        self.assertEqual(self.files.load(self.home), expected)
        self.assertEqual(w.styleSheet(), stylesheet(expected.theme))
        self.assertEqual(self.app.styleSheet(), self.global_style)
        # The bottom margin exposes the root background even with the compact layout.
        swatch = w.grab(QRect(0, w.height()-3, 3, 3)).toImage()
        self.assertEqual(swatch.pixelColor(1, 1).name(), THEMES[expected.theme].surface.lower())
        self.assertEqual(w.jp_caption.font().pixelSize(), 17+expected.size)
        self.assertEqual(w.nav_frame.layout().contentsMargins().top(), 4 if expected.compact else 9)
        self.assertEqual(w.simple_controls, expected.simple)
        for banner in self.controller.banners:
            self.assertEqual(banner.effects, (expected.brightness, expected.mask, expected.blur))

    def test_each_theme_previews_locally_then_applies_once_to_the_actual_window(self):
        from themes454 import THEMES, preset
        self.files.save(self.home, self.rotation)
        self.start()
        before = self.rotation
        for key in KEYS[1:] + KEYS[:1]:
            with self.subTest(key=key), patch('appearance450.save', wraps=self.files.save) as save:
                d = self.themes()
                d.themes[key].click()
                self.assertIn(THEMES[key].name, d.themes[key].text())
                self.assertEqual([k for k, b in d.themes.items() if b.isChecked()], [key])
                expected = preset(before, key)
                self.assertEqual(d.settings, expected)
                self.assertEqual(d.slide.settings, expected)
                self.assertEqual(d.preview.effects, (expected.brightness, expected.mask, expected.blur))
                self.assertEqual(d.preview.background.pixelColor(0, 0).name(), '#ff0000')
                self.check_live(before)
                save.assert_not_called()
                d.apply_btn.click()
                save.assert_called_once_with(self.home, expected)
                self.assertIsNone(self.controller.dialog)
                self.assertTrue(self.controller.timer.isActive())
                self.check_live(expected)
                self.banners('#ff0000')
                before = expected

    def test_rapid_preview_cancel_escape_and_close_preserve_custom_values_and_timer(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        old = replace(self.rotation, theme='star')
        self.files.save(self.home, old)
        original = self.config.read_bytes()
        self.start()
        for action in ('cancel', 'escape', 'close'):
            with self.subTest(action=action), patch('appearance450.save') as save:
                timer = self.controller.timer
                timer.start(15000)
                d = self.themes()
                self.assertFalse(timer.isActive())
                d.themes['lotus'].click()
                d.themes['sky'].click()
                if action == 'cancel':
                    d.cancel_btn.click()
                elif action == 'escape':
                    QTest.keyClick(d, Qt.Key_Escape)
                else:
                    d.defaults.click()
                    self.assertEqual(d.settings, self.default)
                    d.close()
                save.assert_not_called()
                self.assertIsNone(self.controller.dialog)
                self.assertTrue(0 < timer.remainingTime() < 20000)
                self.assertEqual(self.config.read_bytes(), original)
                self.check_live(old)
                self.banners('#ff0000')

    def test_save_failure_is_retryable_and_startup_rotation_keeps_manual_adjustments(self):
        from PySide6.QtCore import QSaveFile
        from themes454 import preset
        self.files.save(self.home, self.rotation)
        self.start()
        original = self.config.read_bytes()
        d = self.themes()
        d.themes['midnight'].click()
        d.startup.setChecked(True)
        d.mask.setValue(63)
        expected = replace(preset(self.rotation, 'midnight'), startup=True, mask=63)
        self.assertEqual(d.settings, expected)
        self.assertIn('自定义', d.theme_note.text())
        with patch.object(QSaveFile, 'commit', return_value=False):
            d.apply_btn.click()
        self.assertTrue(d.isVisible() and d.apply_btn.isEnabled())
        self.assertIn('无法应用', d.message.text())
        self.assertEqual(self.config.read_bytes(), original)
        self.check_live(self.rotation)
        d.apply_btn.click()
        self.check_live(expected)
        self.assertTrue(self.w.close())
        self.start()
        self.check_live(replace(expected, name=self.blue.name))
        self.banners('#0000ff')
        d = self.themes()
        self.assertTrue(d.themes['midnight'].isChecked())
        self.assertIn('自定义', d.theme_note.text())
        d.reject()

    def test_full_reset_keeps_original_images_lesson_grades_and_account_preferences(self):
        from profiles365 import LoginStore
        import review354
        account = LoginStore(self.home)
        self.assertTrue(account.save_method('phone'))
        old = replace(self.rotation, theme='sakura', simple=True, blur=7)
        self.files.save(self.home, old)
        self.start()
        self.w.save_card(self.folder.name, '', 4, 8, 'ご飯を食べた。', '吃过饭了。', '笔记', b'')
        with closing(self.w.connect_cards()) as db:
            review354.grade_card(db, 1, 2, 1800000000)
            history = tuple(db.iterdump())
        paths = [*self.photos.iterdir(), *self.folder.iterdir(), account.method_path]
        originals = {path: path.read_bytes() for path in paths if path.is_file()}
        d = self.themes()
        d.defaults.click()
        self.assertEqual(d.settings, self.default)
        self.assertIsNone(d.slide)
        self.assertIsNone(d.preview.background)
        self.assertEqual(d.interval.currentData(), 0)
        self.assertFalse(d.startup.isChecked())
        self.check_live(old)
        self.banners('#ff0000')
        d.apply_btn.click()
        self.check_live(self.default)
        self.assertFalse(self.controller.timer.isActive())
        self.banners()
        self.assertTrue(self.w.close())
        self.start()
        self.check_live(self.default)
        self.banners()
        self.assertEqual({p: p.read_bytes() for p in originals}, originals)
        with closing(self.w.connect_cards()) as db:
            self.assertEqual(tuple(db.iterdump()), history)

    def test_reset_cancels_an_unfinished_image_and_discards_a_late_result(self):
        from themes454 import preset
        self.start()
        d = self.themes()
        d.themes['star'].click()
        with self.delayed_load() as (started, slide):
            self.choose(d, self.photos, wait=False)
            self.wait_for(started.is_set)
            token = d.loader.task
            d.defaults.click()
            self.assertTrue(token.is_set())
            self.assertEqual(d.settings, self.default)
            d.themes['sky'].click()
            d.loader.finished.emit(token, slide)
        self.assertIsNone(d.slide)
        self.assertIsNone(d.preview.background)
        self.assertFalse(self.config.exists())
        d.apply_btn.click()
        self.check_live(preset(self.default, 'sky'))
        self.banners()

    def test_reset_is_local_to_the_current_library_and_window(self):
        from themes454 import preset, stylesheet
        other = self.home/'profiles365'/('a'*32)
        other.mkdir(parents=True)
        peer_settings = preset(self.default, 'star')
        self.files.save(other, peer_settings)
        with (patch.object(self, 'home', other), patch('workspace35.HOME', other),
              patch('Hasu.HOME', other), patch('teaching_settings.settings_path', return_value=other/'fake.dpapi')):
            peer = self.launch()
        self.assertEqual(peer.study_home, other)
        self.files.save(self.home, preset(self.default, 'lotus'))
        self.start()
        d = self.themes()
        d.defaults.click()
        d.apply_btn.click()
        self.check_live(self.default)
        self.assertEqual(peer.styleSheet(), stylesheet('star'))
        self.assertEqual(peer.appearance.settings, peer_settings)
        self.assertEqual(self.files.load(other), peer_settings)
