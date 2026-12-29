"""Background rotation uses synthetic files and the real Qt event loop."""
from contextlib import contextmanager
from dataclasses import replace
import json
from threading import Event, current_thread
from unittest.mock import patch

import test_appearance450 as local
import test_playlist424 as clips


MINUTES = (0, 1, 5, 10, 15, 30, 60)


class Rotation(local.Images):
    def test_legacy_selection_stays_fixed_and_all_supported_options_round_trip(self):
        old = dict(v=1, folder=str(self.photos), name=self.red.name)
        raw = json.dumps(old).encode()
        self.config.write_bytes(raw)
        self.assertEqual(self.files.load(self.home), self.first)
        self.assertEqual(self.config.read_bytes(), raw)
        for minutes in MINUTES:
            settings = replace(self.second, startup=True, shuffle=True, minutes=minutes)
            self.files.save(self.home, settings)
            self.assertEqual(self.files.load(self.home), settings)
            self.assertEqual(self.files.load_slide(settings).settings, settings)
        for change in (dict(minutes=2), dict(minutes=True), dict(minutes=5.0),
                       dict(startup=1), dict(shuffle='false')):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.files.save(self.home, replace(self.first, **change))
        self.assertEqual(self.files.load(self.home), settings)

    def test_order_wraps_skips_damage_and_advances_past_a_missing_name(self):
        green = local.picture(self.photos/'c.png', 'green')
        (self.photos/'ab.jpg').write_bytes(b'bad image')
        settings = replace(self.first, startup=True, minutes=5)
        for expected in (self.blue.name, green.name, self.red.name):
            slide = self.files.next_slide(settings)
            self.assertEqual(slide.settings, replace(settings, name=expected))
            self.assertTrue(self.files.valid(slide))
            settings = slide.settings
        missing = replace(self.first, name='bb.png')
        self.assertEqual(self.files.next_slide(missing).settings.name, green.name)
        self.assertFalse(self.config.exists())

    def test_shuffle_uses_a_new_candidate_before_current_even_if_others_are_broken(self):
        green = local.picture(self.photos/'c.png', 'green')
        settings = replace(self.first, shuffle=True)
        with patch('appearance450.random.shuffle', side_effect=lambda names: names.reverse()) as shuffle:
            self.assertEqual(self.files.next_slide(settings).settings.name, green.name)
            shuffle.assert_called_once()
        green.write_bytes(b'broken')
        self.assertEqual(self.files.next_slide(settings).settings, replace(self.second, shuffle=True))
        self.blue.write_bytes(b'broken')
        self.assertEqual(self.files.next_slide(settings).settings, settings)

    def test_one_image_offers_no_change_and_empty_or_cancelled_requests_never_rotate(self):
        alone = self.home/'one'
        alone.mkdir()
        single = local.picture(alone/'only.png', 'red')
        for shuffle in (False, True):
            settings = self.files.Settings(str(alone), single.name, shuffle, True, 1)
            self.assertEqual(self.files.next_slide(settings).settings, settings)
        single.write_bytes(b'broken')
        with self.assertRaises((OSError, ValueError)):
            self.files.next_slide(settings)
        stop = Event()
        stop.set()
        self.assertIsNone(self.files.next_slide(self.first, cancel=stop))


