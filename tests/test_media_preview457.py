"""Local, generated colors and silence. Do not use the desktop installation."""
from io import BytesIO
from pathlib import Path
import sys
import tempfile
from threading import Event
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))


def _color(width, height, color):
    import av
    import numpy as np
    pixels = np.full((height, width, 3), color, dtype=np.uint8)
    return av.VideoFrame.from_ndarray(pixels, format='rgb24')


def _cover(out, cover):
    import av
    if cover:
        art = out.add_stream(cover, rate=1)
        art.cctx.width = art.cctx.height = 600
        art.cctx.pix_fmt = 'rgb24' if cover == 'png' else 'yuvj420p'
        art.disposition = av.stream.Disposition.attached_pic
        art.metadata['comment'] = 'Cover (front)'
        out.mux(art.encode(_color(600, 600, (200, 20, 100))))
        out.mux(art.drain())


def make_video(path, *, blank=1, frames=6, cover=None, rotation=0):
    import av
    with av.open(str(path), 'w') as out:
        video = out.add_stream('mpeg4', rate=5)
        video.cctx.width, video.cctx.height = 640, 360
        video.cctx.pix_fmt = 'yuv420p'
        if rotation:
            video.set_display_rotation(rotation)
        _cover(out, cover)
        for i in range(frames):
            color = (0, 0, 0) if i < blank else (20, 70, 245)
            out.mux(video.encode(_color(640, 360, color)))
        out.mux(video.drain())


def make_audio(path, cover='png'):
    import av
    fmt, codec = {'.mp3': ('mp3', 'libmp3lame'), '.flac': ('flac', 'flac'),
                  '.m4a': ('mp4', 'aac')}[path.suffix]
    with av.open(str(path), 'w', format=fmt) as out:
        audio = out.add_stream(codec, rate=44100)
        audio.cctx.layout = 'mono'
        _cover(out, cover)
        for _ in range(5):
            frame = av.AudioFrame('s16', 'mono', samples=1152)
            frame.sample_rate = 44100
            frame.planes[0].update(bytes(frame.planes[0].buffer_size))
            out.mux(audio.encode(frame))
        out.mux(audio.drain())


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop codecs')
class Preview(unittest.TestCase):
    def setUp(self):
        import media_preview457
        self.module = media_preview457
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def read(self, path, video):
        before = path.read_bytes()
        with path.open('rb') as source:
            source.seek(4)
            image = self.module.preview(source, video)
            self.assertFalse(source.closed)
        self.assertEqual(path.read_bytes(), before)
        return image

    def test_video_frame_ignores_cover_and_avoids_black_intro(self):
        path = self.root / '原片 #1.mp4'
        for frames in (6, 35):
            with self.subTest(frames=frames):
                make_video(path, frames=frames, cover='png')
                image = self.read(path, True)
                self.assertEqual((image.width(), image.height()), (480, 270))
                self.assertGreater(image.pixelColor(15, 20).blue(), 200)

    def test_seek_past_long_black_intro_in_matroska(self):
        path = self.root / 'opening.mkv'
        make_video(path, blank=30, frames=90)
        self.assertGreater(self.read(path, True).pixelColor(1, 1).blue(), 200)

    def test_portrait_video_and_silent_black_scene(self):
        path = self.root / 'portrait.mp4'
        make_video(path, rotation=90)
        image = self.read(path, True)
        self.assertEqual((image.width(), image.height()), (270, 480))
        self.assertIsNone(self.read(path, False))
        make_video(path, blank=35, frames=35)
        with patch.object(self.module, '_image', wraps=self.module._image) as convert:
            image = self.read(path, True)
            self.assertLessEqual(convert.call_count, self.module._FRAMES)
            self.assertLess(image.pixelColor(2, 2).value(), 10)

    def test_attached_pictures_only_in_audio_files(self):
        for suffix in ('.mp3', '.flac', '.m4a'):
            path = self.root / ('音轨' + suffix)
            for cover in ('mjpeg', 'png', None):
                with self.subTest(suffix=suffix, cover=cover):
                    make_audio(path, cover)
                    self.assertIsNone(self.read(path, True))
                    image = self.read(path, False)
                    if cover is None:
                        self.assertIsNone(image)
                    else:
                        self.assertEqual((image.width(), image.height()), (480, 480))
                        self.assertGreater(image.pixelColor(15, 20).red(), 175)
                        self.assertLess(image.pixelColor(15, 20).green(), 50)

    def test_no_external_reads_for_disguised_playlists_and_broken_files(self):
        path = self.root / 'list.mp4'
        with patch.object(self.module, '_no_external_io', side_effect=OSError) as external:
            for data in (b'', b'broken', b'ffconcat version 1.0\nfile child.mp4\n',
                         b'#EXTM3U\n#EXT-X-TARGETDURATION:5\n#EXTINF:4,\nchild.mp4\n#EXT-X-ENDLIST\n'):
                path.write_bytes(data)
                self.assertIsNone(self.read(path, True))
                self.assertIsNone(self.read(path, False))
            external.assert_not_called()
        self.assertIsNone(self.module.preview(str(path), True))
        source = BytesIO()
        source.close()
        self.assertIsNone(self.module.preview(source, True))

    def test_cancel_before_open_and_during_probe(self):
        cancel = Event()
        cancel.set()
        with patch('av.open') as open_media:
            self.assertIsNone(self.module.preview(BytesIO(), True, cancel))
            open_media.assert_not_called()

        class CancellingReader(BytesIO):
            def read(self, size):
                cancel.set()
                return super().read(size)

        path = self.root / 'track.flac'
        make_audio(path)
        cancel.clear()
        source = CancellingReader(path.read_bytes())
        self.assertIsNone(self.module.preview(source, False, cancel))
        self.assertTrue(cancel.is_set())
        self.assertFalse(source.closed)

    def test_read_pixel_and_time_limits(self):
        path = self.root / 'large.mp4'
        make_video(path)
        source = BytesIO(path.read_bytes())
        with patch.object(self.module, '_BYTES', 256):
            self.assertIsNone(self.module.preview(source, True))
            self.assertLessEqual(source.tell(), 256)
        with patch.object(self.module, '_PIXELS', 1024), patch.object(self.module, '_image') as convert:
            self.assertIsNone(self.module.preview(source, True))
            convert.assert_not_called()
        with patch.object(self.module, 'monotonic', side_effect=(0, 3)):
            self.assertIsNone(self.module.preview(source, True))
