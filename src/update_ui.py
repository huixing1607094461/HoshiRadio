"""A single, non-modal update card shared by the libraries in this installation."""
from datetime import datetime
from pathlib import Path
from threading import Event, Thread
import time

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtWidgets import QPlainTextEdit, QProgressBar, QVBoxLayout, QWidget

import update_service as service
from courses import read, write
from design import Check, button, label, panel, row


def _settings(raw):
    if (not isinstance(raw, dict) or set(raw) - {'auto', 'download', 'checked', 'dismissed'}
            or type(raw.get('auto', False)) is not bool or type(raw.get('download', False)) is not bool
            or type(raw.get('checked', 0)) is not int or not 0 <= raw.get('checked', 0) <= 4102444800
            or (raw.get('dismissed', '') != '' and service.version_key(raw['dismissed']) is None)):
        raise ValueError('无效的更新设置。')
    return raw


def load_settings(home):
    """Never recover executable metadata from local preferences."""
    path = Path(home) / '.updates' / 'settings.json'
    if not service.safe_path(path) or (path.exists() and (not path.is_file() or path.stat().st_size > 4096)):
        raise ValueError('无法读取更新设置。')
    try:
        return _settings(read(path, {}))
    except RecursionError:
        raise ValueError('无效的更新设置。') from None


def save_settings(home, options):
    path = Path(home) / '.updates' / 'settings.json'
    _settings(options)
    if not service.safe_path(path):
        raise ValueError('无法写入更新设置。')
    path.parent.mkdir(exist_ok=True)
    write(path, options)


class _Job(Thread):
    """Only data crosses threads. A retired window need not wait on the network."""
    def __init__(self, current, release, directory, automatic):
        super().__init__(daemon=True)
        self.current = current
        self.release = release
        self.directory = directory
        self.automatic = automatic
        self.stop = Event()
        self.done = 0
        self.result = None
        self.cached = None
        self.error = ''

    def progress(self, done, total):
        self.done = done

    def run(self):
        try:
            if self.release is None:
                self.result = service.check(self.current, stop=self.stop)
                if self.result:
                    path = self.directory / self.result.filename
                    if service.verify(self.result, path, stop=self.stop):
                        self.cached = path
            else:
                self.result = service.download(self.release, self.directory, stop=self.stop, progress=self.progress)
        except InterruptedError:
            self.stop.set()
        except service.UpdateError as error:
            self.error = str(error)
        except Exception:
            self.error = '更新未完成，请检查网络和目录权限后重试。'


