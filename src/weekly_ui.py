"""A read-only calendar week with a link to the recommended item."""
from datetime import date
from html import escape

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QGridLayout, QVBoxLayout, QWidget

from design import button, label, panel, row
from shelf import stamp


class Weekly(QFrame):
    shift = Signal(int)
    jump = Signal(object)

    def __init__(self):
        super().__init__()
        self.setObjectName('panel')
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)
        self.dates = label('', 'head')
        self.period = label('', 'tag')
        self.previous = button('上周', lambda: self.shift.emit(-1))
        self.next_week = button('下周', lambda: self.shift.emit(1))
        self.this_week = button('本周', lambda: self.shift.emit(0))
        row(layout, self.dates, self.period, None, self.previous, self.next_week, self.this_week)

        self.body = QWidget()
        layout.addWidget(self.body, 1)
        box = QVBoxLayout(self.body)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(9)
        metrics, inner = panel(9, 0, 'soft')
        grid = QGridLayout()
        grid.setVerticalSpacing(3)
        inner.addLayout(grid)
        box.addWidget(metrics)
        self.values = []
        for i, name in enumerate(('有效时长', '精听句数', '复习卡片', '评分次数', '新学单词')):
            value = label('', 'head')
            value.setAccessibleName('周合计' + name)
            self.values.append(value)
            grid.setColumnStretch(i, 1)
            grid.addWidget(label(name, 'muted'), 0, i, Qt.AlignCenter)
            grid.addWidget(value, 1, i, Qt.AlignCenter)
        self.active = label('')
        self.weak = label('')
        self.listening = label('')
        row(box, self.active, None, self.weak, None, self.listening)
        self.focus = label('', 'muted')
        self.open_btn = button('查看原卡', self.open_target, 'go')
        row(box, label('下周建议', 'head'), None, self.focus, self.open_btn)
        self.advice = label('')
        self.advice.setWordWrap(True)
        box.addWidget(self.advice)
        box.addStretch()
        self.message = label('', 'muted')
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        for action in (self.previous, self.next_week, self.this_week, self.open_btn):
            action.setAutoDefault(False)
            action.setMinimumHeight(34)
        self.clear('')

    def clear(self, message):
        self.report = self.target = None
        for action in (self.previous, self.next_week, self.this_week, self.open_btn):
            action.setEnabled(False)
        self.body.hide()
        self.period.hide()
        for field in (self.dates, self.period, self.active, self.weak, self.listening,
                      self.focus, self.advice, *self.values):
            field.clear()
        self.focus.setToolTip('')
        self.message.setText(message)

    def display(self, report):
        self.report = report
        current = report.end == report.today
        self.dates.setText(f'{report.start} 至 {report.end}')
        self.period.setText('本周截至今天' if current else '周一至周日')
        self.previous.setEnabled(report.start > date(1753, 1, 1))
        self.next_week.setEnabled(not current)
        self.this_week.setEnabled(not current)
        activity = report.activity
        a, t = activity.total, report.trends.total
        totals = (
            stamp(a.seconds*1000) if a.seconds is not None else '—',
            f'{a.marks} 句' if activity.has_activity else '—',
            f'{a.reviewed} 张' if activity.has_reviews else '—',
            f'{a.attempts} 次' if activity.has_reviews else '—',
            f'{a.new} 词' if activity.has_reviews else '—',
        )
        for field, text in zip(self.values, totals):
            field.setText(text)
        self.active.setText(f'有时长或评分 {report.active_days} 天')
        self.weak.setText(f'卡片低分  {t.low_words} 词 · {t.low_sentences} 句'
                          if activity.has_reviews else '卡片低分  —')
        self.weak.setVisible(not report.empty)
        self.listening.setText('听懂率  —' if t.rate is None else
                               f'听懂率  {round(100*t.rate, 1):g}%（{t.understood}/{t.rated} 句）')
        self.advice.setText('\n'.join('•  ' + line for line in report.suggestions))
        self.target = report.target
        self.open_btn.setVisible(self.target is not None)
        self.open_btn.setEnabled(self.target is not None)
        self.focus.setVisible(self.target is not None)
        if self.target is not None:
            target = self.target
            self.open_btn.setText('查看原卡' if target.card else '回听原句')
            name = target.base or target.word or target.text
            if not target.card:
                name = f'{target.item.title} 第 {target.item.index+1} 句'
            name = ' '.join(name.split())
            self.focus.setText(self.focus.fontMetrics().elidedText(name, Qt.ElideRight, 260))
            self.focus.setToolTip(f'<p>{escape(name)}</p>')
        if report.empty:
            message = '这一周暂无学习记录。可切换到其他周查看。'
        else:
            message = '全周按台词、卡片和原形分别去重，评分逐次计入。'
            if not activity.has_reviews:
                message += '暂无卡片评分历史。'
            if t.rated:
                message += '听懂率按每句末次自评统计。'
            else:
                message += '本周暂无听懂自评。'
        self.message.setText(message)
        self.period.show()
        self.body.show()

    def open_target(self):
        if self.target is not None:
            self.jump.emit(self.target)
