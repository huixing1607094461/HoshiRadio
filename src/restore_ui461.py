"""Review a checked local archive before allowing any replacement."""
from PySide6.QtCore import QAbstractListModel, QModelIndex, Qt
from PySide6.QtWidgets import QDialog, QListView, QVBoxLayout

import archive35
from design import button, label, panel, row


class Files(QAbstractListModel):
    """Read only the visible rows, even for a large course library."""
    def __init__(self, plan, parent):
        super().__init__(parent)
        self.plan = plan

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.plan.names)

    def data(self, index, role):
        if index.isValid() and role == Qt.DisplayRole:
            i = index.row()
            if i < len(self.plan.replaced):
                return '覆盖　' + self.plan.replaced[i]
            return '新增　' + self.plan.added[i - len(self.plan.replaced)]


class RestorePreview(QDialog):
    def __init__(self, host, source, plan):
        super().__init__(host)
        self.plan = plan
        self.setAttribute(Qt.WA_DontShowOnScreen, host.testAttribute(Qt.WA_DontShowOnScreen))
        self.setWindowTitle('恢复预览')
        self.setWindowModality(Qt.WindowModal)
        self.resize(620, 440)
        layout = QVBoxLayout(self)
        frame, box = panel(18, 10)
        layout.addWidget(frame)
        box.addWidget(label('恢复到当前学习库', 'title'))
        name = label(source.name)
        name.setWordWrap(True)
        box.addWidget(name)
        self.summary = label(f'覆盖 {len(plan.replaced)} 个文件　新增 {len(plan.added)} 个文件'
                             f'　解压后 {plan.size / 1048576:.2f} MiB', 'head')
        box.addWidget(self.summary)
        self.files = QListView()
        self.files.setAccessibleName('将覆盖和新增的文件')
        self.files.setUniformItemSizes(True)
        self.files.setTextElideMode(Qt.ElideMiddle)
        self.files.setModel(Files(plan, self.files))
        box.addWidget(self.files, 1)
        warning = label('同名文件会被整份替换，不合并其中的记录。未列出的课程和文件保持不变。')
        warning.setWordWrap(True)
        box.addWidget(warning)
        if archive35.DB in plan.replaced:
            box.addWidget(label('本库收藏、复习排期及历史将随收藏库一起替换。', 'head'))
        note = label('仅恢复自己创建的可信备份。恢复前会单独保存当前学习库。完成后须重启，未保存的编辑会丢失。', 'muted')
        note.setWordWrap(True)
        box.addWidget(note)
        self.cancel_btn = button('取消', self.reject)
        self.apply_btn = button('确认恢复', self.accept)
        self.apply_btn.setAutoDefault(False)
        self.cancel_btn.setDefault(True)
        row(layout, None, self.cancel_btn, self.apply_btn)
        self.cancel_btn.setFocus()
