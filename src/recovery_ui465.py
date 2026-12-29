"""Review interrupted work in the current library. Opening never starts a job."""
from html import escape

from PySide6.QtCore import QSignalBlocker, Qt, QTimer
from PySide6.QtWidgets import (QDialog, QListWidget, QListWidgetItem, QMessageBox,
                               QSizePolicy, QVBoxLayout)

from design import button, label, panel, row
import taskstore465 as store


_KINDS = {'analysis': '节目分析', 'download': '下载', 'ai': 'AI 讲解'}
_FEES = '只请求尚未保存的句子。中断前可能已经发送过请求，再次发送可能重复计费。'
_CHANGED = '任务、来源或参数已有变化。请重新核对后再操作。'


class RecoveryDialog(QDialog):
    def __init__(self, host):
        super().__init__(host)
        self.host, self.home = host, host.study_home
        self.busy = False
        self.setAttribute(Qt.WA_DontShowOnScreen, host.testAttribute(Qt.WA_DontShowOnScreen))
        self.setWindowModality(Qt.WindowModal)
        self.setWindowTitle('恢复未完成的任务')
        self.resize(720, 520)
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(10)
        self.summary = label('', 'tag')
        self.refresh_btn = button('重新核对', lambda: self.refresh())
        row(root, label('未完成的任务', 'title'), self.summary, None, self.refresh_btn)
        root.addWidget(label('仅显示当前学习库的记录。选择一项核对，确认后才会启动。', 'muted'))
        self.items = QListWidget()
        self.items.setAccessibleName('选择要核对的未完成任务')
        self.items.setUniformItemSizes(True)
        self.items.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.items.setTextElideMode(Qt.ElideRight)
        self.items.currentRowChanged.connect(self.select)
        root.addWidget(self.items, 1)
        frame, box = panel(14, 8)
        root.addWidget(frame)
        self.detail = label('')
        self.hint = label('', 'muted')
        self.message = label('', 'muted')
        for text in (self.detail, self.hint, self.message):
            text.setWordWrap(True)
            text.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        box.addWidget(self.detail)
        box.addWidget(self.hint)
        root.addWidget(self.message)
        self.drop_btn = button('移除记录', lambda: self.act('移除记录'), 'ghost')
        self.cancel_btn = button('取消', self.reject)
        self.redo_btn = button('重新开始', lambda: self.act('重新开始'))
        self.resume_btn = button('继续任务', lambda: self.act('继续任务'), 'go')
        row(root, self.drop_btn, None, self.cancel_btn, self.redo_btn, self.resume_btn)
        for action in (self.refresh_btn, self.drop_btn, self.redo_btn, self.resume_btn):
            action.setAutoDefault(False)
        self.cancel_btn.setDefault(True)
        self.cancel_btn.setFocus()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.fill_next)
        self.refresh()

    def current(self):
        item = self.items.currentItem()
        return item.data(Qt.UserRole) if item else None

    def same_library(self):
        w = self.host
        return (not w.retired and not w.account_page.frozen and not w.account_page.expiring
                and self.home == w.study_home)

    def refresh(self, message=''):
        self.timer.stop()
        key = self.current()
        self.records = store.records(self.home) if self.same_library() else {}
        self.summary.setText(f'{len(self.records)} 项')
        self.checks = {}
        self.next_row = 0
        with QSignalBlocker(self.items):
            self.items.clear()
            selected = 0
            for i, name in enumerate(self.records):
                if name == key:
                    selected = i
                item = QListWidgetItem(_KINDS[name.partition('-')[0]] + '　核对中…')
                item.setData(Qt.UserRole, name)
                self.items.addItem(item)
            self.items.setCurrentRow(selected)
        self.select()
        self.message.setText(message)
        if self.records:
            self.timer.start(0)

    def inspect(self, item):
        key = item.data(Qt.UserRole)
        if key not in self.checks:
            checked = store.describe(self.host, key, self.records[key])
            title, _, resume, redo = checked
            action = '可继续' if resume else '可重做' if redo else '需核对'
            kind = _KINDS[key.partition('-')[0]]
            caption = title if title.startswith(kind) else f'{kind} · {title}'
            text = f'{action}　{caption}'
            item.setText(text)
            item.setToolTip('<span>' + escape(text) + '</span>')
            self.checks[key] = checked
        return self.checks[key]

    def fill_next(self):
        # Source checks can involve disk reads. Give the selected item priority.
        if not self.isVisible() or not self.same_library() or self.next_row >= self.items.count():
            self.timer.stop()
            return
        self.inspect(self.items.item(self.next_row))
        self.next_row += 1

    def select(self):
        key = self.current()
        self.message.clear()
        resume = redo = False
        detail = '当前没有可读取的未完成任务。'
        hint = ''
        if key and self.same_library():
            _, detail, resume, redo = self.inspect(self.items.currentItem())
            if key.startswith('ai-') and (resume or redo):
                hint = ('继续沿用原参数，重新开始使用当前设置。' if '重复计费' in detail else _FEES)
            elif key.startswith('download-') and not self.records[key].get('page'):
                hint = 'MP4 直链不会保存。请在任务队列的链接框中重贴一条原链接，或从原入口下载。'
        self.detail.setText(detail)
        self.hint.setVisible(bool(hint))
        self.hint.setText(hint)
        self.drop_btn.setEnabled(bool(key) and self.same_library())
        self.resume_btn.setEnabled(resume)
        self.redo_btn.setEnabled(redo)

    def unchanged(self, key, dropping):
        if not self.same_library() or not self.isVisible() or key != self.current():
            return False
        data = self.records[key]
        if store.records(self.home).get(key) != data:
            return False
        return dropping or store.describe(self.host, key, data) == self.checks[key]

    def act(self, action):
        key = self.current()
        if self.busy or not key or not self.isVisible():
            return
        dropping, redo = action == '移除记录', action == '重新开始'
        if not self.unchanged(key, dropping):
            self.refresh(_CHANGED)
            return
        data = self.records[key]
        checked = self.checks[key]
        title, detail, can_resume, can_redo = checked
        if not dropping and not (can_redo if redo else can_resume):
            return
        ai = key.startswith('ai-') and not dropping
        cfg = self.host.reader.cfg() if ai else None
        if dropping:
            notice = '仅移除这条任务记录。保留原片、下载文件、已有断点和学习资料。'
        else:
            notice = self.hint.text() if ai else '请确认来源与参数无误。'
        description = escape(detail).replace('\n', '<br>')
        text = f'<p>{action}「{escape(title)}」？</p><p>{description}</p><p>{notice}</p>'
        self.busy = True
        try:
            choice = QMessageBox.question(self, '确认' + action, text,
                                          QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if choice != QMessageBox.Yes or not self.same_library() or not self.isVisible():
                return
            if (data != self.records.get(key) or checked != self.checks.get(key)
                    or not self.unchanged(key, dropping) or (ai and cfg != self.host.reader.cfg())):
                self.refresh(_CHANGED)
                return
            if dropping:
                ok = store.drop(self.home, key, expected=data)
                self.refresh('记录已移除，文件均已保留。' if ok else '未能移除记录，请重新核对。')
                return
            # Release window modality before the normal import or learning flow takes over.
            self.hide()
            if store.resume(self.host, key, data, redo=redo):
                self.accept()
            elif self.same_library():
                self.show()
                self.refresh('未能启动，请核对来源、当前任务和参数后重试。')
            else:
                self.reject()
        finally:
            self.busy = False
