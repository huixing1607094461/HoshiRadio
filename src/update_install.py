"""Hand off a verified release after the learner agrees to close this window."""
from contextlib import contextmanager
import ctypes
import os
from pathlib import Path
import subprocess
import sys

from PySide6.QtWidgets import QMessageBox

from update_service import Release, UpdateError, safe_path, verify, version_key


@contextmanager
def _read_lock(path):
    # Deny writes and replacement between rehashing the file and CreateProcess.
    api = ctypes.WinDLL('kernel32', use_last_error=True)
    create = api.CreateFileW
    create.restype = ctypes.c_void_p
    handle = create(ctypes.c_wchar_p(str(path)), 0x80000000, 1, None, 3, 0x00200000, None)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        yield
    finally:
        api.CloseHandle(ctypes.c_void_p(handle))


def _launch(path, home):
    env = os.environ.copy()
    env['HOSHIRADIO_UPDATE_FROM'] = str(home)
    # An independently installed program must not use the parent's bundled DLLs.
    bundled = hasattr(sys, '_MEIPASS')
    if bundled:
        ctypes.windll.kernel32.SetDllDirectoryW(None)
    try:
        subprocess.Popen([str(path)], cwd=path.parent, env=env, close_fds=True)
    finally:
        if bundled:
            ctypes.windll.kernel32.SetDllDirectoryW(str(sys._MEIPASS))


def _idle(window):
    # The automatic backup already checks for playback, imports, account changes,
    # unfinished queue entries, storage jobs and modal windows.
    if not window.backup_schedule._idle() or window.notes_in_flight():
        raise RuntimeError('请暂停播放、关闭练习窗口，等当前任务结束后再安装。')


def install(window, home, current, release, path):
    home, path = Path(home), Path(path)
    if (not isinstance(release, Release) or not release.valid() or not version_key(current)
            or version_key(release.version) <= version_key(current)
            or path != home / '.updates' / release.filename or not home.is_absolute()
            or not safe_path(path)):
        raise UpdateError('更新版本或文件位置异常，请重新检查更新。')
    _idle(window)
    version = release.version + (' 测试版' if release.prerelease else '')
    message = (f'保存进度并关闭当前窗口，打开 {version} 的安装程序？\n\n'
               '安装包来自本项目 GitHub，已核对 SHA-256，未进行数字签名。'
               '首次安装新版需联网准备运行组件。旧版和学习资料会保留。\n\n'
               '安装时可选程序位置，在新版欢迎页选择学习资料位置，再备份并迁移。'
               '转写模型可在识别资源页从旧版导入。')
    if QMessageBox.question(window, '安装更新', message, QMessageBox.Yes | QMessageBox.Cancel,
                            QMessageBox.Cancel) != QMessageBox.Yes:
        return False
    _idle(window)
    if not window.account_page.ready():
        raise RuntimeError('尚未完成保存或当前有任务。请核对学习进度后重试。')
    _idle(window)
    try:
        with _read_lock(path):
            if not verify(release, path) or path.stat().st_nlink != 1:
                raise UpdateError('更新包已改变，请重新下载。')
            if not window.close():
                return False
            try:
                _launch(path, home)
            except OSError:
                QMessageBox.warning(None, '未能打开安装程序',
                                    '请重新打开原版，在「我的 → 软件更新」重试。原目录已保留。')
                return False
    except OSError:
        raise UpdateError('无法读取更新包，请检查占用或重新下载。') from None
    return True