class RotationWindow(local.Images):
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

    def rotate(self, **options):
        self.files.save(self.home, replace(self.first, **options))
        self.start()
        return self.controller

    def test_preview_and_order_controls_apply_together_without_advancing_immediately(self):
        self.start()
        d = self.dialog()
        self.choose(d, self.photos)
        self.assertEqual([d.order.itemData(i) for i in range(d.order.count())], [False, True])
        self.assertEqual(tuple(d.interval.itemData(i) for i in range(d.interval.count())), MINUTES)
        d.order.setCurrentIndex(1)
        d.startup.setChecked(True)
        d.interval.setCurrentIndex(d.interval.findData(5))
        d.next_btn.click()
        self.wait_for(lambda: not d.loader.busy)
        self.assertEqual(d.slide.settings.name, self.blue.name)
        self.assertEqual((d.order.currentData(), d.startup.isChecked(), d.interval.currentData()),
                         (True, True, 5))
        self.assertFalse(self.config.exists())
        self.banners()
        d.apply_btn.click()
        settings = replace(self.second, startup=True, shuffle=True, minutes=5)
        self.assertEqual(self.files.load(self.home), settings)
        self.assertEqual(self.controller.settings, settings)
        self.banners('#0000ff')
        self.assertTrue(self.controller.timer.isActive())

    def test_startup_only_advances_once_per_launch_and_persists_actual_image(self):
        with patch('appearance450.next_slide', wraps=self.files.next_slide) as next_slide:
            c = self.rotate(startup=True)
            self.banners('#0000ff')
            self.assertEqual(self.files.load(self.home), replace(self.second, startup=True))
            self.assertFalse(c.timer.isActive())
            c.advance()
            self.app.processEvents()
            self.assertEqual(next_slide.call_count, 1)
            self.assertTrue(self.w.close())
            self.start()
            self.assertEqual(next_slide.call_count, 2)
            self.assertEqual(self.files.load(self.home), replace(self.first, startup=True))
            self.banners('#ff0000')

    def test_startup_save_failure_reloads_the_last_committed_picture_without_advancing_again(self):
        settings = replace(self.first, startup=True, minutes=1)
        self.files.save(self.home, settings)
        previous = self.config.read_bytes()
        with patch('appearance450.save', side_effect=OSError('write failed')) as save:
            self.start()
            save.assert_called_once()
        self.assertEqual(self.config.read_bytes(), previous)
        self.assertEqual(self.controller.settings, settings)
        self.assertTrue(self.controller.timer.isActive())
        self.assertFalse(self.controller.failed)
        self.banners('#ff0000')

    def test_appearance_page_pauses_and_cancel_resumes_remaining_time_then_stop_persists(self):
        c = self.rotate(startup=True, minutes=1)
        self.assertTrue(c.timer.isSingleShot() and c.timer.isActive())
        c.timer.start(10000)
        d = self.dialog()
        self.assertFalse(c.timer.isActive())
        d.stop.click()
        self.assertFalse(d.startup.isChecked())
        self.assertEqual(d.interval.currentData(), 0)
        with patch('appearance450.next_slide') as rotate:
            c.advance()
            d.cancel_btn.click()
            rotate.assert_not_called()
        self.assertTrue(0 < c.timer.remainingTime() < 15000)
        self.assertEqual(self.files.load(self.home), replace(self.second, startup=True, minutes=1))
        d = self.dialog()
        self.assertTrue(d.startup.isChecked())
        self.assertEqual(d.interval.currentData(), 1)
        d.stop.click()
        d.apply_btn.click()
        self.assertFalse(c.timer.isActive())
        c.timer.timeout.emit()
        self.app.processEvents()
        self.assertFalse(c.loader.busy or c.timer.isActive())
        self.assertEqual(self.files.load(self.home), self.second)
        self.banners('#0000ff')
        self.assertTrue(self.w.close())
        self.start()
        self.assertFalse(self.controller.timer.isActive())
        self.banners('#0000ff')

    def test_saving_a_theme_does_not_commit_pending_rotation_or_restart_its_timer(self):
        c = self.rotate(minutes=1)
        c.timer.start(10000)
        d = self.dialog()
        d.next_btn.click()
        self.wait_for(lambda: not d.loader.busy)
        d.interval.setCurrentIndex(d.interval.findData(5))
        d.startup.click()
        d.themes['dark'].click()
        self.assertEqual(d.slide.settings, replace(self.second, theme='dark', minutes=5, startup=True))
        saved = replace(self.first, theme='dark', minutes=1)
        self.assertEqual(self.files.load(self.home), saved)
        self.assertEqual(c.slide.settings, saved)
        self.assertFalse(c.timer.isActive())
        d.cancel_btn.click()
        self.assertTrue(0 < c.timer.remainingTime() < 15000)
        self.assertEqual(c.settings, saved)
        self.banners('#ff0000')

    def test_resources_and_appearance_keep_their_own_expansion_and_pending_rotation(self):
        c = self.rotate(minutes=1)
        c.timer.start(10000)
        page = self.w.account_page
        d = self.dialog()
        d.interval.setCurrentIndex(d.interval.findData(5))
        for _ in range(3):
            page.downloads_btn.click()
            self.app.processEvents()
            self.assertIs(c.dialog, d)
            self.assertFalse(c.timer.isActive())
            self.assertEqual(d.settings.minutes, 5)
            self.assertEqual(self.files.load(self.home).minutes, 1)
        d.cancel_btn.click()
        self.assertTrue(page.downloads_btn.isChecked())
        self.assertFalse(self.w.appearance_btn.isChecked())
        self.assertTrue(0 < c.timer.remainingTime() < 15000)
        self.w.appearance_btn.click()
        self.assertEqual(c.dialog.settings.minutes, 1)
        c.dialog.interval.setCurrentIndex(c.dialog.interval.findData(5))
        c.dialog.apply_btn.click()
        self.assertTrue(page.downloads_btn.isChecked())
        self.assertFalse(self.w.appearance_btn.isChecked())
        self.assertIsNone(c.dialog)
        self.assertGreater(c.timer.remainingTime(), 240000)
        self.assertEqual(self.files.load(self.home).minutes, 5)

    def test_real_timeout_does_not_pause_seek_switch_or_replace_the_studio_draft(self):
        c = self.rotate(minutes=1)
        w = self.w
        w.shelf.continue_top()
        self.wait_for(lambda: w.player.duration() > 0)
        w.seek(700)
        w.context_dialog.set_question('未发出的问题')
        w.edit.setFocus()
        w.edit.setText('まだ保存していない。')
        w.edit.setCursorPosition(3)
        w.player.play()
        self.wait_for(lambda: w.player.isPlaying() and w.player.position() > 700)
        selected = w.lines.currentRow()
        source = w.player.source()
        before = w.player.position()
        states = []
        w.player.playbackStateChanged.connect(states.append)
        with patch('appearance450.next_slide', wraps=self.files.next_slide) as next_slide:
            c.timer.start(60)
            self.wait_for(lambda: c.settings.name == self.blue.name and w.player.position() > before)
            self.assertEqual(next_slide.call_count, 1)
        self.assertTrue(c.timer.isActive())
        self.assertEqual(c.timer.interval(), 60000)
        self.assertEqual(self.files.load(self.home), replace(self.second, minutes=1))
        self.assertFalse(states)
        self.assertTrue(w.player.isPlaying())
        self.assertEqual((w.player.source(), w.lines.currentRow()), (source, selected))
        self.assertEqual((w.edit.text(), w.edit.cursorPosition()), ('まだ保存していない。', 3))
        self.assertEqual(w.context_dialog.question.toPlainText(), '未发出的问题')
        self.banners('#0000ff')
        w.player.pause()

    def test_failed_save_keeps_previous_slide_and_all_damaged_images_stop_the_timer(self):
        c = self.rotate(minutes=1)
        previous = self.config.read_bytes()
        with patch('appearance450.save', side_effect=OSError('write failed')) as save:
            c.advance()
            self.wait_for(lambda: not c.loader.busy)
            save.assert_called_once()
        self.assertEqual(self.config.read_bytes(), previous)
        self.assertTrue(c.timer.isActive())
        self.banners('#ff0000')
        self.blue.write_bytes(b'broken')
        c.advance()
        self.wait_for(lambda: not c.loader.busy)
        self.banners('#ff0000')
        self.red.write_bytes(b'broken')
        c.advance()
        self.wait_for(lambda: not c.loader.busy)
        self.assertTrue(c.failed)
        self.assertFalse(c.timer.isActive())
        self.assertEqual(self.config.read_bytes(), previous)
        self.banners()

    @contextmanager
    def pending(self, c):
        result = self.files.next_slide(c.settings)
        workers = []
        started, release = Event(), Event()

        def delayed(settings, cancel=None):
            workers.append(current_thread())
            started.set()
            release.wait(10)
            return result

        with patch('appearance450.next_slide', side_effect=delayed):
            c.advance()
            try:
                self.wait_for(started.is_set)
                self.assertFalse(c.timer.isActive())
                yield c.loader.task, result
            finally:
                release.set()
                self.wait_for(lambda: not any(t.is_alive() for t in workers))
                self.app.processEvents()
        self.assertEqual(len(workers), 1)

    def test_stop_in_page_discards_in_flight_rotation_even_if_the_result_was_queued(self):
        c = self.rotate(minutes=1)
        with self.pending(c) as (token, result):
            c.advance()
            d = self.dialog()
            self.assertTrue(token.is_set())
            d.stop.click()
            d.apply_btn.click()
            c.loader.finished.emit(token, result)
        self.assertFalse(c.timer.isActive())
        self.assertEqual(self.files.load(self.home), self.first)
        self.banners('#ff0000')

    def test_shutdown_ignores_queued_results_and_late_timer_callbacks(self):
        c = self.rotate(minutes=1)
        previous = self.config.read_bytes()
        with self.pending(c) as (token, result):
            self.assertTrue(self.w.close())
            self.assertTrue(token.is_set())
            c.loader.finished.emit(token, result)
            c.advance()
        self.assertFalse(c.timer.isActive() or c.loader.busy)
        self.assertEqual(self.config.read_bytes(), previous)
        self.banners('#ff0000')

    def test_library_switch_rejects_in_flight_result_and_blocks_new_requests(self):
        c = self.rotate(minutes=1)
        other = self.home/'other'
        other.mkdir()
        previous = self.config.read_bytes()
        with self.pending(c) as (token, result):
            with patch.object(self.w, 'study_home', other):
                c.loader.finished.emit(token, result)
                self.wait_for(lambda: not c.loader.busy)
                c.advance()
                self.assertFalse(c.loader.busy or c.timer.isActive())
        self.assertEqual(self.config.read_bytes(), previous)
        self.assertFalse((other/self.files.FILE).exists())
        self.banners('#ff0000')
