"""Keyboard-accessible color choices with miniature studio previews."""
from PySide6.QtCore import Qt, QPointF, QRectF
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QRadioButton

from themes454 import THEMES, is_dark


def _studio(p, dark):
    def block(x, y, width, height, color, radius=2):
        p.setBrush(QColor(color))
        p.drawRoundedRect(QRectF(x, y, width, height), radius, radius)

    ink = '#969ec4' if dark else '#afb4d2'
    accent = '#b4abff' if dark else '#625acf'
    p.setPen(Qt.NoPen)
    block(6, 5, 120, 56, THEMES['dark' if dark else 'light'].surface, 7)
    block(13, 11, 18, 4, accent)
    block(37, 11, 31, 4, ink)
    block(13, 20, 65, 29, '#423c70' if dark else '#dfdcff', 4)
    p.setBrush(QColor(accent))
    p.drawPolygon(QPolygonF([QPointF(42, 29), QPointF(51, 34.5), QPointF(42, 40)]))
    block(13, 53, 65, 2, ink)
    block(13, 53, 26, 2, accent)
    for i, width in enumerate((28, 34, 31, 22)):
        block(85, 22 + i*9, width, 4, accent if i == 1 else ink)


class ThemeTile(QRadioButton):
    def __init__(self, key):
        super().__init__(THEMES[key].name)
        self.key = key
        self.setFixedSize(132, 90)
        self.setAccessibleName(self.text())
        self.setAccessibleDescription('用方向键切换主题，选择后立即保存。')
        self.setCursor(Qt.PointingHandCursor)

    def hitButton(self, pos):
        return self.rect().contains(pos)

    def keyPressEvent(self, event):
        key = event.key()
        steps = {Qt.Key_Left: -1, Qt.Key_Up: -1, Qt.Key_Right: 1, Qt.Key_Down: 1}
        if not event.modifiers() and (key in steps or key in (Qt.Key_Home, Qt.Key_End)):
            group = self.group().buttons()
            index = (group.index(self) + steps[key]) % len(group) if key in steps else (
                0 if key == Qt.Key_Home else -1)
            group[index].setFocus(Qt.TabFocusReason)
            group[index].click()
            event.accept()
        else:
            super().keyPressEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        _studio(p, self.key == 'dark')
        if self.key == 'system':
            p.save()
            p.setClipRect(66, 0, 66, 62)
            _studio(p, True)
            p.restore()
        dark = is_dark(self)
        accent = QColor('#c7c0ff' if dark else '#5146bf')
        edge = QColor('#656c8e' if dark else '#c9cbe0')
        selected = self.isChecked()
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(accent if selected or self.underMouse() else edge, 2 if selected else 1))
        p.drawRoundedRect(QRectF(6, 5, 120, 56), 7, 7)
        if self.hasFocus():
            p.setPen(QPen(accent, 1, Qt.DashLine))
            p.drawRoundedRect(QRectF(2, 1, 128, 88), 10, 10)
        font = self.font()
        font.setBold(selected)
        p.setFont(font)
        p.setPen(accent if selected else self.palette().windowText().color())
        p.drawText(QRectF(0, 63, 132, 24), Qt.AlignCenter, self.text())
        p.end()
