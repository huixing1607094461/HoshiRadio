"""Check both sides of an AAC bookmark, including non-frame-aligned seeks."""
from fractions import Fraction
import io
import sys
import unittest
import wave

import test_library as library
import playlist424 as playlist


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop codecs')
class Source(library.Fixtures):
    def test_exact_interval_then_silence_from_same_compressed_file(self):
        import av
        import numpy as np
        from practice import Practice

        start, length, rate = 2.35, .55, 48000
        path = self.home/'本地测试.m4a'
        with av.open(str(path), 'w', format='mp4') as out:
            stream = out.add_stream('aac', rate=rate)
            stream.cctx.layout = 'mono'
            for offset in range(0, rate*4, 1024):
                x = (np.arange(1024)+offset)/rate
                samples = np.where((start <= x) & (x < start+length), .35*np.sin(2*np.pi*x*750), 0.)
                frame = av.AudioFrame.from_ndarray(samples.astype('float32').reshape(1,-1),
                                                   format='flt', layout='mono')
                frame.sample_rate = rate
                frame.time_base = Fraction(1,rate)
                frame.pts = offset
                out.mux(stream.encode(frame))
            out.mux(stream.drain())

        w = Practice()
        w.db_path = self.home/'收藏.sqlite3'
        for i, a in enumerate((start, start+length+.07)):
            w.save_card('3'*20, str(path), a, a+length, str(i), '', '', b'')

        first, second = sorted(playlist.items(w), key=lambda t:t.start)
        for track in (first, second):
            data, source = playlist.audio(w.db_path, track)
            self.assertEqual(source, '原片')
            with wave.open(io.BytesIO(data)) as clip:
                self.assertAlmostEqual(clip.getnframes()/clip.getframerate(), length, delta=.002)
                samples = np.frombuffer(clip.readframes(clip.getnframes()), dtype='<i2').astype(float)
            # A seek returning the preceding AAC frame or the wrong origin would
            # add silence to the beginning or carry sound into the next cue.
            for part in (samples, samples[:500], samples[-500:]):
                rms = np.sqrt(np.mean(part*part))
                if track == first:
                    self.assertGreater(rms, 7000)
                else:
                    self.assertLess(rms, 25)
