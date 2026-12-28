"""Self-assess saved lines without entering the flashcard review session."""
from collections import Counter
import sqlite3

from PySide6.QtCore import QDateTime, Qt, QTimer
from PySide6.QtWidgets import (QApplication, QDialog, QHBoxLayout, QListWidget,
                               QPlainTextEdit, QSizePolicy, QVBoxLayout)

import listening423 as listening
from design import Check, button, label, panel, row
from dictation421 import ClipPlayer
from example_ui import stamp


_ERRORS = (OSError, ValueError, sqlite3.Error)
_CHANGED = '节目或字幕已变化，请重新打开听懂自评。'
_NO_AUDIO = '本句音频不可用，暂时不能自评。仍可查看历史。'


def program_names(items):
    # A title visible on another row of the same program can give away the answer.
    names = {}
    for item in items:
        title = names.setdefault(item.lesson, ' '.join(item.title.split()))
        text = ' '.join(item.text.split())
        if text.startswith(title) or (len(text) >= 3 and text in title):
            names[item.lesson] = '未命名节目'
    counts = Counter(names.values())
    return {key: f'{i} · {name}' if counts[name] > 1 else name
            for i, (key, name) in enumerate(names.items(), 1)}


class ListeningDialog(QDialog):
    def __init__(self, w, retry=False, *, focus=None):
        parent = w.full_surface or w
        super().__init__(parent)
        self.setAttribute(Qt.WA_DontShowOnScreen, parent.testAttribute(Qt.WA_DontShowOnScreen))
        self.setWindowModality(Qt.WindowModal)
        self.setWindowTitle('听懂自评')
        self.resize(848, 500)
        self.host = w
        self.origin = self.scope()
        self.clip = ClipPlayer(w, self)
        self.player = self.clip.player
        self.clip.error.connect(self.audio_error)
        self.items = ()
        self.item = None
        self.can_rate = False
        self.expired = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(12)
        self.retry = Check('集中再练  ·  各期低分句和手动标难句')
        self.focused = focus is not None
        if self.focused:
            self.retry.hide()
        self.retry.setChecked(not self.focused and (retry or w.current_page() != 'studio'))
        self.retry.setEnabled(w.current_page() == 'studio')
        self.retry.setToolTip('最近一次自评为「没听懂」或「听懂一点」，或已手动标难的句子')
        row(layout, label('听懂自评', 'title'), None, self.retry)

        columns = QHBoxLayout()
        columns.setSpacing(12)
        layout.addLayout(columns, 1)
        left, listing = panel(12, 7)
        columns.addWidget(left, 4)
        self.count = label('', 'head')
        listing.addWidget(self.count)
        self.list = QListWidget()
        self.list.setAccessibleName('回听句子')
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setTextElideMode(Qt.ElideRight)
        listing.addWidget(self.list, 1)
        listing.addWidget(label('双击列表中的句子可直接回听。', 'hint'))

        right, body = panel(16, 9)
        columns.addWidget(right, 6)
        self.source = label('', 'head')
        self.source.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        body.addWidget(self.source)
        self.position = label('', 'muted')
        self.replay = button('回听本句', self.play, 'go', 'play')
        self.reveal = button('查看原句', self.toggle_reference)
        row(body, self.position, None, self.replay, self.reveal)
        self.reference = QPlainTextEdit()
        self.reference.setStyleSheet('QPlainTextEdit{font:18px "Yu Gothic UI";padding:9px}')
        body.addWidget(self.reference, 1)
        body.addWidget(label('这句听懂了多少？', 'head'))
        self.grades = [button(title, lambda _, g=i: self.rate(g))
                       for i, title in enumerate(listening.LABELS)]
        row(body, *self.grades, gap=6)
        body.addWidget(label('本句自评记录', 'head'))
        self.history = QPlainTextEdit()
        self.history.setStyleSheet('QPlainTextEdit{font-size:13px;padding:7px 10px}')
        body.addWidget(self.history, 1)
        for field, name in ((self.reference, '日文原句'), (self.history, '本句自评记录')):
            field.setReadOnly(True)
            field.setUndoRedoEnabled(False)
            field.setAccessibleName(name)
            field.setTabChangesFocus(True)

        self.message = label('', 'muted')
        self.message.setWordWrap(True)
        close = button('关闭', self.reject, 'ghost')
        row(layout, self.message, close).setStretch(0, 1)
        for action in (*self.grades, self.replay, self.reveal, close):
            action.setAutoDefault(False)
            action.setFocusPolicy(Qt.TabFocus)
        self.cooldown = QTimer(self)
        self.cooldown.setSingleShot(True)
        self.cooldown.setTimerType(Qt.PreciseTimer)
        self.cooldown.timeout.connect(self.sync_grades)
        self.watch = QTimer(self)
        self.watch.timeout.connect(self.watch_source)
        self.watch.start(600)
        self.finished.connect(self.shutdown)
        self.retry.toggled.connect(self.load)
        self.list.currentRowChanged.connect(self.select)
        self.list.itemDoubleClicked.connect(self.play)
        if self.focused:
            self.items = (focus,)
            self.names = program_names(self.items)
            self.populate(0)
        else:
            self.load()
        self.list.setFocus()

    def scope(self):
        w = self.host
        return (w.current_page(), w.study_home, w.course, w.lesson_dir, w.wav,
                w.lines.currentRow(), w.offset.value())

    def check_scope(self):
        if self.expired:
            return False
        w = self.host
        if (w.retired or w.processing or w.downloading or w.analyzing or self.scope() != self.origin):
            self.shutdown()
            self.message.setText(_CHANGED)
            return False
        return True

    def watch_source(self):
        if self.reveal.isEnabled():
            self.check_item()
        else:
            self.check_scope()

    def load(self):
        if not self.check_scope():
            return
        retry = self.retry.isChecked()
        self.clip.stop()
        try:
            self.items = listening.items(self.host, retry)
        except _ERRORS:
            self.items = ()
            self.populate(-1)
            self.message.setText('读取节目或自评记录失败，请稍后重新打开。')
            return
        self.names = program_names(self.items)
        index = 0 if retry else next((i for i, item in enumerate(self.items)
                                      if item.index == self.host.lines.currentRow()), -1)
        self.populate(index)

    def summary(self, item):
        grade = '未自评' if item.grade is None else listening.LABELS[item.grade]
        hard = '  ·  已标难' if item.hard else ''
        title = '\n' + self.names[item.lesson] if self.retry.isChecked() else ''
        return f'{stamp(item.start)}  ·  第 {item.index+1} 句  ·  {grade}{hard}{title}'

    def populate(self, index):
        retry = self.retry.isChecked()
        title = '统计回听' if self.focused else ('集中再练' if retry else '本期台词')
        self.count.setText(f'{title}  ·  {len(self.items)} 句')
        self.list.blockSignals(True)
        self.list.clear()
        self.list.addItems([self.summary(item) for item in self.items])
        self.list.setCurrentRow(index)
        self.list.blockSignals(False)
        self.select(self.list.currentRow())

    def select(self, index):
        self.clip.stop()
        self.item = self.items[index] if 0 <= index < len(self.items) else None
        self.reference.clear()
        self.history.clear()
        self.reveal.setText('查看原句')
        self.reveal.setEnabled(False)
        self.replay.setEnabled(False)
        self.can_rate = False
        self.sync_grades()
        if self.item is None:
            self.reference.setPlaceholderText('')
            self.source.setText('请选择一句台词' if self.items else '暂无可回听的句子')
            self.position.clear()
            self.message.setText('暂无低分句或手动标难句。' if self.retry.isChecked()
                                 else '请选择有已保存日文的句子。')
            return
        item = self.item
        self.source.setText(self.names[item.lesson])
        self.position.setText(f'第 {item.index+1} 句  ·  {stamp(item.start)} – {stamp(item.end)}')
        if not self.check_item():
            return
        self.reference.setPlaceholderText('先听原声，需要时再查看日文。')
        self.reveal.setEnabled(True)
        self.replay.setEnabled(True)
        self.message.setText('点击一档记录听懂程度。只回听不计分，自评不改变词卡复习和手动标难。')
        self.read_history()
        self.audio()

    def check_item(self):
        if not self.check_scope() or self.item is None:
            return False
        try:
            if listening.valid(self.host, self.item):
                return True
        except _ERRORS:
            pass
        self.clip.stop()
        self.reference.clear()
        self.reference.setPlaceholderText('')
        self.history.clear()
        self.reveal.setText('查看原句')
        self.replay.setEnabled(False)
        self.reveal.setEnabled(False)
        self.can_rate = False
        self.sync_grades()
        self.message.setText(_CHANGED)
        return False

    def read_history(self):
        try:
            records = listening.history(self.host, self.item)
            self.history.setPlainText('\n'.join(
                QDateTime.fromSecsSinceEpoch(at).toString('yyyy-MM-dd  HH:mm:ss') +
                '     ' + listening.LABELS[grade] for at, grade in records) or '暂无自评')
        except _ERRORS:
            self.history.setPlainText('暂时无法读取自评记录。')

    def toggle_reference(self):
        if self.check_item():
            show = self.reference.document().isEmpty()
            self.reference.setPlainText(self.item.text if show else '')
            self.reveal.setText('隐藏原句' if show else '查看原句')

    def audio(self):
        try:
            data = listening.audio(self.host, self.item)
        except _ERRORS:
            data = None
        if not data:
            self.audio_error()
            return None
        self.can_rate = True
        self.sync_grades()
        return data

    def play(self):
        if not self.check_item():
            return
        self.clip.stop()
        data = self.audio()
        if data:
            self.message.setText('可反复回听，点击下方任一档才会记录自评。')
            if self.clip.play_bytes(data):
                self.audio_error()

    def audio_error(self, *_):
        self.can_rate = False
        self.sync_grades()
        self.message.setText(_NO_AUDIO)

    def sync_grades(self):
        for action in self.grades:
            action.setEnabled(self.can_rate and not self.cooldown.isActive())

    def rate(self, grade):
        if not self.can_rate or self.cooldown.isActive() or not self.check_item():
            return
        try:
            item = listening.rate(self.host, self.item, grade)
        except _ERRORS:
            if self.check_item() and self.audio():
                self.message.setText('自评未保存，请检查学习库后重试。')
            return
        self.host.today.read()
        # A double-click must never score the next sentence after the list shrinks.
        self.cooldown.start(QApplication.doubleClickInterval())
        self.sync_grades()
        i = self.list.currentRow()
        retry = self.retry.isChecked()
        saved = '已记录「' + listening.LABELS[grade] + '」。'
        if retry and grade >= 2 and not item.hard:
            self.items = self.items[:i] + self.items[i+1:]
            self.populate(min(i, len(self.items)-1))
            self.message.setText(saved + '本句已移出集中再练。' + self.message.text())
        else:
            self.item = item
            self.items = self.items[:i] + (item,) + self.items[i+1:]
            self.list.item(i).setText(self.summary(item))
            self.read_history()
            self.message.setText(saved + ('本句仍保留手动标难。' if item.hard else ''))

    def shutdown(self):
        self.expired = True
        self.watch.stop()
        self.cooldown.stop()
        self.retry.setEnabled(False)
        self.items = ()
        self.populate(-1)
