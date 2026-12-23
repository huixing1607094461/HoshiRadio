"""Playback keys and download feedback for the main window."""
from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import (
    QAbstractSpinBox, QApplication, QComboBox, QLabel, QLineEdit,
    QPlainTextEdit, QProgressBar, QTextEdit, QVBoxLayout, QWidget,
)


class PlaybackKeys(QObject):
    def __init__(self, window):
        super().__init__(window)
        QApplication.instance().installEventFilter(self)

    def eventFilter(self, obj, event):
        kind = event.type()
        if kind not in (QEvent.KeyPress, QEvent.KeyRelease, QEvent.ShortcutOverride):
            return False
        key = event.key()
        if (event.modifiers() != Qt.NoModifier or key not in
                (Qt.Key_Space, Qt.Key_Up, Qt.Key_Down, Qt.Key_Left, Qt.Key_Right)):
            return False
        w = self.parent()
        if w.pages.currentIndex()!=1:return False
        if (not isinstance(obj, QWidget) or obj.window() is not w
                or QApplication.activeModalWidget() or QApplication.activePopupWidget()):
            return False
        # An editor can ignore an arrow and propagate it to its parents.
        # Only handle the first delivery, never its propagated copies.
        if obj is not w.focusWidget() and not (obj is w and w.focusWidget() is None):
            return False
        if isinstance(obj, (QLineEdit, QComboBox, QAbstractSpinBox, QPlainTextEdit, QTextEdit)):
            return False
        event.accept()
        if kind != QEvent.KeyPress:
            return True
        if key in (Qt.Key_Up, Qt.Key_Down):
            w.vol.setValue(w.vol.value() + (5 if key == Qt.Key_Up else -5))
        elif not event.isAutoRepeat() and not w.downloading:
            if key == Qt.Key_Space:
                w.toggle_video()
            elif w.start.isEnabled() and w.cues:
                w.step(-1 if key == Qt.Key_Left else 1)
        return True


class DownloadPanel(QWidget):
    def __init__(self):
        super().__init__()
        self.setStyleSheet("""
            QWidget { background:#14263b; color:#e4f3ff; }
            QProgressBar { background:#304961; border:0; border-radius:5px; }
            QProgressBar::chunk { background:#49d4b7; border-radius:5px; }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 12, 28, 12)
        layout.addStretch()
        self.stage = QLabel()
        self.stage.setStyleSheet('font-size:13pt;font-weight:bold')
        self.bar = QProgressBar()
        self.bar.setFixedHeight(11)
        self.bar.setTextVisible(False)
        self.bar.setAccessibleName('视频下载总进度')
        self.detail = QLabel()
        self.detail.setStyleSheet('color:#bbd4eb')
        for item in (self.stage, self.bar, self.detail):
            layout.addWidget(item)
        layout.addStretch()

    def waiting(self, stage):
        self.stage.setText(stage)
        self.bar.setRange(0, 0)
        self.detail.setText('请稍候…')

    def transfer(self, label, received, total):
        self.stage.setText('正在下载  ·  ' + label)
        if total:
            percent = min(100, received * 100 // total)
            self.bar.setRange(0, 100)
            self.bar.setValue(percent)
            self.detail.setText(f'{percent}%     {received/1e6:.1f} / {total/1e6:.1f} MB')
        else:
            self.bar.setRange(0, 0)
            self.detail.setText(f'已下载 {received/1e6:.1f} MB  ·  总大小待确认')
