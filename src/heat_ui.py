"""A keyboard-accessible month of local study time."""
from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtWidgets import QGridLayout, QSizePolicy, QVBoxLayout, QWidget

from design import button, label, row
from heat441 import COLORS, LABELS, level, month_cells
from shelf import stamp


_STEPS = {Qt.Key_Left: -1, Qt.Key_Right: 1, Qt.Key_Up: -7, Qt.Key_Down: 7}
_STYLE = """
    QPushButton, QPushButton:checked {
        background:%s;color:#252945;font-size:13px;padding:1px;
        border:2px solid transparent;border-radius:7px}
    QPushButton:hover {border-color:#877ddd}
    QPushButton:checked {border-color:#5146bf;font-weight:700}
    QPushButton:focus {border:2px dashed #332d82}
    QPushButton:disabled {background:#fafafd;color:#9fa4b8}
"""


class HeatCalendar(QWidget):
    chosen = Signal(object)

    def __init__(self):
        super().__init__()
        self.setAccessibleName('每日有效时长，方向键在本月内选日')
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(7)
        grid = QGridLayout()
        grid.setSpacing(4)
        layout.addLayout(grid, 1)
        for col, name in enumerate('一二三四五六日'):
            grid.addWidget(label('周'+name, 'muted'), 0, col, Qt.AlignCenter)
            grid.setColumnStretch(col, 1)
        self.buttons = {}
        self._cells = []
        for i in range(42):
            b = button('')
            b.setAutoDefault(False)
            b.setCheckable(True)
            b.setAutoExclusive(True)
            b.setMinimumSize(74, 30)
            size = QSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
            size.setRetainSizeWhenHidden(True)
            b.setSizePolicy(size)
            b.clicked.connect(self._choose)
            b.installEventFilter(self)
            self._cells.append(b)
            grid.addWidget(b, 1+i//7, i%7)
            grid.setRowStretch(1+i//7, 1)
        legend = row(layout, label('分钟', 'muted'), gap=4)
        for name, color in zip(LABELS, COLORS):
            key = label(name)
            key.setAlignment(Qt.AlignCenter)
            key.setStyleSheet(f'background:{color};color:#252945;font-size:12px;'
                              'padding:4px 8px;border-radius:6px')
            legend.addWidget(key)
        legend.addStretch()
        legend.addWidget(label('「评」有评分、无时长，也计入连续学习', 'muted'))
        self.clear()

    def _choose(self):
        self.chosen.emit(self.sender().day)

    def eventFilter(self, b, event):
        if event.type() == QEvent.KeyPress and b.isEnabled():
            key = event.key()
            if key in _STEPS:
                i = self._cells.index(b) + _STEPS[key]
                if 0 <= i < len(self._cells) and self._cells[i].isEnabled():
                    self._cells[i].setFocus(Qt.OtherFocusReason)
                    self._cells[i].click()
                return True
            if key in (Qt.Key_Return, Qt.Key_Enter):
                b.click()
                return True
        return False

    @staticmethod
    def _blank(b):
        b.hide()
        b.setEnabled(False)
        b.day = None
        b.setText('')
        b.setToolTip('')
        b.setAccessibleName('')
        if b.isChecked():
            b.setAutoExclusive(False)
            b.setChecked(False)
            b.setAutoExclusive(True)
        if b.styleSheet():
            b.setStyleSheet('')

    def clear(self):
        self.buttons.clear()
        for b in self._cells:
            self._blank(b)

    def show_month(self, selected, today, report):
        focused = any(b.hasFocus() for b in self._cells)
        self.buttons.clear()
        for b, day in zip(self._cells, month_cells(selected)):
            if day is None:
                self._blank(b)
                continue
            b.day = day
            b.show()
            b.setEnabled(day <= today)
            b.setFocusPolicy(Qt.StrongFocus if day == selected else Qt.ClickFocus)
            b.setChecked(day == selected)
            text = str(day.day)
            info = f'{day.isoformat()}，未到日期'
            band = 0
            if day <= today:
                self.buttons[day] = b
                data = report.days[day]
                band = level(data.seconds)
                duration = '无时长'
                if band:
                    minutes = int(data.seconds // 60)
                    text += f'  {minutes or "<1"}分'
                    duration = '有效时长 ' + stamp(data.seconds*1000)
                elif data.attempts:
                    text += '  评'
                info = f'{day.isoformat()}，{duration}，评分 {data.attempts} 次'
            b.setText(text)
            b.setToolTip(info)
            b.setAccessibleName(info)
            style = _STYLE % COLORS[band]
            if b.styleSheet() != style:
                b.setStyleSheet(style)
        if focused and selected in self.buttons:
            self.buttons[selected].setFocus(Qt.OtherFocusReason)
