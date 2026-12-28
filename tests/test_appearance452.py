"""Check the painted banner, preview isolation and unaffected media with synthetic images."""
from dataclasses import replace
import json
from unittest.mock import patch

import test_appearance450 as local
import test_playlist424 as clips


def stripes():
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage, QPainter
    image = QImage(480, 160, QImage.Format_ARGB32)
    image.fill(Qt.black)
    with QPainter(image) as painter:
        for x in range(0, image.width(), 8):
            painter.fillRect(x, 0, 4, image.height(), Qt.white)
    return image


def luminance(color):
    channels = (x/255 for x in color.getRgb()[:3])
    linear = (x/12.92 if x <= .04045 else ((x+.055)/1.055)**2.4 for x in channels)
    return sum(weight*x for weight, x in zip((.2126, .7152, .0722), linear))


def sample(image, fraction=.5):
    return image.pixelColor(int(image.width()*fraction), image.height()//2)


class Readability(local.Images):
    def setUp(self):
        super().setUp()
        from twilight import Landscape
        self.banner = Landscape(wide=True)
        self.banner.resize(480, 160)

    def render(self, image, **effects):
        self.banner.set_background(image, replace(self.first if image is not None else self.default, **effects))
        return self.banner.grab().toImage()

    def test_old_fixed_and_rotating_choices_and_new_effects_survive_loading(self):
        for settings in (self.default, self.second, replace(self.first, shuffle=True, minutes=5)):
            old = dict(v=1, folder=settings.folder, name=settings.name, shuffle=settings.shuffle,
                       startup=settings.startup, minutes=settings.minutes)
            self.config.write_text(json.dumps(old), encoding='utf8')
            self.assertEqual(self.files.load(self.home), settings)
            for brightness in (-50, 50):
                changed = replace(settings, brightness=brightness, mask=80, blur=20)
                self.files.save(self.home, changed)
                self.assertEqual(self.files.load(self.home), changed)
                if changed.folder:
                    self.assertEqual(self.files.load_slide(changed).settings, changed)
                    other = self.blue if settings.name == self.red.name else self.red
                    self.assertEqual(self.files.next_slide(changed).settings, replace(changed, name=other.name))

    def test_invalid_effects_are_rejected_before_replacing_the_original(self):
        self.files.save(self.home, self.first)
        before = self.config.read_bytes()
        for name, low, high in (('brightness', -50, 50), ('mask', 0, 80), ('blur', 0, 20)):
            for value in (low-1, high+1, True, 1.5, '1'):
                with self.subTest(name=name, value=value), self.assertRaises(ValueError):
                    self.files.save(self.home, replace(self.second, **{name: value}))
        self.assertEqual(self.config.read_bytes(), before)

    def test_brightest_local_image_keeps_the_title_and_smaller_text_readable(self):
        from PySide6.QtGui import QColor
        white = stripes()
        white.fill(QColor('white'))
        for size in ((480, 160), (1200, 180), (320, 220)):
            self.banner.resize(*size)
            rendered = self.render(white, brightness=50)
            for fraction in (.1, .25, .4, .6):
                background = luminance(sample(rendered, fraction))
                for color, minimum in (('#c7c5ff', 4.5), ('#f2edff', 4.5), ('white', 3)):
                    ratio = (luminance(QColor(color))+.05)/(background+.05)
                    self.assertGreaterEqual(ratio, minimum, (size, fraction, color))

    def test_brightness_and_mask_change_detail_on_dark_and_light_sources(self):
        from PySide6.QtGui import QColor
        image = stripes()
        for gray in ('#202020', '#dcdcdc'):
            image.fill(QColor(gray))
            darker, normal, brighter = [luminance(sample(self.render(image, brightness=n), .85))
                                        for n in (-50, 0, 50)]
            self.assertLess(darker, normal)
            self.assertLess(normal, brighter)
            self.assertLess(luminance(sample(self.render(image, mask=80), .85)), normal)
        self.assertLess(luminance(sample(self.render(None, mask=80), .85)),
                        luminance(sample(self.render(None), .85)))

    def test_blur_reduces_stripe_contrast_and_reset_is_lossless(self):
        def contrast(image):
            values = [image.pixelColor(x, image.height()//2).green()
                      for x in range(image.width()//8, image.width()//2)]
            return max(values)-min(values)

        source = stripes()
        before = source.copy()
        sharp = self.render(source)
        blurred = self.render(source, blur=20)
        self.assertGreater(contrast(sharp), 40)
        self.assertLess(contrast(blurred), contrast(sharp)/2)
        self.assertEqual(self.render(source), sharp)
        self.assertEqual(source, before)


class EffectsWindow(local.Images):
    launch = local.Picker.launch
    wait_for = local.Picker.wait_for
    start = local.Picker.start
    dialog = local.Picker.dialog
    choose = local.Picker.choose
    banners = local.Picker.banners

    def setUp(self):
        super().setUp()
        self.enterContext(patch('workspace35.HOME', self.home))
        self.enterContext(patch('Hasu.HOME', self.home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.home/'fake.dpapi'))
        self.addCleanup(clips.Playlist.check_callbacks, self, self.enterContext(patch('sys.excepthook')))
        self.assertTrue(stripes().save(str(self.red)))
        self.start()

    def sliders(self, d, brightness, mask, blur):
        self.assertEqual((d.brightness.value(), d.mask.value(), d.blur.value()), (brightness, mask, blur))

    def test_live_preview_is_cancelled_without_changing_the_banner_or_source(self):
        source = self.red.read_bytes()
        d = self.dialog()
        self.assertEqual(d.tabs.currentIndex(), 0)
        self.choose(d, self.photos)
        d.tabs.setCurrentIndex(1)
        self.app.processEvents()
        original = d.preview.grab().toImage()
        for control, low, high in ((d.brightness, -50, 50), (d.mask, 0, 80), (d.blur, 0, 20)):
            self.assertTrue(control.isVisible() and control.isEnabled() and control.accessibleName())
            self.assertEqual((control.minimum(), control.maximum()), (low, high))
            control.setValue(high)
            self.assertNotEqual(d.preview.grab().toImage(), original)
            self.banners()
            control.setValue(0)
            self.assertEqual(d.preview.grab().toImage(), original)
        d.mask.setValue(45)
        d.cancel_btn.click()
        self.assertFalse(self.config.exists())
        self.assertEqual(self.red.read_bytes(), source)
        self.banners()

    def test_switch_to_fixed_art_preserves_effects_until_explicit_reset_and_restart(self):
        d = self.dialog()
        self.choose(d, self.photos)
        d.interval.setCurrentIndex(d.interval.findData(5))
        d.tabs.setCurrentIndex(1)
        d.brightness.setValue(-22)
        d.mask.setValue(45)
        d.blur.setValue(12)
        d.tabs.setCurrentIndex(0)
        d.reset.click()
        self.sliders(d, -22, 45, 12)
        self.assertIsNone(d.preview.background)
        d.apply_btn.click()
        settings = replace(self.default, brightness=-22, mask=45, blur=12)
        self.assertEqual(self.files.load(self.home), settings)
        self.assertFalse(self.controller.timer.isActive())
        self.assertTrue(self.w.close())
        self.start()
        self.assertEqual(self.controller.settings, settings)
        self.assertTrue(all(b.effects == (-22, 45, 12) for b in self.controller.banners))
        d = self.dialog()
        d.tabs.setCurrentIndex(1)
        self.sliders(d, -22, 45, 12)
        d.reset_effects.click()
        self.sliders(d, 0, 0, 0)
        d.apply_btn.click()
        self.assertEqual(self.files.load(self.home), self.default)
        self.assertTrue(all(b.effects == (0, 0, 0) for b in self.controller.banners))

    def test_preview_timer_and_reset_keep_the_selected_picture_and_schedule_in_sync(self):
        d = self.dialog()
        self.choose(d, self.photos)
        d.interval.setCurrentIndex(d.interval.findData(1))
        d.tabs.setCurrentIndex(1)
        d.brightness.setValue(12)
        d.mask.setValue(30)
        d.blur.setValue(9)
        d.tabs.setCurrentIndex(0)
        d.next_btn.click()
        self.wait_for(lambda: not d.loader.busy)
        self.sliders(d, 12, 30, 9)
        d.apply_btn.click()
        settings = replace(self.second, minutes=1, brightness=12, mask=30, blur=9)
        self.assertEqual(self.files.load(self.home), settings)
        self.assertTrue(self.w.close())
        self.start()
        self.controller.advance()
        self.wait_for(lambda: not self.controller.loader.busy)
        expected = replace(settings, name=self.red.name)
        self.assertEqual(self.files.load(self.home), expected)
        self.assertTrue(all(b.effects == (12, 30, 9) for b in self.controller.banners))
        d = self.dialog()
        d.tabs.setCurrentIndex(1)
        d.reset_effects.click()
        d.apply_btn.click()
        self.assertEqual(self.files.load(self.home), replace(self.first, minutes=1))
        self.assertTrue(self.controller.timer.isActive())

    def apply_stripes(self):
        d = self.dialog()
        self.choose(d, self.photos)
        d.tabs.setCurrentIndex(1)
        d.brightness.setValue(-50)
        d.mask.setValue(80)
        d.blur.setValue(20)
        d.apply_btn.click()
        self.app.processEvents()
        self.assertIsNone(self.controller.dialog)
        self.assertTrue(all(b.effects == (-50, 80, 20) for b in self.controller.banners))

    def test_program_thumbnail_keeps_its_own_original_while_the_header_changes(self):
        from twilight import Landscape
        self.w.switch('library')
        shelf = self.w.shelf
        self.wait_for(lambda: not shelf.resize_delay.isActive() and shelf.cards.count()
                      and shelf.cards.itemAt(0).widget().isVisible())
        cover = shelf.cards.itemAt(0).widget().findChild(Landscape)
        self.assertFalse(cover.wide)
        shelf.views['synthetic'] = [cover]
        shelf.thumbnail(shelf.serial, 'synthetic', stripes())
        image = cover.grab().toImage()
        original = shelf.hero.grab().toImage()
        self.apply_stripes()
        self.assertNotEqual(shelf.hero.grab().toImage(), original)
        self.assertEqual(cover.grab().toImage(), image)
        self.assertEqual(cover.photo, stripes())
        self.assertIsNone(cover.background)

    def test_studio_video_captions_and_review_frame_are_untouched(self):
        from PySide6.QtCore import QRectF, Qt
        from PySide6.QtGui import QImage, QPainter
        from PySide6.QtMultimedia import QVideoFrame
        w, v = self.w, self.w.video
        w.shelf.continue_top()
        self.wait_for(lambda: w.player.duration() > 0)
        w.player.pause()
        w.lines.setCurrentRow(1)
        w.stack.setCurrentWidget(v)
        w.subtitle_mode.setCurrentIndex(0)
        w.captions()
        review = w.collection.video.videoSink()
        for sink in (v.videoSink(), review):
            sink.setVideoFrame(QVideoFrame(stripes()))
        self.app.processEvents()

        def capture():
            original = v.videoSink().videoFrame().toImage()
            frame = review.videoFrame().toImage()
            self.assertFalse(original.isNull() or frame.isNull())
            # Render the video rectangle alone, excluding variable letterboxing.
            output = QImage(original.size(), QImage.Format_RGBA8888)
            output.fill(Qt.black)
            with QPainter(output) as painter:
                v.scene().render(painter, QRectF(output.rect()), v.item.sceneBoundingRect(), Qt.IgnoreAspectRatio)
            row = [output.pixelColor(x, output.height()//2).green()
                   for x in range(output.width()//4, 3*output.width()//4)]
            self.assertGreater(max(row)-min(row), 220)
            captions = []
            for label in (w.jp_caption, w.zh_caption):
                self.assertTrue(label.text() and label.isVisible())
                captions.append((label.text(), label.grab().toImage()))
            return original, frame, captions

        before = capture()
        self.apply_stripes()
        self.assertEqual(capture(), before)
