"""Small state-driven transitions. Never animate the media or move a hit target."""
import ctypes
import sys

from PySide6.QtCore import Qt, QEasingCurve, QVariantAnimation, QRectF, QEvent
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QApplication, QHBoxLayout, QSizePolicy, QStyle, QWidget

from twilight import Landscape, icon, IRIS
from themes454 import is_dark


def motion_enabled():
    # Read the desktop preference at the start of each interaction.
    if sys.platform == 'win32':
        enabled = ctypes.c_int()
        if ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(enabled), 0):
            return bool(enabled.value)
    return bool(QApplication.style().styleHint(QStyle.SH_Widget_Animate))


def transition(owner, duration, render):
    animation = QVariantAnimation(owner)
    animation.setEasingCurve(QEasingCurve.OutCubic)
    animation.setDuration(duration)
    animation.valueChanged.connect(render)
    return animation


class Navigation(QWidget):
    """One background moves between the original, independently focusable buttons."""
    def __init__(self, tabs):
        super().__init__()
        self.tabs = tabs
        self.index = 0
        self.marker = None
        self.slide = transition(self, 185, self.place)
        self.setObjectName('stationNav')
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(2)
        for tab in tabs:
            layout.addWidget(tab)

    def place(self, rect):
        self.marker = rect
        self.update()

    def select(self, index):
        target = self.tabs[index].geometry()
        self.slide.stop()
        self.index = index
        if self.marker is None or not self.isVisible() or self.marker == target or not motion_enabled():
            self.place(target)
            return
        self.slide.setStartValue(self.marker)
        self.slide.setEndValue(target)
        self.slide.start()

    def resizeEvent(self, event):
        self.slide.stop()
        self.place(self.tabs[self.index].geometry())

    def paintEvent(self, event):
        dark = is_dark(self)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor('#181c2c' if dark else '#eff0fa'))
        p.drawRoundedRect(QRectF(self.rect()), 14, 14)
        rect = QRectF(self.marker or self.tabs[self.index].geometry())
        p.setBrush(QColor('#1c353381'))
        p.drawRoundedRect(rect.translated(0, 1.6), 11, 11)
        p.setBrush(QColor('#363b58' if dark else 'white'))
        p.setPen(QPen(QColor('#50567a' if dark else '#e0dff6'), 1))
        p.drawRoundedRect(rect, 11, 11)
        p.end()


class ProgramCover(Landscape):
    """Show the resume action on hover or keyboard focus, without shifting the grid."""
    def __init__(self, palette, action, position):
        super().__init__(palette)
        self.action = action
        self.position = position
        self.play_icon = icon('play', IRIS)
        self.amount = 0.
        self.armed = False
        self.fade = transition(self, 145, self.set_amount)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(action.accessibleName())
        action.installEventFilter(self)

    def set_amount(self, value):
        self.amount = value
        self.update()

    def highlight(self, active):
        self.fade.stop()
        target = float(active)
        if not motion_enabled() or target == self.amount:
            self.set_amount(target)
            return
        self.fade.setStartValue(self.amount)
        self.fade.setEndValue(target)
        self.fade.start()

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.FocusIn, QEvent.FocusOut):
            self.highlight(event.type() == QEvent.FocusIn or self.underMouse())
        return False

    def enterEvent(self, event):
        self.highlight(True)

    def leaveEvent(self, event):
        self.highlight(self.action.hasFocus())

    def mousePressEvent(self, event):
        self.armed = event.button() == Qt.LeftButton
        if self.armed:
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        activate = self.armed and event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint())
        self.armed = False
        if activate:
            self.action.click()

    def hideEvent(self, event):
        self.fade.stop()
        self.armed = False
        self.set_amount(0.)

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self.amount:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setOpacity(self.amount)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor('#66111636'))
        p.drawRoundedRect(QRectF(self.rect()), 11, 11)
        p.translate(0, (1-self.amount)*6)
        text = '从 '+self.position+' 继续' if self.position else '开始精听'
        font = p.font()
        font.setPixelSize(13)
        font.setBold(True)
        p.setFont(font)
        width = p.fontMetrics().horizontalAdvance(text)+49
        rect = QRectF((self.width()-width)/2, (self.height()-34)/2, width, 34)
        p.setBrush(QColor('white'))
        p.drawRoundedRect(rect, 17, 17)
        self.play_icon.paint(p, int(rect.x()+12), int(rect.y()+9), 16, 16)
        p.setPen(QColor('#35327c'))
        p.drawText(rect.adjusted(34,0,-12,0), Qt.AlignCenter, text)
        p.end()


class ResumeLine(QWidget):
    """Compact progress for the banner, independent of learned sentence count."""
    def __init__(self):
        super().__init__()
        self.ratio = 0
        self.setFixedSize(262, 6)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor('#48ffffff'))
        p.drawRoundedRect(QRectF(0,1,self.width(),4), 2, 2)
        if self.ratio:
            width = max(4, round(self.width()*min(1, self.ratio)))
            gradient = QLinearGradient(0,0,width,0)
            for stop, color in [(0,'#ef95ef'),(.52,'#90ceff'),(1,'#7bffe6')]:
                gradient.setColorAt(stop,QColor(color))
            p.setBrush(gradient)
            p.drawRoundedRect(QRectF(0,1,width,4),2,2)
        p.end()
