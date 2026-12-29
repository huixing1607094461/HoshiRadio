"""Check per-library backup settings only while the desktop app is open."""
import threading
import time

from PySide6.QtCore import QObject, QTimer
from PySide6.QtWidgets import QApplication

import rolling460


class BackupSchedule(QObject):
    def __init__(self, host):
        super().__init__(host)
        self.host = host
        self.retry_after = 0
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.check)
        self.timer.start(30_000)

    def _idle(self):
        w = self.host
        page = w.account_page
        return (not w.retired and not page.frozen and not page.restoring and not page.refreshing
                and (page.storage_panel is None or page.storage_panel.job is None)
                and not page.expiring and not page.signing_out and page.idle()
                and not QApplication.activeModalWidget() and not QApplication.activePopupWidget()
                and w.isEnabled() and w.start.isEnabled()
                and not any(job.state == '等待' for job in w.transfers)
                and not any(p.isPlaying() for p in w.today.players)
                and (w.playlist_dialog is None or not (w.playlist_dialog.isVisible() or w.playlist_dialog.background))
                and w.dictation_dialog is None
                and w.listening_dialog is None and not w.desk.isVisible())

    def notify(self, message):
        w = self.host
        w.status.setText(message)
        panel = w.account_page.backup_panel
        if panel is not None:
            panel.refresh(message)

    def check(self, manual=False):
        w = self.host
        if (w.retired or w.archiving or w.account_page.frozen
                or not manual and time.monotonic() < self.retry_after):
            return
        home = w.study_home
        try:
            config = rolling460.load(home)
        except (ValueError, OSError):
            self.notify('无法读取自动备份设置，请检查本库目录。')
            return
        if not config.days or not manual and not rolling460.due(config, time.time()):
            return
        if not self._idle():
            if manual:
                self.notify('请先暂停播放，关闭练习或播放列表，并等待当前任务完成。')
            return
        if (w.checkpoint() is False or getattr(w, 'book_dirty', False) or not w.today.save()):
            self.retry_after = time.monotonic() + 600
            self.notify('学习进度未能保存，本次自动备份已推迟。')
            return

        # Use the same write barrier as a manual archive. Always release it in
        # the UI thread, including if the worker could not be started.
        self.timer.stop()
        w.archiving = True
        w.setEnabled(False)
        w.status.setText('正在为当前学习库创建自动备份…')

        def job():
            try:
                rolling460.run(home)
            except Exception:
                w.emit('rolling', False)
            else:
                w.emit('rolling', True)
        try:
            threading.Thread(target=job, daemon=True).start()
        except RuntimeError:
            self.finished(False)

    def finished(self, success):
        w = self.host
        w.archiving = False
        w.setEnabled(True)
        self.timer.start()
        self.retry_after = 0 if success else time.monotonic() + 600
        self.notify('当前学习库已自动备份。' if success else
                    '自动备份未完成，请检查可用空间和文件权限，稍后重试。')
