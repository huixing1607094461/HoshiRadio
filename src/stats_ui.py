"""A read-only view of one local study day."""
import sqlite3

from PySide6.QtCore import QDate, QLocale, QSignalBlocker, Qt, QTimer
from PySide6.QtWidgets import QDateEdit, QDialog, QHBoxLayout, QVBoxLayout

import today
from design import Arrows, button, label, panel, row
from shelf import stamp


class _StudyDate(Arrows, QDateEdit):
    def __init__(self, now):
        super().__init__(now)
        self.setAccessibleName('本地学习日期')
        self.setLocale(QLocale(QLocale.Chinese, QLocale.China))
        self.setCalendarPopup(True)
        self.setKeyboardTracking(False)
        self.setDisplayFormat('yyyy-MM-dd')
        self.setMaximumDate(now)
        self.setMinimumSize(144, 36)
        self.calendarWidget().setMinimumSize(304, 258)
        self.setStyleSheet("""
            QDateEdit {background:white;color:#252945;border:1px solid #c4c6df;border-radius:8px;
                       padding:4px 9px;selection-background-color:#6259ce;selection-color:white}
            QDateEdit:focus {border-color:#8079df}
            QDateEdit::drop-down {border:none;width:24px}
            QCalendarWidget, QCalendarWidget QAbstractItemView {
                background:white;color:#252945;alternate-background-color:#f2f3fa;
                selection-background-color:#534bc0;selection-color:white}
            QCalendarWidget QAbstractItemView:disabled {color:#9fa4b8}
            QCalendarWidget QWidget#qt_calendar_navigationbar,
            QCalendarWidget QToolButton {background:#eeedfb;color:#332d82}
            QCalendarWidget QToolButton {padding:5px}
            QCalendarWidget QToolButton:hover {background:#d9d6f7}
        """)


class StudyStats(QDialog):
    def __init__(self, w):
        super().__init__(w)
        self.setAttribute(Qt.WA_DontShowOnScreen, w.testAttribute(Qt.WA_DontShowOnScreen))
        self.setWindowModality(Qt.WindowModal)
        self.setWindowTitle('学习统计')
        self.resize(780, 400)
        self.home, self.db_path = w.study_home, w.db_path
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(12)

        self.day = _StudyDate(QDate.currentDate())
        self.previous = button('前一天', lambda: self.day.setDate(self.day.date().addDays(-1)))
        self.next_day = button('后一天', lambda: self.day.setDate(self.day.date().addDays(1)))
        self.today_btn = button('今天', lambda: self.day.setDate(QDate.currentDate()))
        self.refresh_btn = button('刷新', self.refresh, 'go')
        row(layout, label('学习统计', 'title'), None, self.previous, self.day, self.next_day,
            self.today_btn, self.refresh_btn)

        grid = QHBoxLayout()
        grid.setSpacing(10)
        layout.addLayout(grid)
        self.values = []
        for title, color in (('有效时长', '#6259ce'), ('精听句数', '#aa4572'), ('复习卡片', '#3664b1'),
                             ('评分次数', '#a15c21'), ('新学单词', '#247567')):
            card, body = panel(14, 8)
            grid.addWidget(card, 1)
            body.addWidget(label(title, 'muted'))
            value = label('—', 'title')
            value.setAccessibleName(title)
            value.setStyleSheet(f'color:{color}')
            body.addWidget(value)
            self.values.append(value)

        info, body = panel(16, 9)
        layout.addWidget(info, 1)
        body.addWidget(label('这些数字怎么算？', 'head'))
        for text in (
            '播放、回听和精读重叠的时段只算一次。「—」表示没有时长记录。',
            '精听按当天标为已学的台词计数，同一节目里的同一句只算一次。',
            '复习按现有卡片去重。重复评分逐次计入，撤销后扣回，删卡后只保留评分次数。',
            '新词按原形去重，首次评分前已有复习间隔的词不计入。'
        ):
            line = label(text, 'muted')
            line.setWordWrap(True)
            body.addWidget(line)
        example = label('同一个新词的两张例句卡共评三次，计复习 2 张、评分 3 次、新词 1 词。', 'tag')
        example.setWordWrap(True)
        body.addWidget(example)
        self.message = label('', 'muted')
        self.message.setWordWrap(True)
        close = button('关闭', self.reject, 'ghost')
        row(layout, self.message, close).setStretch(0, 1)
        for action in (self.previous, self.next_day, self.today_btn, self.refresh_btn, close):
            action.setAutoDefault(False)
            action.setMinimumHeight(36)
        self.day.dateChanged.connect(self.refresh)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.check_date)
        self.timer.start(1000)
        self.finished.connect(self.timer.stop)
        self.refresh()

    def check_date(self):
        if self.isVisible() and self.day.maximumDate() != QDate.currentDate():
            self.refresh()

    def refresh(self):
        if self.home != self.parent().study_home or self.db_path != self.parent().db_path:
            self.reject()
            return
        now = QDate.currentDate()
        if self.day.maximumDate() != now:
            # Follow midnight when viewing today. Keep a manually chosen earlier day.
            live = self.day.date() == self.day.maximumDate()
            with QSignalBlocker(self.day):
                self.day.setMaximumDate(now)
                if live:
                    self.day.setDate(now)
        selected = self.day.date()
        self.previous.setEnabled(selected > self.day.minimumDate())
        self.next_day.setEnabled(selected < now)
        self.today_btn.setEnabled(selected < now)
        day = selected.toPython()
        try:
            report = today.summary_range(self.home, day, day, db_path=self.db_path)
            data = report.days[day]
            elapsed = '—' if data.seconds is None else stamp(data.seconds*1000)
        except (sqlite3.Error, OSError, ValueError, TypeError, OverflowError):
            for value in self.values:
                value.setText('—')
            self.message.setText('暂时无法读取学习统计，原记录已保留。请稍后点「刷新」重试。')
            return
        for value, text in zip(self.values, (elapsed, f'{data.marks} 句', f'{data.reviewed} 张',
                                             f'{data.attempts} 次', f'{data.new} 词')):
            value.setText(text)
        if not report.has_activity and not report.has_reviews:
            message = '当前学习库暂无学习记录。'
        elif not report.has_activity:
            message = '尚无时长和精听记录，已显示现有评分统计。'
        elif not report.has_reviews:
            message = '尚无评分记录。'
        elif data.seconds is None and not data.marks and not data.attempts:
            message = '这一天暂无学习记录。'
        else:
            message = '按本机日期汇总，跨午夜的学习时间分别计入两天。'
        self.message.setText('按已保存记录统计，最新操作可稍后刷新查看。' + message)
