"""Temporary libraries, muted Qt players and a controllable sleep deadline."""
from contextlib import closing, contextmanager
import sqlite3
import sys
from threading import Event, current_thread
import unittest
from unittest.mock import Mock, patch

import test_library as library
import test_playlist424 as clips
import test_profiles365 as profiles
import playlist424 as playlist
import review354 as review
import today


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class Deadline(unittest.TestCase):
    def test_cancel_rearm_and_reset_inside_expiry_do_not_lose_a_new_deadline(self):
        from PySide6.QtWidgets import QApplication
        from playlist425 import SleepTimer
        app = QApplication.instance() or QApplication([])
        timer = SleepTimer(app)
        self.addCleanup(timer.deleteLater)
        self.addCleanup(timer.cancel)
        expiries = []

        def expired():
            expiries.append(timer.remaining())
            if len(expiries) == 1:
                timer.arm(500)

        timer.expired.connect(expired)
        with patch('playlist425.time') as clock:
            clock.monotonic.return_value = 1
            timer.arm(300)
            timer.cancel()
            clock.monotonic.return_value = 2
            self.assertFalse(timer.check())
            timer.arm(250)
            timer.arm(1000)
            clock.monotonic.return_value = 2.5
            self.assertFalse(timer.check())
            self.assertEqual(timer.remaining(), 500)
            clock.monotonic.return_value = 3
            self.assertTrue(timer.check())
            self.assertEqual(expiries, [None])
            self.assertEqual(timer.remaining(), 500)
            clock.monotonic.return_value = 4
            self.assertTrue(timer.check())
            self.assertFalse(timer.check())
            self.assertEqual(expiries, [None, None])


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class Background(library.Fixtures):
    launch = profiles.Handoff.launch
    enter = profiles.Handoff.enter
    follow_switch = profiles.Handoff.follow_switch
    wait_for = library.Interface.wait_for
    wait_seconds = clips.Playlist.wait_seconds
    check_callbacks = clips.Playlist.check_callbacks
    dismiss = clips.Playlist.dismiss
    queue = clips.Playlist.queue
    playing = clips.Playlist.playing

    def setUp(self):
        super().setUp()
        from Hasu import QApplication
        self.app = QApplication.instance() or QApplication([])
        self.enterContext(patch('workspace35.HOME', self.home))
        self.enterContext(patch('Hasu.HOME', self.home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.home/'fake.dpapi'))
        self.enterContext(patch('profiles365.protect', side_effect=profiles.fake_protect))
        self.enterContext(patch('auth365.HTTPSConnection', side_effect=AssertionError('offline test')))
        self.service = Mock(spec=profiles.AuthService, host=profiles.HOST)
        self.service.logout.return_value = None
        self.enterContext(patch.object(profiles.AuthService, 'load', return_value=self.service))
        self.addCleanup(self.check_callbacks, self.enterContext(patch('sys.excepthook')))
        self.w = w = self.launch()
        self.addCleanup(self.dismiss)
        w.audio.setMuted(True)
        self.page = w.account_page
        self.assertEqual(w.study_home, self.home)
        self.a = self.add('秘密の台詞。', 21, 64000)
        self.b = self.add('次の台詞。', 42, 8000)
        w.open_entry(library.scan(self.home)[0][0])
        self.wait_for(lambda: w.player.duration() > 0)
        w.seek(1100)
        self.visit('review')
        self.p = w.collection
        self.assertFalse(w.playlist_bar.isVisible())

    def add(self, text, marker, frames):
        audio = clips.wav((marker, frames))
        self.assertTrue(self.w.save_card(self.folder.name, '', 0, frames/16000, text, '', '', audio))
        with closing(self.w.connect_cards()) as db:
            return db.execute('SELECT max(id) FROM cards').fetchone()[0]

    def visit(self, page):
        previous = self.w.current_page()
        self.w.nav[page].click()
        if page == 'account':
            self.assertTrue(self.w.account_page.menu.isVisible())
            self.assertEqual(self.w.current_page(), previous)
            self.w.account_page.overview_btn.trigger()
        self.app.processEvents()
        self.assertEqual(self.w.current_page(), page)

    def background(self, d):
        self.assertTrue(d.background_button.isEnabled())
        d.background_button.click()
        self.assertTrue(d.background and not d.isVisible())
        self.assertTrue(self.w.playlist_bar.isVisible())

    def start(self):
        d = self.queue(self.a, self.b)
        d.start_timer.click()
        d.toggle.click()
        self.playing(d, self.a, '收藏存档', 21)
        self.background(d)
        self.assertIsNotNone(d.sleep.remaining())
        return d

    def stopped(self, d):
        self.assertFalse(d.background or self.w.playlist_bar.isVisible())
        self.assertFalse(d.player.isPlaying() or d.paused or d.loading or d.waiting)
        self.assertIsNone(d.sleep.remaining())

    def snapshot(self):
        with closing(self.w.connect_cards()) as db:
            cards = db.execute('SELECT id,days,due FROM cards ORDER BY id').fetchall()
            self.assertFalse(review.log_exists(db))
            hard = review.hard_cards(db)
        if (self.home/today.FILE).is_file():
            with closing(sqlite3.connect(self.home/today.FILE)) as db:
                if db.execute("SELECT 1 FROM sqlite_master WHERE name='listening423'").fetchone():
                    self.assertEqual(db.execute('SELECT count(*) FROM listening423').fetchone()[0], 0)
        info = library.read(self.folder/'course35.json', {})
        return ([tuple(row) for row in cards], hard, self.w.lines.currentRow(), self.w.player.position(),
                info['row'], info['position'], info['learned'])

    def test_bar_pause_resume_reopen_across_pages_preserves_studio_and_scores(self):
        before = self.snapshot()
        d = self.start()
        bar = self.w.playlist_bar
        self.assertIn('1/2', bar.open_button.text())
        self.assertIn('定时', bar.open_button.text())
        self.assertNotIn('秘密', bar.open_button.text() + bar.open_button.toolTip())
        self.visit('home')
        self.wait_for(lambda: d.player.position() >= 100)
        bar.toggle.click()
        self.wait_for(lambda: d.paused and not d.player.isPlaying())
        point = d.player.position()
        for page in ('library', 'search', 'studio'):
            self.visit(page)
            self.assertTrue(d.background and bar.isVisible())
        self.assertEqual(d.player.position(), point)
        self.assertEqual(self.snapshot(), before)
        bar.open_button.click()
        self.assertTrue(d.isVisible() and not d.background and d.paused)
        self.assertEqual(d.player.position(), point)
        self.assertFalse(bar.isVisible())
        self.assertFalse(d.add_current.isEnabled() or d.add_results.isEnabled())
        self.background(d)
        bar.toggle.click()
        self.wait_for(lambda: d.player.isPlaying() and d.player.position() > point)
        self.visit('review')
        self.p.choose_mode(0)
        self.p.playlist_button.click()
        self.assertIs(self.w.playlist_dialog, d)
        self.assertTrue(d.isVisible() and not d.background and d.player.isPlaying())
        self.assertTrue(d.add_results.isEnabled())
        self.assertGreater(d.player.position(), point)
        d.reject()
        self.stopped(d)
        self.assertEqual(len(d.tracks), 2)
        self.assertEqual(self.snapshot(), before)

    def test_program_filter_keeps_deadline_and_bar_space_only_pauses_background(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        w = self.w
        w.save_card('4'*20, '', 0, 4, '別の番組。', '', '', clips.wav((84, 64000)))
        third = self.p.db.execute('SELECT max(id) FROM cards').fetchone()[0]
        d = self.queue(self.a, third)
        d.minutes.setValue(3)
        d.start_timer.click()
        remaining = d.sleep.remaining()
        d.program.setCurrentIndex(d.program.findData(d.items[1].program))
        self.assertEqual([item.id for item in d.items], [third])
        self.assertTrue(0 < d.sleep.remaining() <= remaining)
        d.toggle.click()
        self.playing(d, third, '收藏存档', 84)
        self.background(d)
        self.visit('studio')
        self.assertTrue(w.today.activity.playing)
        w.audio.setVolume(.37)
        self.assertAlmostEqual(d.clip.sound.volume(), .37, places=4)
        toggle = w.playlist_bar.toggle
        toggle.setFocus()
        self.app.processEvents()
        QTest.keyClick(toggle, Qt.Key_Space)
        self.wait_for(lambda: d.paused and not d.player.isPlaying())
        self.assertFalse(w.player.isPlaying() or w.today.activity.playing)
        self.assertTrue(0 < d.sleep.remaining() <= remaining)

    def test_background_advances_then_manual_stop_keeps_session_queue(self):
        d = self.queue(self.b, self.a)
        d.toggle.click()
        self.playing(d, self.b, '收藏存档', 42)
        d.sleep.arm(15000)
        self.background(d)
        self.visit('studio')
        self.playing(d, self.a, '收藏存档', 21)
        self.assertIn('2/2', self.w.playlist_bar.open_button.text())
        self.assertIsNotNone(d.sleep.remaining())
        self.w.playlist_bar.stop_button.click()
        self.stopped(d)
        self.assertEqual([t.id for t in d.tracks], [self.b, self.a])

    def test_last_item_clears_background_and_deadline(self):
        d = self.queue(self.b)
        d.toggle.click()
        self.playing(d, self.b, '收藏存档', 42)
        d.sleep.arm(15000)
        self.background(d)
        self.visit('home')
        self.wait_for(lambda: not d.background)
        self.stopped(d)
        self.assertIn('已播放完', self.w.status.text())

    def test_timer_controls_rearm_cancel_and_expire_while_paused(self):
        d = self.start()
        self.w.playlist_bar.toggle.click()
        self.w.playlist_bar.open_button.click()
        self.assertTrue(d.paused)
        self.assertEqual(d.start_timer.text(), '重新定时')
        self.assertTrue(d.minutes.isEnabled() and d.start_timer.isEnabled())
        d.minutes.setValue(2)
        d.start_timer.click()
        self.assertTrue(115000 < d.sleep.remaining() <= 120000)
        d.cancel_timer.click()
        self.assertIsNone(d.sleep.remaining())
        self.assertTrue(d.paused)
        self.background(d)
        d.sleep.arm(120)
        self.wait_for(lambda: not d.background)
        self.stopped(d)
        self.assertIn('定时已结束', self.w.status.text())
        self.assertEqual(d.item.id, self.a)

    def test_timer_stops_active_audio_and_ignores_old_finish_signal(self):
        d = self.start()
        d.sleep.arm(120)
        self.wait_for(lambda: not d.background)
        d.player.mediaStatusChanged.emit(d.player.MediaStatus.EndOfMedia)
        self.app.processEvents()
        self.stopped(d)
        self.assertIn('定时已结束', self.w.status.text())
        self.assertEqual(d.item.id, self.a)

    def test_timer_expires_during_gap_without_advancing(self):
        d = self.queue(self.b, self.a)
        d.gap.setValue(.5)
        d.toggle.click()
        self.background(d)
        self.wait_for(lambda: d.waiting)
        d.sleep.arm(100)
        self.wait_for(lambda: not d.background)
        self.wait_seconds(.55)
        self.stopped(d)
        self.assertIn('定时已结束', self.w.status.text())
        self.assertEqual(d.item.id, self.b)

    def test_late_timer_wins_before_resume_even_if_timeout_not_delivered(self):
        d = self.start()
        self.w.playlist_bar.toggle.click()
        self.assertTrue(d.paused)
        with patch('playlist425.time') as clock:
            clock.monotonic.return_value = 10
            d.sleep.arm(800)
            clock.monotonic.return_value = 11
            self.w.playlist_bar.toggle.click()
            self.stopped(d)
        self.assertIn('定时已结束', self.w.status.text())

    def test_deadline_can_pass_before_queued_advance_is_delivered(self):
        d = self.queue(self.b, self.a)
        d.gap.setValue(2)
        d.toggle.click()
        self.background(d)
        self.wait_for(lambda: d.waiting)
        with patch('playlist425.time') as clock:
            clock.monotonic.return_value = 10
            d.sleep.arm(400)
            clock.monotonic.return_value = 11
            d.pause_timer.timeout.emit()
            self.stopped(d)
        self.assertEqual(d.item.id, self.b)
        self.assertIn('定时已结束', self.w.status.text())

    @contextmanager
    def pending_guest_audio(self):
        d = self.queue(self.a, self.b)
        started, release = Event(), Event()
        read = playlist.audio
        guest = self.w.db_path
        workers = []

        def delayed(path, track):
            data = read(path, track)
            if path == guest:
                workers.append(current_thread())
                started.set()
                release.wait(10)
            return data

        with patch.object(playlist, 'audio', side_effect=delayed):
            d.toggle.click()
            try:
                self.wait_for(started.is_set)
                self.background(d)
                self.assertFalse(self.w.playlist_bar.toggle.isEnabled())
                yield d
            finally:
                release.set()
                self.wait_for(lambda: not any(worker.is_alive() for worker in workers))
                self.app.processEvents()

    def test_decoder_result_after_expiry_cannot_resume_playback(self):
        with self.pending_guest_audio() as d:
            d.sleep.arm(100)
            self.wait_for(lambda: not d.background)
        self.assertFalse(d.workers)
        self.stopped(d)
        self.assertIn('定时已结束', self.w.status.text())
        self.assertEqual(d.item.id, self.a)

    def test_studio_example_and_collection_playback_take_priority(self):
        w = self.w
        d = self.start()
        self.visit('studio')
        w.play()
        self.wait_for(w.player.isPlaying)
        self.stopped(d)
        w.silence()
        self.visit('review')
        d = self.start()
        self.visit('search')
        w.shelf.text.setText('ご飯')
        w.shelf.search()
        self.wait_for(lambda: w.shelf.result_set)
        w.shelf.preview()
        self.wait_for(w.shelf.sample.isPlaying)
        self.stopped(d)
        self.visit('review')
        d = self.start()
        self.p.choose_mode(2)
        self.p.list.setCurrentRow(self.p.ids.index(self.a))
        self.p.replay(True)
        self.wait_for(self.p.player.isPlaying)
        self.stopped(d)

    def switch_library(self, d):
        self.visit('account')
        self.assertTrue(d.background)
        events = []
        d.changed.connect(lambda: events.append((d.player.isPlaying(), bool(d.tracks),
                                                d.background, d.sleep.remaining())))
        old = self.w
        self.enter(profiles.session())
        self.assertTrue(old.retired)
        self.assertIn((False, False, False, None), events)
        self.assertFalse(self.w.playlist_bar.isVisible())
        self.assertIsNone(self.w.playlist_dialog)
        self.w.audio.setMuted(True)
        fresh = self.add('別の台詞。', 63, 32000)
        self.assertEqual(fresh, self.a)
        self.visit('review')
        self.p = self.w.collection
        new = self.queue(fresh)
        self.assertIsNone(new.sleep.remaining())
        self.assertEqual(new.item.text, '別の台詞。')
        new.toggle.click()
        self.playing(new, fresh, '收藏存档', 63)
        return new

    def test_handoff_stops_guest_audio_before_reusing_card_id(self):
        self.switch_library(self.start())

    def test_old_decoder_cannot_replace_new_account_audio(self):
        with self.pending_guest_audio() as old:
            old.sleep.arm(15000)
            new = self.switch_library(old)
        self.playing(new, self.a, '收藏存档', 63)
        self.assertFalse(self.w.playlist_bar.isVisible())
        self.assertIsNone(new.sleep.remaining())
