"""Choose a new location for all libraries or clean redundant caches in one."""
from collections import Counter
from html import escape
import os
from pathlib import Path
import threading

from PySide6.QtCore import QAbstractListModel, QModelIndex, Qt, Signal
from PySide6.QtWidgets import QDialog, QFileDialog, QFrame, QLineEdit, QListView, QMessageBox, QVBoxLayout

import cache462
from design import button, label, panel, row
from resource_ui import amount
from storage_paths import StudyLocationError, check_relocation, local_folder


MOVE_HINT = '访客和所有账号的资料会一起迁移。迁移成功后，软件将自动删除已核对的旧副本，释放原盘空间。'


def move_destination(host, parent):
    """Preview only. Skip even empty folders and dangling links owned by others."""
    program = host.account_page.program_home
    local_folder(parent)
    if parent.is_relative_to(program) or parent.is_relative_to(host.guest_home):
        raise StudyLocationError('请在程序和当前学习资料目录之外选择上级文件夹。')
    name = 'HoshiRadio-学习资料-' + host.version_tag.text()
    for number in range(1, 1001):
        target = parent / (name if number == 1 else f'{name}-{number}')
        if not os.path.lexists(target):
            check_relocation(program, host.guest_home, target)
            return target
    raise StudyLocationError('此处同名目录过多，请选择其他位置。')


class Files(QAbstractListModel):
    def __init__(self, parent, items=(), *, titles=None):
        super().__init__(parent)
        self.readonly = titles is not None
        self.reset(items, titles)

    def reset(self, items, titles=None):
        self.beginResetModel()
        self.items = items
        if titles is None:
            names = {x.lesson: ' '.join(x.title.split()) or '未命名节目' for x in items}
            counts = Counter(names.values())
            titles = {k: f'{i} · {v}' if counts[v] > 1 else v
                      for i, (k, v) in enumerate(names.items(), 1)}
        self.titles = titles
        self.checked = set()
        self.size = 0
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.items)

    def flags(self, index):
        flags = super().flags(index)
        return flags if self.readonly else flags | Qt.ItemIsUserCheckable

    def data(self, index, role):
        if not index.isValid():
            return
        i = index.row()
        if role == Qt.CheckStateRole and not self.readonly:
            return Qt.Checked if i in self.checked else Qt.Unchecked
        if role in (Qt.DisplayRole, Qt.ToolTipRole, Qt.AccessibleTextRole):
            item = self.items[i]
            text = f'{item.kind}　{item.name}　{amount(item.size)}　{self.titles[item.lesson]}'
            if role == Qt.DisplayRole:
                return text
            text += f'　·　{item.lesson}'
            return '<span>' + escape(text) + '</span>' if role == Qt.ToolTipRole else text

    def setData(self, index, value, role):
        if self.readonly or role != Qt.CheckStateRole or not index.isValid():
            return False
        i = index.row()
        checked = value in (Qt.Checked, Qt.Checked.value)
        if checked != (i in self.checked):
            if checked:
                self.checked.add(i)
                self.size += self.items[i].size
            else:
                self.checked.remove(i)
                self.size -= self.items[i].size
            self.dataChanged.emit(index, index, [role])
        return True


class Confirm(QDialog):
    def __init__(self, host, summary, items, titles):
        super().__init__(host)
        self.setAttribute(Qt.WA_DontShowOnScreen, host.testAttribute(Qt.WA_DontShowOnScreen))
        self.setWindowTitle('确认清理所选缓存')
        self.resize(680, min(390, 215 + 30 * len(items)))
        layout = QVBoxLayout(self)
        frame, box = panel(16)
        layout.addWidget(frame)
        box.addWidget(label(summary, 'head'))
        files = QListView()
        files.setAccessibleName('本次将删除的缓存')
        files.setUniformItemSizes(True)
        files.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        files.setModel(Files(files, items, titles=titles))
        box.addWidget(files)
        warning = label('将永久删除以上重复缓存，无法撤销。已变动或仍需使用的文件会跳过。')
        warning.setWordWrap(True)
        box.addWidget(warning)
        self.cancel_btn = button('取消', self.reject)
        self.apply_btn = button('确认清理', self.accept)
        self.apply_btn.setAutoDefault(False)
        self.cancel_btn.setDefault(True)
        row(layout, None, self.cancel_btn, self.apply_btn)
        self.cancel_btn.setFocus()


