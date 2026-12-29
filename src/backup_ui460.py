"""Manual archives and an opt-in backup schedule for the current study library."""
from datetime import datetime

from PySide6.QtCore import QSignalBlocker, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QVBoxLayout, QWidget

import rolling460
from account_ui import ProfileLabel
from design import Choice, Percent, button, label, panel, row


class BackupPanel(QWidget):
    def __init__(self, host):
        super().__init__()
        self.host, self.home = host, host.study_home
        self.saved = None
        self.setAccessibleName('备份与恢复')
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        manual, controls = panel(16)
        layout.addWidget(manual)
        self.backup_btn = button('备份学习数据', lambda: self.archive(False), '', 'archive')
        self.restore_btn = button('恢复备份', lambda: self.archive(True))
        row(controls, label('手动备份与恢复', 'head'), None, self.backup_btn, self.restore_btn)
        notice = label('备份包未加密，含本库课程记录、笔记、收藏和词库。不含原片、下载文件或账号凭据。', 'muted')
        notice.setWordWrap(True)
        controls.addWidget(notice)

        auto, controls = panel(16, 10)
        layout.addWidget(auto)
        self.state = label('', 'tag')
        self.last = label('', 'muted')
        row(controls, label('自动备份', 'head'), self.state, None, self.last)
        note = label('软件在本机运行且空闲时，按计划备份当前学习库。各库独立设置，手动备份不参与轮换。', 'muted')
        note.setWordWrap(True)
        controls.addWidget(note)
        self.days = Choice()
        self.days.setAccessibleName('自动备份频率')
        for days, title in ((0, '关闭'), (1, '每天'), (3, '每 3 天'), (7, '每 7 天')):
            self.days.addItem(title, days)
        self.keep = Percent()
        self.keep.setRange(1, 10)
        self.keep.setSuffix(' 份')
        self.keep.setAccessibleName('自动备份保留份数')
        self.save_btn = button('保存设置', self.save, 'go')
        self.run_btn = button('立即执行一次', self.run)
        self.run_btn.setToolTip('启用并保存计划后，可立即生成一份自动备份。')
        row(controls, label('备份频率'), self.days, label('保留最近'), self.keep,
            None, self.save_btn, self.run_btn, gap=12)
        self.directory = ProfileLabel('muted')
        self.open_btn = button('打开目录', self.open_directory)
        row(controls, label('保存位置'), self.directory, self.open_btn, gap=12).setStretch(1, 1)
        self.message = label('', 'muted')
        self.message.setWordWrap(True)
        controls.addWidget(self.message)
        self.days.currentIndexChanged.connect(self.changed)
        self.keep.valueChanged.connect(self.changed)

    def _available(self):
        w = self.host
        return (self.isVisible() and self.home == w.study_home and not w.retired and not w.archiving
                and not w.account_page.frozen and w.current_page() == 'account')

    def refresh(self, message=''):
        if self.home != self.host.study_home or self.host.retired:
            return
        pending = self.isVisible() and self.saved is not None and self.saved != self.options()
        try:
            settings = rolling460.load(self.home)
        except (OSError, ValueError):
            self.state.setText('暂不可用')
            self.last.clear()
            self.directory.display('')
            self.days.setEnabled(False)
            self.keep.setEnabled(False)
            self.save_btn.setEnabled(False)
            self.run_btn.setEnabled(False)
            self.message.setText('无法读取自动备份设置，请检查权限后重新展开。')
            return
        self.days.setEnabled(True)
        self.keep.setEnabled(True)
        self.saved = settings.days, settings.keep
        if not pending:
            with QSignalBlocker(self.days), QSignalBlocker(self.keep):
                self.days.setCurrentIndex(self.days.findData(settings.days))
                self.keep.setValue(settings.keep)
        schedule = self.days.itemText(self.days.findData(settings.days))
        self.state.setText(f'{schedule} · 保留 {settings.keep} 份' if settings.days else '已关闭')
        try:
            stamp = datetime.fromtimestamp(settings.last).strftime('%Y-%m-%d %H:%M:%S') if settings.last else '暂无'
        except (OSError, OverflowError, ValueError):
            stamp = '时间不可用'
        self.last.setText('最近成功　' + stamp)
        try:
            self.directory.display(str(rolling460.directory(self.home)))
        except (OSError, ValueError):
            self.directory.display('目录不可用，请检查本机路径和权限。')
        self.changed()
        if message:
            self.message.setText(message)

    def options(self):
        return self.days.currentData(), self.keep.value()

    def changed(self):
        pending = self.options() != self.saved
        self.save_btn.setEnabled(pending)
        self.run_btn.setEnabled(not pending and bool(self.days.currentData()))
        if pending:
            self.message.setText('设置尚未保存，收起会放弃更改。')
        elif self.days.currentData():
            self.message.setText('立即执行也按保留份数轮换。')
        else:
            self.message.setText('选择频率并保存，即可开启自动备份。')

    def save(self):
        if not self._available():
            return
        try:
            rolling460.save(self.home, *self.options())
        except (OSError, ValueError, RuntimeError):
            self.message.setText('设置未保存，请检查本库配置和写入权限。')
            return
        self.refresh('设置已保存。')

    def run(self):
        if self._available() and self.run_btn.isEnabled():
            self.host.run_rolling_backup(manual=True)

    def archive(self, restoring):
        if self._available():
            self.host.archive(restoring)

    def open_directory(self):
        if not self._available():
            return
        try:
            path = rolling460.directory(self.home)
            if not path.is_dir():
                self.message.setText('首次自动备份成功后即可打开目录。')
                return
            if QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
                self.changed()
                return
        except (OSError, ValueError):
            pass
        self.message.setText('无法打开目录，请检查路径和权限。')
