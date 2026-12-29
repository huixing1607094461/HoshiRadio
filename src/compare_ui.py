"""Compare two original examples without moving the search page's selection."""
from html import escape
import sqlite3

from PySide6.QtCore import Qt
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtWidgets import QComboBox, QDialog, QHBoxLayout, QVBoxLayout

from design import Choice, button, label, panel, row
from example_ui import hit_html, sentence_range, stamp
from reading455 import ReadingBrowser
from examples352 import validate


class Compare(QDialog):
    def __init__(self, s, left, choices):
        super().__init__(s.host)
        self.setAttribute(Qt.WA_DontShowOnScreen, s.host.testAttribute(Qt.WA_DontShowOnScreen))
        self.setWindowModality(Qt.WindowModal)
        self.setWindowTitle('跨节目对照')
        self.resize(960, 530)
        self.shelf = s
        self.left, self.right = left, choices[0]
        self.playing = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(12)
        self.other = Choice()
        self.other.setAccessibleName('切换右侧例句')
        self.other.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        for i, hit in enumerate(choices, 1):
            title = hit.entry['display_title']
            text = ' '.join(hit.text.split())
            self.other.addItem(f'{i}  ·  {stamp(hit.start)}  ·  {title}  ·  {text[:30]}', hit)
            self.other.setItemData(i-1, '<p>'+escape(title)+'<br>'+escape(text)+'</p>', Qt.ToolTipRole)
        row(layout, label('跨节目对照', 'title'), label('右侧换例', 'muted'), self.other).setStretch(2, 1)
        columns = QHBoxLayout()
        columns.setSpacing(14)
        layout.addLayout(columns, 1)
        self.views = ReadingBrowser(), ReadingBrowser()
        self.positions = label('', 'muted'), label('', 'muted')
        self.listen = tuple(button('听原声', lambda _, n=i: self.play(n), 'go') for i in range(2))
        self.enter = tuple(button('进入精听室', lambda _, n=i: self.jump(n)) for i in range(2))
        for i, name in enumerate(('已选例句', '对照例句')):
            box, body = panel(14, 10)
            columns.addWidget(box, 1)
            row(body, label(name, 'head'), None, self.positions[i])
            view = self.views[i]
            view.setAccessibleName(name)
            view.setOpenLinks(False)
            view.setTabChangesFocus(True)
            view.setStyleSheet('QTextBrowser{background:#f8f8fd;border:0;border-radius:12px;padding:9px}')
            body.addWidget(view, 1)
            self.listen[i].setMinimumWidth(88)
            for action in (self.listen[i], self.enter[i]):
                action.setAccessibleName(name + ' · ' + action.text())
                action.setAutoDefault(False)
            row(body, self.listen[i], None, self.enter[i])
            self.render_hit(i)
        self.message = label('', 'muted')
        self.describe('点击一侧「听原声」可切换回听，再点一次停止。')
        self.message.setWordWrap(True)
        close = button('返回结果', self.reject, 'ghost')
        close.setAutoDefault(False)
        row(layout, self.message, close).setStretch(0, 1)
        self.other.currentIndexChanged.connect(self.change_right)
        s.sample.playbackStateChanged.connect(self.audio_state)
        s.sample.errorOccurred.connect(self.audio_error)
        self.finished.connect(self.stop)

    def render_hit(self, side):
        hit = (self.left, self.right)[side]
        at = f'{stamp(hit.start)}  ·  {sentence_range(hit)}'
        try:
            validate(hit, self.shelf.host.db_path, location=True)
            valid = True
        except (OSError, ValueError, TypeError, AttributeError, sqlite3.Error):
            valid = False
        self.positions[side].setText(at if valid else at + '  ·  需复核')
        self.views[side].setHtml(hit_html(hit))
        self.listen[side].setEnabled(valid and hit.sound)
        self.enter[side].setEnabled(valid)

    def describe(self, text):
        if not all(b.isEnabled() for b in self.enter):
            text = '标有「需复核」的记录已变化或暂时无法读取，请重新搜索。'
        self.message.setText(text)

    def change_right(self, index):
        if index >= 0:
            self.stop()
            self.right = self.other.itemData(index)
            self.render_hit(1)
            self.describe('已切换右侧例句，左侧保持不变。')

    def stop(self):
        self.shelf.stop_preview()
        self.audio_state(QMediaPlayer.StoppedState)

    def audio_state(self, state):
        if self.playing is not None and state == QMediaPlayer.StoppedState:
            self.listen_label(self.playing, '听原声')
            self.playing = None
            self.describe('回听已结束。')

    def listen_label(self, side, text):
        self.listen[side].setText(text)
        self.listen[side].setAccessibleName(self.views[side].accessibleName() + ' · ' + text)

    def audio_error(self, *_):
        if self.isVisible():
            self.message.setText(self.shelf.preview_status.text() or '回听失败，请检查本地音频。')

    def play(self, side):
        repeat = self.playing == side
        self.stop()
        if repeat:
            return
        if not self.shelf.preview_hit((self.left, self.right)[side]):
            self.message.setText(self.shelf.preview_status.text())
            return
        self.playing = side
        self.listen_label(side, '停止')
        self.message.setText('正在回听左侧例句。' if side == 0 else '正在回听右侧例句。')

    def jump(self, side):
        self.stop()
        if not self.shelf.open_hit((self.left, self.right)[side]):
            self.message.setText(self.shelf.preview_status.text())
        elif self.isVisible():
            self.accept()
