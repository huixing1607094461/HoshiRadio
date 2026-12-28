"""Check the native caption, including the suffix Qt adds on Windows."""
import sys
import unittest
from pathlib import Path

@unittest.skipUnless(sys.platform == 'win32', 'Windows native title')
class Caption(unittest.TestCase):
    def test_native_caption(self):
        import ctypes
        import tempfile
        from unittest.mock import patch
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
        try:
            from Hasu import APP_NAME, APP_VERSION, WINDOW_TITLE, Window, QApplication, Qt
        except ImportError as error:
            self.skipTest(f'Install GUI dependencies first: {error}')
        app = QApplication.instance() or QApplication([])
        app.setApplicationDisplayName(WINDOW_TITLE)
        home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch('workspace35.HOME', home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=home/'fake.dpapi'))
        window = Window()
        self.addCleanup(window.close)
        window.setAttribute(Qt.WA_DontShowOnScreen)
        window.show()
        app.processEvents()
        caption = ctypes.create_unicode_buffer(256)
        ctypes.windll.user32.GetWindowTextW(ctypes.c_void_p(window.winId()), caption, len(caption))
        self.assertEqual(caption.value, WINDOW_TITLE)
        self.assertEqual(window.version_tag.text(), APP_VERSION)
        self.assertIn(window.version_tag.text(), caption.value)
        self.assertEqual(caption.value.count(APP_NAME), 1)
