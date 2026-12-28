"""A sleep deadline independent of playback and a compact background transport."""
import time

from PySide6.QtCore import QObject, QTimer, Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QWidget

from design import button


class SleepTimer(QObject):
    expired = Signal()
    changed = Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self._deadline = None
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self._tick)

    def arm(self, ms):
        if type(ms) is not int or ms < 0:
            raise ValueError('定时时长无效')
        self._deadline = round(time.monotonic() * 1_000_000_000) + ms * 1_000_000
        self._tick()

    def cancel(self):
        if self._deadline is not None:
            self.timer.stop()
            self._deadline = None
            self.changed.emit()

    def remaining(self) -> int | None:
        if self._deadline is None:
            return None
        ns = self._deadline - round(time.monotonic() * 1_000_000_000)
        return max(0, (ns + 999_999) // 1_000_000)

    def check(self) -> bool:
        """Also check before starting audio, since a queued timeout may arrive late."""
        if self.remaining() != 0:
            return False
        self.timer.stop()
        self._deadline = None
        self.expired.emit()
        if self._deadline is None:  # A listener may already have armed a new deadline.
            self.changed.emit()
        return True

    def _tick(self):
        # Recompute from the active deadline on every wakeup, even after a reset.
        ms = self.remaining()
        if ms is None:
            return
        if not ms:
            self.check()
            return
        self.timer.start((ms - 1) % 1000 + 1)
        self.changed.emit()


class BackgroundBar(QWidget):
    """Show position and time only, keeping titles and answers out of other pages."""

    def __init__(self, w):
        super().__init__(w)
        self.dialog = None
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self.setStyleSheet('QPushButton{padding:4px 9px;border-radius:7px;font-size:13px}')
        self.open_button = button('原声', symbol='wave')
        self.open_button.setToolTip('打开原声播放列表')
        self.toggle = button('暂停', style='go')
        self.stop_button = button('停止')
        self.stop_button.setToolTip('停止后台原声并取消定时')
        for action in (self.open_button, self.toggle, self.stop_button):
            action.setFocusPolicy(Qt.TabFocus)
            layout.addWidget(action)
        self.hide()

    def bind(self, dialog):
        if self.dialog is dialog:
            return
        if self.dialog is not None:
            self.dialog.changed.disconnect(self.sync)
            self.dialog.sleep.changed.disconnect(self.sync)
            self.open_button.clicked.disconnect(self.dialog.reopen)
            self.toggle.clicked.disconnect(self.dialog.toggle_play)
            self.stop_button.clicked.disconnect(self.dialog.stop)
        self.dialog = dialog
        dialog.changed.connect(self.sync)
        dialog.sleep.changed.connect(self.sync)
        self.open_button.clicked.connect(dialog.reopen)
        self.toggle.clicked.connect(dialog.toggle_play)
        self.stop_button.clicked.connect(dialog.stop)
        self.sync()

    def sync(self):
        d = self.dialog
        if (d is None or not d.background or d.item is None
                or d.state not in ('playing', 'waiting', 'loading')):
            self.setEnabled(False)
            self.hide()
            return
        text = f'原声  {d.list.currentRow()+1}/{len(d.items)}'
        ms = d.sleep.remaining()
        if ms is not None:
            minutes, seconds = divmod((ms+999)//1000, 60)
            text += f'  ·  定时 {minutes:02d}:{seconds:02d}'
        self.open_button.setText(text)
        self.setEnabled(True)
        self.toggle.setEnabled(d.state != 'loading')
        self.toggle.setText('加载中' if d.state == 'loading' else '继续' if d.paused else '暂停')
        self.show()
