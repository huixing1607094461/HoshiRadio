"""Temporary local audio, real Windows playback and deliberately late source results."""
from contextlib import closing
import io
import sqlite3
import struct
import sys
from threading import Event
import time
import unittest
from unittest.mock import patch
import wave

import test_library as library
import playlist424 as playlist
import review354 as review
import sentences
import today


def wav(*sections):
    stream = io.BytesIO()
    with wave.open(stream, 'wb') as sound:
        sound.setparams((1, 2, 16000, 0, 'NONE', ''))
        for marker, frames in sections:
            sound.writeframes(struct.pack('<h', marker)*frames)
    return stream.getvalue()


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class Playlist(library.Fixtures):
    launch = library.Interface.launch
    wait_for = library.Interface.wait_for

    def setUp(self):
        super().setUp()
        from Hasu import QApplication
        self.app = QApplication.instance() or QApplication([])
        self.enterContext(patch('workspace35.HOME', self.home))
        self.enterContext(patch('Hasu.HOME', self.home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.home/'fake.dpapi'))
        # Qt sends exceptions from slots and closeEvent to the hook instead of unittest.
        errors = self.enterContext(patch('sys.excepthook'))
        self.addCleanup(self.check_callbacks, errors)
        self.other = self.folder.with_name('2'*20)
        self.other.mkdir()
        self.original = self.home/'local.wav'
        self.original.write_bytes(wav((11, 2000), (22, 12000), (33, 2000)))
        self.missing = self.home/'missing.wav'
        self.archive = wav((44, 12000))
        (self.other/'audio.wav').write_bytes(wav((55, 32000)))
        library.write(self.other/'turbo10.json', [[0, 1, '同じ文。', False]])
        for folder, source, title in ((self.folder, self.original, '节目甲'), (self.other, self.missing, '节目乙')):
            library.update_info(folder, dict(title=title, source=str(source), audio=True))
        self.w = w = self.launch()
        self.addCleanup(self.dismiss)
        w.resize(1280, 800)
        self.a = self.add(self.folder, self.original, '同じ文。', wav((66, 12000)))
        self.b = self.add(self.other, self.missing, '同じ文。', self.archive)
        self.bad = self.add(self.other, self.missing, '音声なし。', b'not audio')
        self.word = self.add(self.folder, self.original, '駅へ行く。', self.archive, ('駅', 'えき', '駅', '名词', '车站'))
        with closing(w.connect_cards()) as db, db:
            sentences.change(db, self.b, toggle=True)
        w.open_entry(next(e for e in library.scan(self.home)[0] if e['folder'] == self.folder))
        self.wait_for(lambda: w.player.duration() > 0)
        w.seek(1100)
        w.switch('review')
        self.p = w.collection

    def check_callbacks(self, errors):
        if errors.called:
            raise errors.call_args.args[1]

    def wait_seconds(self, seconds):
        deadline = time.monotonic() + seconds
        self.wait_for(lambda: time.monotonic() >= deadline)

    def add(self, folder, path, text, audio, word=None):
        self.assertTrue(self.w.save_card(folder.name, str(path), .125, .875, text, '', '', audio, word))
        with closing(self.w.connect_cards()) as db:
            return db.execute('SELECT max(id) FROM cards').fetchone()[0]

    def dismiss(self):
        d = self.w.playlist_dialog
        if d is not None:
            d.reject()
            self.wait_for(lambda: not d.workers)

    def catalog(self):
        return {track.id: track for track in playlist.items(self.w)}

    def queue(self, *ids):
        self.p.choose_mode(0)
        self.p.playlist_button.click()
        d = self.w.playlist_dialog
        self.assertTrue(d.isVisible())
        self.assertIsNot(d.player, self.w.player)
        self.assertIsNot(d.player, self.p.player)
        d.present(ids, ids[0])
        d.add_results.click()
        self.assertEqual(tuple(t.id for t in d.items), ids)
        self.assertFalse(d.player.isPlaying())
        return d

    def playing(self, d, card, source, marker):
        self.wait_for(lambda: d.item and d.item.id == card and d.player.isPlaying() and not d.loading)
        self.assertIn(source, d.source.text())
        with wave.open(io.BytesIO(bytes(d.player.sourceDevice().data()))) as stream:
            self.assertEqual(stream.readframes(1), struct.pack('<h', marker))
        self.assertFalse(self.p.player.isPlaying() or self.w.player.isPlaying())

    def test_order_is_a_permutation_with_current_first_only_for_shuffle(self):
        by_id = self.catalog()
        tracks = tuple(by_id[i] for i in (self.b, self.a, self.word))
        self.assertEqual(tracks[2].word, '駅')
        self.assertEqual(tracks[1].program, tracks[2].program)
        self.assertNotEqual(tracks[0].program, tracks[1].program)
        self.assertEqual(playlist.order(tracks, current=self.word), tracks)
        for current in (self.a, self.b, self.word, None):
            arranged = playlist.order(tracks, randomize=True, current=current)
            self.assertCountEqual(arranged, tracks)
            if current is not None:
                self.assertEqual(arranged[0].id, current)
        self.assertEqual(playlist.order((), randomize=True), ())

    def test_exact_original_boundaries_and_archive_fallback(self):
        tracks = self.catalog()
        path = self.w.db_path
        data, source = playlist.audio(path, tracks[self.a])
        self.assertEqual(source, '原片')
        with wave.open(io.BytesIO(data), 'rb') as stream:
            self.assertEqual(stream.getnframes(), 12000)
            self.assertTrue(stream.readframes(12000) == struct.pack('<h', 22)*12000)
        self.assertEqual(playlist.audio(path, tracks[self.b]), (self.archive, '收藏存档'))
        with self.assertRaises(ValueError):
            playlist.audio(path, tracks[self.bad])
        broken = self.home/'broken.wav'
        broken.write_bytes(b'truncated')
        card = self.add(self.other, broken, '壊れた音声。', self.archive)
        self.assertEqual(playlist.audio(path, self.catalog()[card]), (self.archive, '收藏存档'))

    def test_removed_id_cannot_replay_an_unrelated_replacement(self):
        old = self.catalog()[self.word]
        review.remove_card(self.p.db, self.word)
        new = self.add(self.other, self.missing, '別の文。', self.archive)
        self.assertEqual(new, old.id)
        with self.assertRaises(ValueError):
            playlist.audio(self.w.db_path, old)
        self.assertEqual(playlist.audio(self.w.db_path, self.catalog()[new])[1], '收藏存档')

    def test_real_collection_entries_search_filter_deduplicate_and_reopen(self):
        p = self.p
        for mode in (review.STUDY, 1, 3, 4, 5):
            p.choose_mode(mode)
            self.assertFalse(p.playlist_button.isVisible())
            p.open_playlist()
            self.assertIsNone(self.w.playlist_dialog)
        p.practice_group('复练', {self.a})
        self.assertFalse(p.playlist_button.isVisible())
        p.open_playlist()
        self.assertIsNone(self.w.playlist_dialog)
        p.choose_mode(2)
        p.search.setText('同じ')
        self.assertCountEqual(p.ids, (self.a, self.b))
        p.list.setCurrentRow(p.ids.index(self.a))
        p.playlist_button.click()
        d = self.w.playlist_dialog
        self.assertFalse(d.tracks)
        d.add_current.click()
        d.add_current.click()
        self.assertEqual([t.id for t in d.tracks], [self.a])
        d.add_results.click()
        self.assertEqual([t.id for t in d.tracks], [self.a, self.b])
        d.randomize.click()
        self.assertEqual(d.item.id, self.a)
        self.assertCountEqual([t.id for t in d.items], [self.a, self.b])
        d.randomize.click()
        key = self.catalog()[self.b].program
        d.program.setCurrentIndex(d.program.findData(key))
        self.assertEqual([t.id for t in d.items], [self.b])
        self.assertEqual(d.list.count(), 1)
        d.reject()
        p.choose_mode(review.HARD)
        self.assertEqual(p.ids, [self.b])
        p.playlist_button.click()
        self.assertIs(self.w.playlist_dialog, d)
        self.assertFalse(d.player.isPlaying())
        d.add_results.click()
        self.assertCountEqual([t.id for t in d.tracks], [self.a, self.b])
        d.program.setCurrentIndex(0)
        d.list.setCurrentRow(1)
        d.remove.click()
        self.assertEqual(d.items, d.tracks)
        self.assertEqual([t.id for t in d.items], [self.a])
        self.assertEqual(d.item.id, self.a)
        self.assertEqual((d.list.count(), d.list.currentRow()), (1, 0))
        self.assertEqual(d.program.findData(key), -1)
        d.clear.click()
        self.assertFalse(d.tracks or d.items or d.player.isPlaying())
        self.assertIsNone(d.item)
        self.assertEqual((d.list.count(), d.program.count()), (0, 1))
        self.assertFalse(d.toggle.isEnabled() or d.remove.isEnabled() or d.clear.isEnabled())
        self.assertCountEqual(self.catalog(), (self.a, self.b, self.bad, self.word))

    def test_decoder_errors_only_forward_known_safe_messages(self):
        with self.p.db as db:
            db.execute('UPDATE cards SET b=301 WHERE id=?', (self.a,))
        d = self.queue(self.a, self.b)
        d.toggle.click()
        self.wait_for(lambda: not d.workers and not d.loading)
        self.assertEqual(d.message.text(), playlist.LIMIT_MESSAGE)
        for error in (RuntimeError, ValueError):
            with patch.object(playlist, 'audio', side_effect=error('SYNTHETIC_PRIVATE_DETAIL')):
                d.toggle.click()
                self.wait_for(lambda: not d.workers and not d.loading)
                self.assertNotIn('SYNTHETIC_PRIVATE_DETAIL', d.message.text())
                self.assertIn('不可用', d.message.text())
                self.assertFalse(d.player.isPlaying())
        d.next.click()
        self.playing(d, self.b, '收藏存档', 44)

    def test_unavailable_clip_can_skip_and_switch_sources_without_grading(self):
        w = self.w
        def snapshot():
            cards = self.p.db.execute('SELECT id, days, due FROM cards ORDER BY id').fetchall()
            return [tuple(r) for r in cards], review.hard_cards(self.p.db), w.lines.currentRow(), w.player.position()

        before = snapshot()
        d = self.queue(self.bad, self.a, self.b)
        d.toggle.click()
        self.wait_for(lambda: '不可用' in d.message.text())
        self.assertIn('跳过', d.message.text())
        self.assertFalse(d.player.isPlaying())
        self.assertEqual(d.item.id, self.bad)
        d.next.click()
        self.playing(d, self.a, '原片', 22)
        d.toggle.click()
        self.assertTrue(d.paused)
        d.toggle.click()
        self.playing(d, self.a, '原片', 22)
        d.next.click()
        self.playing(d, self.b, '收藏存档', 44)
        d.previous.click()
        self.playing(d, self.a, '原片', 22)
        d.stop_button.click()
        self.assertFalse(d.player.isPlaying() or d.waiting)
        self.assertEqual(snapshot(), before)
        self.assertFalse(review.log_exists(self.p.db))
        if (self.home/today.FILE).is_file():
            with closing(sqlite3.connect(self.home/today.FILE)) as db:
                if db.execute("SELECT 1 FROM sqlite_master WHERE name='listening423'").fetchone():
                    self.assertEqual(db.execute('SELECT count(*) FROM listening423').fetchone()[0], 0)

    def test_speed_does_not_shorten_pause_and_final_item_does_not_wrap(self):
        d = self.queue(self.a, self.b)
        rate = max(d.speed.itemData(i) for i in range(d.speed.count()))
        self.assertGreater(rate, 1)
        d.speed.setCurrentIndex(d.speed.findData(rate))
        d.gap.setValue(.6)
        d.toggle.click()
        self.playing(d, self.a, '原片', 22)
        self.assertAlmostEqual(d.player.playbackRate(), rate)
        self.wait_for(lambda: d.waiting)
        d.toggle.click()
        self.assertTrue(d.paused)
        self.wait_seconds(.7)
        self.assertTrue(d.waiting and d.paused and not d.player.isPlaying())
        resumed = time.monotonic()
        d.toggle.click()
        self.playing(d, self.b, '收藏存档', 44)
        self.assertGreaterEqual(time.monotonic()-resumed, .42)
        self.assertAlmostEqual(d.player.playbackRate(), rate)
        self.wait_for(lambda: not d.player.isPlaying() and not d.waiting and not d.loading)
        self.wait_seconds(.7)
        self.assertEqual(d.item.id, self.b)
        self.assertFalse(d.player.isPlaying() or d.loading or d.waiting)

    def test_disabling_shuffle_while_last_track_waits_finishes_the_queue(self):
        d = self.queue(self.a, self.b)
        d.list.setCurrentRow(1)
        d.randomize.click()
        self.assertEqual([t.id for t in d.items], [self.b, self.a])
        d.gap.setValue(.4)
        d.toggle.click()
        self.wait_for(lambda: d.waiting)
        d.randomize.click()
        self.assertEqual([t.id for t in d.items], [self.a, self.b])
        self.assertFalse(d.waiting or d.paused)
        self.wait_seconds(.55)
        self.assertEqual(d.item.id, self.b)
        self.assertFalse(d.player.isPlaying() or d.waiting or d.loading)
        self.assertEqual(d.toggle.text(), '从头播放')
        d.toggle.click()
        self.playing(d, self.a, '原片', 22)

    def test_stop_filter_or_reject_during_gap_never_restarts_playback(self):
        d = self.queue(self.a, self.b)
        d.gap.setValue(.4)
        for action in ('stop', 'filter', 'close'):
            d.program.setCurrentIndex(0)
            d.list.setCurrentRow(0)
            d.toggle.click()
            self.wait_for(lambda: d.waiting)
            if action == 'stop':
                d.stop_button.click()
            elif action == 'filter':
                d.program.setCurrentIndex(d.program.findData(self.catalog()[self.b].program))
            else:
                d.reject()
            self.wait_seconds(.55)
            self.assertFalse(d.player.isPlaying() or d.waiting or d.loading)
            self.assertEqual(d.source.text(), '')
            self.assertEqual(len(d.tracks), 2)

    def test_old_decoder_result_cannot_replace_a_newer_track(self):
        d = self.queue(self.a, self.b)
        started, release = Event(), Event()
        read = playlist.audio

        def delayed(path, track):
            if track.id == self.a:
                started.set()
                release.wait(5)
            return read(path, track)

        with patch.object(playlist, 'audio', side_effect=delayed):
            d.toggle.click()
            try:
                self.wait_for(started.is_set)
                d.next.click()
                self.playing(d, self.b, '收藏存档', 44)
            finally:
                release.set()
            self.wait_for(lambda: not d.workers)
            self.assertEqual(d.item.id, self.b)
            self.assertIn('收藏存档', d.source.text())