class UpdatePanel(QWidget):
    def __init__(self, page):
        super().__init__()
        self.page = page
        self.current = page.host.version_tag.text()
        self.directory = Path(page.program_home) / '.updates'
        self.options = None
        self.job = self.release = self.path = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)

        # This marker never changes the width, text or focus order of the navigation.
        self.tab = page.host.nav['account']
        self.badge = QWidget(self.tab)
        self.badge.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.badge.setAttribute(Qt.WA_StyledBackground)
        self.badge.setFixedSize(8, 8)
        self.badge.setStyleSheet('background: #ee5070; border-radius: 4px')
        self.badge.hide()
        self.tab.installEventFilter(self)

        self.setAccessibleName('软件更新')
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        frame, body = panel(16, 10)
        layout.addWidget(frame)
        self.check_btn = button('检查更新', self.check)
        self.later_btn = button('稍后', self.later, 'ghost')
        self.cancel_btn = button('取消', self.cancel)
        self.action_btn = button('', self.action, 'go')
        row(body, label('当前版本 ' + self.current, 'head'), None, self.check_btn,
            self.later_btn, self.cancel_btn, self.action_btn)
        self.message = label('', 'muted')
        self.message.setWordWrap(True)
        body.addWidget(self.message)
        self.progress = QProgressBar()
        self.progress.setAccessibleName('更新包下载进度')
        self.progress.setFixedHeight(6)
        self.progress.setTextVisible(False)
        body.addWidget(self.progress)
        self.notes = QPlainTextEdit()
        self.notes.setAccessibleName('新版说明')
        self.notes.setReadOnly(True)
        self.notes.setFixedHeight(126)
        self.notes.setTabChangesFocus(True)
        body.addWidget(self.notes)
        self.auto = Check('启动时自动检查更新')
        self.auto_download = Check('发现新版后自动下载')
        self.last = label('', 'muted')
        row(body, self.auto, self.auto_download, None, self.last, gap=14)
        self.auto.clicked.connect(self.change_options)
        self.auto_download.clicked.connect(self.change_options)
        hint = label('启用后立即检查，以后启动时每 24 小时最多检查一次。来源为 GitHub，包含测试版。'
                     '安装包未签名，下载后校验 SHA-256，确认后才会安装。', 'muted')
        hint.setWordWrap(True)
        body.addWidget(hint)
        self.warning = label('', 'muted')
        self.warning.setWordWrap(True)
        self.warning.hide()
        body.addWidget(self.warning)
        self.render('', '检查新版本，查看更新说明。')

    def eventFilter(self, watched, event):
        if watched is self.tab and event.type() == QEvent.Resize:
            self.badge.move(self.tab.width() - 11, 4)
        return super().eventFilter(watched, event)

    def load(self):
        if self.options is not None:
            return
        try:
            self.options = load_settings(self.page.program_home)
            if any(self.directory.glob('HoshiRadio-*-Windows-x64.exe')):
                self.render('已有下载', '点击「检查更新」，联网核对版本后可复用已下载的安装包。')
        except (OSError, ValueError):
            self.options = {}
            self.auto.setEnabled(False)
            self.warn('无法读取更新设置，已暂停自动检查。原文件保留，仍可手动检查。')
        self.sync()

    def sync(self):
        auto = self.options.get('auto', False)
        self.auto.setChecked(auto)
        self.auto_download.setEnabled(auto)
        self.auto_download.setChecked(auto and self.options.get('download', False))
        stamp = self.options.get('checked')
        self.last.setText('上次检查 ' + datetime.fromtimestamp(stamp).strftime('%m-%d %H:%M') if stamp else '')

    def warn(self, text):
        self.warning.setText(text)
        self.warning.setVisible(bool(text))

    def save(self, **changes):
        if not self.auto.isEnabled():
            return False
        try:
            save_settings(self.page.program_home, dict(self.options, **changes))
        except (OSError, ValueError):
            self.warn('未能保存更新设置，请检查磁盘空间和写入权限。')
            self.sync()
            return False
        self.options.update(changes)
        self.warn('')
        self.sync()
        return True

    def change_options(self):
        if not self.available():
            self.sync()
            return
        auto = self.auto.isChecked()
        enabled = auto and not self.options.get('auto')
        download = auto and self.auto_download.isChecked()
        if not self.save(auto=auto, download=download):
            return
        if self.job:
            if self.job.automatic and (not auto or (self.job.release and not download)):
                self.cancel()
        elif enabled:
            self.begin(None, automatic=True)
        elif download and self.release and not self.path:
            self.begin(self.release, automatic=True)

    def start_auto(self):
        self.load()
        if self.page.closed or self.job or not self.auto.isChecked():
            return
        age = time.time() - self.options.get('checked', 0)
        if age < 0 or age >= 86400:
            self.begin(None, automatic=True)

    def available(self):
        return not self.page.closed and self.isVisible() and self.page._available()

    def render(self, summary, message):
        title = '软件更新' + ('   ·   ' + summary if summary else '')
        self.page.update_btn.setText(title)
        self.page.update_btn.setAccessibleName(title)
        self.message.setText(message)
        busy = self.job is not None
        self.check_btn.setVisible(not busy)
        self.cancel_btn.setVisible(busy)
        self.cancel_btn.setEnabled(busy and not self.job.stop.is_set())
        self.progress.setVisible(busy and self.release is not None)
        self.notes.setVisible(bool(self.release and self.release.notes))
        self.later_btn.setVisible(not busy and self.release is not None)
        self.action_btn.setVisible(not busy and self.release is not None)
        self.action_btn.setText('安装更新' if self.path else '下载更新')
        show = self.release and self.options.get('dismissed') != self.release.version
        self.badge.setVisible(bool(show))
        notice = '软件更新 · ' + self.release.version if show else ''
        self.tab.setToolTip(notice)
        self.tab.setAccessibleDescription(notice)

    def check(self):
        if self.available() and not self.job:
            self.begin(None, automatic=False)

    def begin(self, release, *, automatic):
        self.release = release
        self.path = None
        self.job = _Job(self.current, release, self.directory, automatic)
        if release is None:
            self.notes.clear()
            self.render('正在检查', '正在从 GitHub 检查新版…')
        else:
            self.progress.setValue(0)
            self.render('正在下载', '正在准备下载 ' + release.version + '…')
        self.job.start()
        self.timer.start(100)

    def cancel(self):
        if self.job:
            self.job.stop.set()
            self.render('正在取消', '正在取消，请稍候…')

    def poll(self):
        job = self.job
        if not job or self.page.closed:
            return
        if job.is_alive():
            if self.release and not job.stop.is_set():
                done = job.done
                percent = done * 100 // self.release.size
                self.progress.setValue(percent)
                self.message.setText(f'正在下载 {self.release.version}   ·   {percent}%   ·   '
                                     f'{done / 1048576:.1f} / {self.release.size / 1048576:.1f} MiB')
            return
        self.timer.stop()
        self.job = None
        if job.stop.is_set():
            self.render('已取消', '已取消下载，可重新下载。' if self.release else '已取消检查。')
        elif job.error:
            self.render('下载失败' if self.release else '检查失败', job.error)
        elif self.release:
            self.path = job.result
            self.render('已准备好 ' + self.release.version, '更新包已校验，可在方便时安装。')
        else:
            self.save(checked=int(time.time()))
            self.release = job.result
            if not self.release:
                self.render('已是最新版', '当前已是最新版本。')
                return
            self.notes.setPlainText(self.release.notes)
            title = self.release.version + (' 测试版' if self.release.prerelease else '')
            self.render('发现新版 ' + self.release.version,
                        f'发现 {title}   ·   Windows x64   ·   {self.release.size / 1048576:.1f} MiB')
            if job.cached:
                self.path = job.cached
                self.render('已准备好 ' + self.release.version, f'已核验本机下载的 {title}，可在方便时安装。')
            elif self.auto_download.isChecked():
                self.begin(self.release, automatic=True)

    def action(self):
        if self.job or not self.release or not self.available():
            return
        if self.path is None:
            self.begin(self.release, automatic=False)
            return
        try:
            if not self.page.host.install_update(self.release, self.path) and not self.page.closed:
                self.message.setText('已暂缓安装，旧版仍可继续使用。')
        except service.UpdateError as error:
            if not self.page.closed:
                self.path = None
                self.render('需要重新下载', str(error))
        except RuntimeError as error:
            if not self.page.closed:
                self.message.setText(str(error))

    def later(self):
        if self.release and self.available() and not self.job:
            self.save(dismissed=self.release.version)
            self.badge.hide()
            self.tab.setToolTip('')
            self.tab.setAccessibleDescription('')
            self.page.update_btn.click()
            self.page.update_btn.setFocus(Qt.OtherFocusReason)

    def shutdown(self):
        self.timer.stop()
        if self.job:
            self.job.stop.set()
            self.job = None
