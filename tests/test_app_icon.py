"""Check the shared artwork without accessing any course data."""
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SIZES = (16,20,24,28,32,36,40,42,44,48,56,64,72,84,96,128,256)


class IconFile(unittest.TestCase):
    def test_windows_frames(self):
        data = (ROOT/'assets'/'HoshiRadio.ico').read_bytes()
        self.assertEqual(struct.unpack_from('<HHH',data),(0,1,len(SIZES)))
        for i,size in enumerate(SIZES):
            with self.subTest(size=size):
                width,height,_,_,planes,bits,length,offset = struct.unpack_from('<4B2H2I',data,6+i*16)
                self.assertEqual((width or 256,height or 256,planes,bits),(size,size,1,32))
                png = data[offset:offset+length]
                self.assertEqual(len(png),length)
                self.assertTrue(png.startswith(b'\x89PNG\r\n\x1a\n'))
                self.assertEqual(struct.unpack_from('>2I2B',png,16),(size,size,8,6))


@unittest.skipUnless(sys.platform=='win32','Windows desktop')
class StationIcon(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0,str(ROOT/'src'))
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_qt_sizes_and_transparency(self):
        from PySide6.QtCore import QSize
        from twilight import station_icon
        icon = station_icon()
        self.assertEqual({s.width() for s in icon.availableSizes()},set(SIZES))
        for size in SIZES:
            image = icon.pixmap(QSize(size,size),1.0).toImage()
            self.assertEqual((image.width(),image.height()),(size,size))
            self.assertLess(image.pixelColor(0,0).alpha(),12)
            self.assertGreater(image.pixelColor(size//2,size//2).alpha(),245)

    def test_navigation_and_fallback(self):
        from twilight import Emblem
        emblem = Emblem()
        image = emblem.grab().toImage()
        tip = image.pixelColor(image.width()//5,image.height()//3)
        self.assertGreater(tip.red(),200)
        self.assertGreater(tip.blue(),165)
        with tempfile.TemporaryDirectory() as tmp, patch.object(sys,'_MEIPASS',tmp,create=True):
            fallback = Emblem()
            self.assertFalse(fallback.icon.availableSizes())
            self.assertGreater(fallback.grab().toImage().pixelColor(20,20).alpha(),240)
