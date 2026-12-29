"""Desktop entry point for the private Windows runtime, independent of the shell."""
import ctypes
import msvcrt
import os
from pathlib import Path
import runpy
import sys

ROOT = Path(__file__).resolve().parents[1]


def configure():
    os.chdir(ROOT)
    site = ROOT / 'runtime/Lib/site-packages'
    handles = [os.add_dll_directory(str(site / name)) for name in ('shiboken6', 'PySide6')]
    # Use the existing portable welcome screen, library location and shortcut.
    sys.executable = str(ROOT / 'HoshiRadio.exe')
    sys.frozen = True
    return handles


def show(text):
    ctypes.windll.user32.MessageBoxW(None, text, '絵星☆放送部', 0x40)


def main():
    handles = configure()
    if sys.argv[1:] == ['--check']:
        import Hasu
        import av, cv2, onnxruntime, soxr, sudachidict_core, sudachipy
        from PySide6 import QtMultimedia
        if Hasu.HOME != ROOT or Hasu.APP_VERSION != '4.6.7':
            raise RuntimeError('desktop package mismatch')
        return
    with (ROOT / '.desktop.lock').open('a+b') as lock:
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            show('放送部已经打开，请切回原窗口。')
            return
        runpy.run_path(str(ROOT / 'src/Hasu.py'), run_name='__main__')


if __name__ == '__main__':
    try:
        main()
    except Exception:
        if '--check' not in sys.argv:
            show('程序未能打开。请保留学习目录，检查文件是否完整、磁盘能否写入。\n' + str(ROOT))
        raise
