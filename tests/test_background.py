"""Fixed artwork, fallback and thumbnail priority, without opening user files."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch


@unittest.skipUnless(sys.platform=='win32','Windows desktop')
class Background(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_banner_and_player(self):
        from twilight import Landscape, feather_background
        image = feather_background()
        self.assertFalse(image.isNull())
        self.assertIs(image,feather_background())
        view = Landscape(wide=True)
        for width,height in ((1230,243),(440,250),(380,370)):
            with self.subTest(size=(width,height)):
                view.resize(width,height)
                rendered = view.grab().toImage()
                # The feather's pink tip must survive the banner and player crops.
                self.assertTrue(any(
                    c.red()>215 and c.blue()>195 and c.green()<200
                    for y in range(rendered.height()//8,rendered.height()//2,4)
                    for x in range(0,rendered.width(),4)
                    for c in [rendered.pixelColor(x,y)]))
                self.assertLess(rendered.pixelColor(20,rendered.height()-20).lightness(),100)

    def test_missing_art_and_custom_cover(self):
        from twilight import QImage, QColor, Landscape, feather_background
        feather_background.cache_clear()
        self.addCleanup(feather_background.cache_clear)
        with tempfile.TemporaryDirectory() as tmp, patch.object(sys,'_MEIPASS',tmp,create=True):
            self.assertTrue(feather_background().isNull())
            view = Landscape(wide=True)
            view.resize(320,180)
            self.assertFalse(view.grab().isNull())
        cover = Landscape()
        cover.photo = QImage(8,8,QImage.Format_RGB32)
        cover.photo.fill(QColor('#127654'))
        cover.resize(220,120)
        self.assertEqual(cover.grab().toImage().pixelColor(80,50).name(),'#127654')