class StoragePanel(QFrame):
    finished = Signal(object, object)

    def __init__(self, host):
        super().__init__()
        self.host, self.home = host, host.study_home
        self.library = '访客库' if self.home == host.account_page.home else '当前账号库'
        self.job = self.confirm = None
        self.worker_lock = threading.Lock()
        self.cleaning = False
        self.finished.connect(self.complete)
        self.setObjectName('panel')
        self.setAccessibleName('存储管理')
        box = QVBoxLayout(self)
        box.setContentsMargins(16, 14, 16, 14)
        box.setSpacing(10)
        for title, path in (('程序与模型', host.account_page.program_home),
                            ('学习资料', host.guest_home)):
            location = QLineEdit(str(path))
            location.setAccessibleName(title + '目录')
            location.setReadOnly(True)
            location.setFocusPolicy(Qt.ClickFocus)  # Keep Tab on the existing scan controls.
            location.setCursorPosition(0)
            row(box, label(title), location).setStretch(1, 1)
        self.move_status = label(MOVE_HINT, 'muted')
        self.move_status.setWordWrap(True)
        move_row = row(box, self.move_status)
        move_row.setStretch(0, 1)
        self.summary = label('', 'head')
        self.refresh_btn = button('重新扫描', self.refresh)
        row(box, label(self.library, 'tag'), self.summary, None, self.refresh_btn)
        # SectionButton builds the tab chain in child order. Keep refresh first.
        self.move_btn = button('更改学习资料位置', self.choose_move)
        self.move_btn.setAccessibleName(self.move_btn.text())
        self.move_btn.setAccessibleDescription(MOVE_HINT)
        move_row.addWidget(self.move_btn)
        note = label('只列出与正式结果重复的缓存。保护原片、原声、校正、笔记、个人设置、备份和未完成的断点。', 'muted')
        note.setWordWrap(True)
        box.addWidget(note)
        self.files = QListView()
        self.files.setAccessibleName('可清理缓存，方向键移动，空格勾选或取消')
        self.files.setUniformItemSizes(True)
        self.files.setSpacing(4)
        self.files.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.files.setStyleSheet('QListView::indicator:unchecked {border:1px solid #8188a5; border-radius:2px}')
        self.model = Files(self.files)
        self.files.setModel(self.model)
        self.model.dataChanged.connect(self.selection_changed)
        box.addWidget(self.files)
        self.selection = label('')
        self.clean_btn = button('清理所选…', self.ask)
        row(box, self.selection, None, self.clean_btn)
        self.message = label('', 'muted')
        self.message.setWordWrap(True)
        box.addWidget(self.message)

    def active(self):
        w = self.host
        return not w.retired and self.isVisible() and self.home == w.study_home and w.account_page._available()

    def choose_move(self):
        if self.confirm or self.cleaning or not self.active():
            return
        if self.job:
            self.move_status.setText('请等待缓存扫描结束，或先点「取消扫描」。')
            return
        if not self.host.backup_schedule._idle():
            self.move_status.setText('请暂停播放、关闭练习窗口，等待导入、下载或备份完成后再迁移。')
            return
        self.move_status.setText(MOVE_HINT)
        source = self.host.guest_home
        folder = QFileDialog.getExistingDirectory(self, '选择新学习资料的上级文件夹', str(source.parent))
        if not folder or not self.active() or self.host.guest_home != source:
            return
        try:
            target = move_destination(self.host, Path(folder))
            if not self.confirm_move(source, target) or not self.active() or self.host.guest_home != source:
                return
            if os.path.lexists(target):
                raise StudyLocationError('新目录已被占用。请重新选择位置，原资料已保留。')
            import study_move468
            self.move_status.setText('正在保存进度，准备迁移学习资料…')
            study_move468.request_move(self.host, target)
        except (ValueError, RuntimeError) as error:
            self.move_status.setText(str(error))
        except OSError:
            self.move_status.setText('无法访问目录，请检查磁盘连接和写入权限，再重新选择。')

    def confirm_move(self, source, target):
        self.confirm = dialog = QMessageBox(self)
        dialog.setAttribute(Qt.WA_DontShowOnScreen, self.host.testAttribute(Qt.WA_DontShowOnScreen))
        dialog.setWindowTitle('更改学习资料位置')
        dialog.setTextFormat(Qt.PlainText)
        dialog.setText('迁移访客和所有账号的学习资料，并清理旧副本？')
        dialog.setInformativeText(
            f'当前位置\n{source}\n\n新位置\n{target}\n\n'
            '软件会保存进度，复制课程、下载视频、笔记、收藏和复习记录等资料。请选择私密目录，并保持磁盘连接。\n\n'
            '迁移成功后，软件将自动删除本次已核对的旧副本，释放原盘空间，然后重新打开。删除不经过回收站。'
            '被占用、已变化或无法核对的文件会保留。\n\n'
            '程序、模型、外部原片、所有备份和登录凭据留在原处。下次启动可能需要重新登录。')
        dialog.setStandardButtons(QMessageBox.Ok | QMessageBox.Cancel)
        dialog.button(QMessageBox.Ok).setText('迁移并清理旧副本')
        dialog.button(QMessageBox.Cancel).setText('取消')
        dialog.setDefaultButton(QMessageBox.Cancel)
        try:
            return dialog.exec() == QMessageBox.Ok
        finally:
            self.confirm = None
            dialog.deleteLater()

    def selection_changed(self):
        n = len(self.model.checked)
        self.selection.setText(f'已勾选 {n} 项　预计释放 {amount(self.model.size)}' if n else
                               '勾选要清理的文件，可用空格键切换。')
        self.clean_btn.setEnabled(bool(n))

    def display(self, items):
        self.model.reset(items)
        self.files.setVisible(bool(items))
        self.selection.setVisible(bool(items))
        self.clean_btn.setVisible(bool(items))
        self.selection_changed()
        if items:
            self.files.setFixedHeight(10 + min(len(items), 5) * (self.files.sizeHintForRow(0) + 8))
            self.files.setCurrentIndex(self.model.index(0))
        self.summary.setText(f'可清理 {len(items)} 项　共 {amount(sum(x.size for x in items))}'
                             if items else '暂无可清理的重复缓存')
        self.refresh_btn.setText('重新扫描')
        self.host.account_page._reveal(self.host.account_page.storage_btn, self.host.account_page.storage_box)

    def cancel(self):
        if self.job is not None and not self.cleaning:
            self.job.set()
            self.job = None

    def collapse(self):
        if self.confirm:
            self.confirm.reject()
        self.move_status.setText(MOVE_HINT)
        self.cancel()
        self.model.reset(())
        self.hide()

    def refresh(self):
        if self.cleaning or self.confirm or not self.active():
            return
        if self.job:
            self.cancel()
            self.refresh_btn.setText('重新扫描')
            self.summary.setText('已取消扫描')
        else:
            self.scan()

    def scan(self, message=''):
        if not self.active() or self.cleaning or self.confirm:
            return
        self.cancel()
        self.display(())
        self.summary.setText('正在核对重复缓存…')
        self.refresh_btn.setText('取消扫描')
        self.message.setText(message or '按文件大小估算，实际可用空间变化可能不同。')
        self.start(())

    def ask(self):
        if self.job or self.confirm or not self.model.checked or not self.active():
            return
        if not self.host.backup_schedule._idle():
            self.message.setText('请暂停播放，等待导入、下载或备份结束后重试。')
            return
        items = tuple(self.model.items[i] for i in sorted(self.model.checked))
        self.confirm = dialog = Confirm(self.host, self.library + '　' + self.selection.text(),
                                        items, self.model.titles)

        def decided(accepted):
            self.confirm = None
            dialog.deleteLater()
            if not accepted or not self.active():
                return
            if not self.host.backup_schedule._idle():
                self.message.setText('本库正忙，尚未清理。请稍后重试。')
                return
            self.cleaning = self.host.archiving = True
            self.host.setEnabled(False)
            self.message.setText('正在复核并清理已勾选的缓存…')
            self.start(items)

        dialog.finished.connect(decided)
        dialog.open()

    def start(self, items):
        self.job = stop = threading.Event()
        home = self.home

        def work():
            try:
                # A quick collapse and reopen must not race the canceled scan's library lock.
                with self.worker_lock:
                    if stop.is_set():
                        return
                    result = cache462.clean(home, items) if items else cache462.scan(home, stop)
            except Exception:
                result = None
            if not stop.is_set():
                self.finished.emit(stop, result)

        try:
            threading.Thread(target=work, daemon=True).start()
        except RuntimeError:
            self.complete(stop, None)

    def complete(self, stop, result):
        if stop is not self.job:
            return
        self.job = None
        if self.cleaning:
            self.cleaning = self.host.archiving = False
            self.host.setEnabled(True)
            if self.host.retired or self.home != self.host.study_home:
                return
            shelf = self.host.shelf
            shelf.stopped_search()
            shelf.search_index.clear()
            shelf.message.setText('缓存已复核，请重新搜索。')
            message = ('清理未完成，请检查权限后重试。' if result is None else
                       f'已清理 {result.removed} 项（{amount(result.size)}），跳过 {result.skipped} 项。')
            self.scan(message + '请重新搜索台词。')
        elif self.active():
            self.display(result or ())
            if result is None:
                self.summary.setText('扫描未完成，请检查权限后重试。')
