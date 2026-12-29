"""Seven-day trend table and links back to the underlying study material."""
from html import escape

from PySide6.QtCore import Qt, Signal, QSignalBlocker
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QFrame, QHeaderView, QListWidget, QListWidgetItem,
                               QTableWidget, QTableWidgetItem, QVBoxLayout)

from design import Choice, button, label, row
from listening423 import LABELS
from listening_ui import program_names


def _description(target, names):
    if target.word:
        title = target.base or target.word
        if title != target.word:
            title += f'（{target.word}）'
        parts = ['常忘词' if target.difficult else '低分词', title]
    else:
        parts = []
        if target.manual:
            parts.append('手动标难')
        if target.low:
            parts.append('卡片低分')
        if target.grade is not None:
            parts.append('自评 ' + LABELS[target.grade])
        if target.item:
            parts.append(f'{names[target.item.lesson]} 第 {target.item.index+1} 句')
        elif not target.card:
            parts.append('原句已变动或缺失')
    parts.append(target.text)
    return '  ·  '.join(' '.join(part.split()) for part in parts if part)


class Trends(QFrame):
    jump = Signal(object)

    def __init__(self):
        super().__init__()
        self.setObjectName('panel')
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)
        self.dates = label('', 'head')
        self.rule = label('「忘记了」「有点难」算低分，按原形或句子去重', 'muted')
        row(layout, self.dates, None, self.rule)

        self.table = QTableWidget(3, 8)
        self.table.setAccessibleName('近七天每日趋势与七日去重合计')
        self.table.setVerticalHeaderLabels(['低分词', '低分句', '听懂率'])
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setTabKeyNavigation(False)
        self.table.setSelectionMode(QTableWidget.NoSelection)
        self.table.setStyleSheet("""
            QTableWidget {background:white;color:#252945;border:none;gridline-color:#e6e7f2;font-size:13px}
            QHeaderView::section,QTableCornerButton::section {
                background:#f1f2fa;color:#414763;border:none;font-size:13px}
        """)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.Stretch)
        header.setFixedHeight(25)
        side = self.table.verticalHeader()
        side.setSectionResizeMode(QHeaderView.Fixed)
        side.setMinimumSectionSize(24)
        side.setDefaultSectionSize(26)
        side.setFixedWidth(64)
        side.setDefaultAlignment(Qt.AlignCenter)
        self.table.setRowHeight(2, 44)
        self.table.setFixedHeight(25+26+26+44)
        layout.addWidget(self.table)
        self.message = label('', 'muted')
        self.message.setWordWrap(True)
        layout.addWidget(self.message)

        self.kind = Choice()
        self.kind.addItems(['低分词', '难句'])
        self.kind.setAccessibleName('弱项类别')
        self.hint = label('', 'muted')
        self.hint.setWordWrap(True)
        self.open_btn = button('查看原卡', self.open_target, 'go')
        self.open_btn.setAutoDefault(False)
        row(layout, self.kind, self.hint, self.open_btn).setStretch(1, 1)
        self.list = QListWidget()
        self.list.setAccessibleName('弱项明细，双击或回车查看原卡或回听原句')
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setTextElideMode(Qt.ElideRight)
        self.list.setStyleSheet("""
            QListWidget {border:1px solid #e6e7f2;border-radius:9px}
            QListWidget::item {padding:6px 9px}
        """)
        layout.addWidget(self.list, 1)
        self.kind.currentIndexChanged.connect(self.populate)
        self.list.currentItemChanged.connect(self.select)
        self.list.itemActivated.connect(self.open_target)
        self.clear('')

    def clear(self, message):
        self.report = None
        self.table.clearContents()
        self.list.clear()
        self.open_btn.setEnabled(False)
        self.message.setText(message)
        for w in (self.dates, self.rule, self.table, self.kind, self.hint, self.open_btn, self.list):
            w.hide()

    def display(self, report):
        self.report = report
        days = sorted(report.days)
        self.dates.setText(f'{days[0]:%Y/%m/%d} 至 {days[-1]:%Y/%m/%d}')
        self.table.setHorizontalHeaderLabels([d.strftime('%m/%d') for d in days] + ['7日去重'])
        for col, counts in enumerate([report.days[d] for d in days] + [report.total]):
            period = days[col].isoformat() if col < len(days) else '七日去重'
            rate = ('—' if counts.rate is None else
                    f'{round(100*counts.rate, 1):g}%\n{counts.understood}/{counts.rated}')
            for i, text in enumerate((str(counts.low_words), str(counts.low_sentences), rate)):
                cell = QTableWidgetItem(text)
                cell.setTextAlignment(Qt.AlignCenter)
                value = '暂无听懂自评' if text == '—' else text.replace('\n', '  ')
                detail = f'{period}  {self.table.verticalHeaderItem(i).text()}  {value}'
                cell.setToolTip(detail)
                cell.setData(Qt.AccessibleTextRole, detail)
                if col == len(days):
                    cell.setBackground(QColor('#edeaff'))
                elif i < 2 and text != '0':
                    cell.setBackground(QColor('#fff0e0'))
                elif i == 2 and counts.rated:
                    cell.setBackground(QColor('#e5f6f4'))
                if cell.background().style() != Qt.NoBrush:
                    cell.setForeground(QColor('#252945'))
                self.table.setItem(i, col, cell)
        self.message.setText(
            '听懂率为听懂句数占自评句数的比例。每天和七天各取每句末次自评，「大致听懂」及以上算听懂。'
            if report.total.rated else '近七天暂无听懂自评。「—」表示没有自评记录。')
        with QSignalBlocker(self.kind):
            self.kind.setItemText(0, f'低分词  {len(report.words)}')
            self.kind.setItemText(1, f'难句  {len(report.sentences)}')
            if not report.words or not report.sentences:
                self.kind.setCurrentIndex(int(bool(report.sentences)))
        for w in (self.dates, self.rule, self.table, self.kind, self.hint, self.open_btn):
            w.show()
        self.populate()

    def populate(self):
        self.list.clear()
        if self.report is None:
            return
        if self.kind.currentIndex() == 0:
            targets = self.report.words
            count = sum(t.difficult for t in targets)
            hint = f'其中 {count} 个常忘词。最近 5 次至少 2 次低分，最近 2 次仍有低分。'
            empty = '近七天暂无低分词。'
        else:
            targets = self.report.sentences
            hint = '合并卡片低分、自评低分和当前手动标难。标难本身不计低分。'
            empty = '暂无手动标难或近七天低分的句子。'
        self.hint.setText(hint if targets else empty)
        names = program_names(t.item for t in targets if t.item)
        for target in targets:
            text = _description(target, names)
            entry = QListWidgetItem(text)
            entry.setToolTip(f'<p>{escape(text)}</p>')
            entry.setData(Qt.UserRole, target)
            self.list.addItem(entry)
        self.list.setVisible(bool(targets))
        if targets:
            self.list.setCurrentRow(0)
        else:
            self.select()

    def select(self):
        entry = self.list.currentItem()
        target = entry.data(Qt.UserRole) if entry else None
        self.open_btn.setText('查看原卡' if not target or target.card else
                              '回听原句' if target.item else '原句不可用')
        self.open_btn.setEnabled(bool(target and (target.card or target.item)))

    def open_target(self):
        entry = self.list.currentItem()
        if self.report is not None and self.open_btn.isEnabled() and entry:
            self.jump.emit(entry.data(Qt.UserRole))
