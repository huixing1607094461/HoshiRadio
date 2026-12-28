"""Offline Windows playback from a temporary library with no recognition resources."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
import wave

import test_library as library


def make_video(path, wav):
    """Mux synthetic frames and the fixture's silent audio into a separate local MP4."""
    import av
    import numpy as np

    path.parent.mkdir()
    with av.open(str(path), 'w') as out, wave.open(str(wav), 'rb') as sound:
        video = out.add_stream('mpeg4', 5)
        video.cctx.width, video.cctx.height = 96, 64
        video.cctx.pix_fmt = 'yuv420p'
        rate = sound.getframerate()
        audio = out.add_stream('aac', rate)
        audio.cctx.layout = 'mono'
        for second in range(sound.getnframes() // rate):
            frame = av.AudioFrame('s16', 'mono', samples=rate)
            frame.sample_rate = rate
            frame.planes[0].update(sound.readframes(rate))
            out.mux(audio.encode(frame))
            for i in range(5):
                pixels = np.full((64, 96, 3), second * 16 + i, dtype=np.uint8)
                out.mux(video.encode(av.VideoFrame.from_ndarray(pixels, format='rgb24')))
        out.mux(audio.drain())
        out.mux(video.drain())


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class OfflineResume(library.Fixtures):
    launch = library.Interface.launch
    wait_for = library.Interface.wait_for

    def setUp(self):
        super().setUp()
        from Hasu import QApplication
        self.app = QApplication.instance() or QApplication([])
        for name in ('workspace35.HOME', 'Hasu.HOME', 'recording.HOME'):
            self.enterContext(patch(name, self.home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.home / 'fake.dpapi'))
        self.enterContext(patch('bili_session.data_root', return_value=self.home / 'browser'))
        for name in ('resource_setup._download', 'recording.load_whisper', 'socket.socket.connect'):
            blocked = self.enterContext(patch(name, side_effect=AssertionError('offline playback')))
            self.addCleanup(blocked.assert_not_called)

    def resume(self):
        window = self.launch()
        self.assertEqual(window.current_page(), 'home')
        window.today.resume.click()
        self.wait_for(lambda: window.player.duration() > 0 and window.resume_at is None)
        self.assertEqual(window.current_page(), 'studio')
        return window

    def test_home_reopen_video_and_archived_audio_without_models(self):
        path = self.home / '下载视频' / '练习.mp4'
        wav = self.folder / 'audio.wav'
        make_video(path, wav)
        library.update_info(self.folder, dict(source=str(path), audio=False))
        window = self.resume()
        window.lines.setCurrentRow(1)
        window.seek(5100)
        window.learned.click()
        self.assertTrue(window.bookmark())
        self.assertTrue(window.close())

        window = self.resume()
        self.assertEqual(window.lines.currentRow(), 1)
        self.assertTrue(window.learned.isChecked())
        self.assertAlmostEqual(window.player.position(), 5100, delta=250)
        self.assertEqual(Path(window.player.source().toLocalFile()), path)
        window.nav['review'].click()
        review = window.collection
        review.sound.setMuted(True)
        review.choose_mode(2)
        review.original.click()
        player = review.player
        self.wait_for(lambda: player.isPlaying() and player.position() > 4000
                      and player.videoSink().videoFrame().isValid())
        self.assertEqual(Path(player.source().toLocalFile()), path)
        self.assertTrue(player.hasVideo() and player.hasAudio())
        self.assertFalse(window.player.isPlaying())
        review.audio.click()
        self.wait_for(lambda: player.isPlaying() and player.position() > 100 and player.hasAudio())
        self.assertTrue(review.archived)
        self.assertFalse(player.hasVideo())
        self.assertEqual(bytes(review.buffer.data()), review.card['sound'])
        self.assertTrue(window.close())

        path.rename(path.with_suffix('.moved'))
        window = self.resume()
        self.assertEqual(Path(window.player.source().toLocalFile()), wav)
        self.assertEqual(window.lines.currentRow(), 1)
        self.assertIn('原片已移动', window.status.text())
        window.player.play()
        self.wait_for(lambda: window.player.isPlaying() and window.player.position() > 5200)
