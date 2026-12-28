"""One dialog's listening drafts, kept separate from the studio editor."""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QApplication, QDialog, QGridLayout, QPlainTextEdit, QVBoxLayout

import dictation421
import dictation_diff
from design import button, label, panel, row


def hint_text(hint):
    heading = f'【{hint.kind}】'
    if hint.typed or hint.expected:
        heading += f'  我的「{hint.typed or "未写"}」 → 原句「{hint.expected or "无"}」'
    return heading + '\n' + hint.tip


class DictationDialog(QDialog):
    def __init__(self, w):
        parent = w.full_surface or w
        super().__init__(parent)
        self.setAttribute(Qt.WA_DontShowOnScreen, parent.testAttribute(Qt.WA_DontShowOnScreen))
        self.setWindowModality(Qt.WindowModal)
        self.setWindowTitle('逐句听写')
        self.resize(796, 466)
        self.session = dictation421.Session(w, self)
        self.tokenizer = w.tokenizer
        self.drafts = {}
        self.started = False
        self.expired = False
        self.audio_issue = ''

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(14)
        self.position = label('', 'tag')
        self.previous = button('上一句', lambda: self.change_line(-1))
        self.replay = button('回听本句', self.play, 'go', 'play')
        self.next = button('下一句', lambda: self.change_line(1))
        row(layout, label('逐句听写', 'title'), self.position, None, self.previous, self.replay, self.next)

        box, body = panel(16, 10)
        layout.addWidget(box, 1)
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(8)
        body.addLayout(grid, 1)
        self.input = QPlainTextEdit()
        self.reference = QPlainTextEdit()
        for i, (field, title) in enumerate(((self.input, '我的听写'), (self.reference, '已保存的日文'))):
            field.setAccessibleName(title)
            field.setTabChangesFocus(True)
            field.setAcceptDrops(False)
            field.setStyleSheet('QPlainTextEdit{font:18px "Yu Gothic UI";padding:10px;border:1px solid #e1e2ef}'
                                'QPlainTextEdit:focus{border-color:#847be4}')
            grid.addWidget(label(title, 'head'), 0, i)
            grid.addWidget(field, 1, i)
            grid.setColumnStretch(i, 1)
        self.input.setPlaceholderText('输入听到的日语，按回车换行')
        self.reference.setReadOnly(True)
        self.reference.setUndoRedoEnabled(False)
        self.reference.setPlaceholderText('点击「揭晓」查看本句校正稿')
        self.message = label('', 'muted')
        self.message.setWordWrap(True)
        self.hint_title = label('', 'tag')
        row(body, self.hint_title, self.message).setStretch(1, 1)
        self.hints = QPlainTextEdit()
        self.hints.setAccessibleName('听写差异提示')
        self.hints.setReadOnly(True)
        self.hints.setUndoRedoEnabled(False)
        self.hints.setMaximumHeight(118)
        self.hints.setStyleSheet('QPlainTextEdit{font-size:14px;color:#39395c;padding:6px 9px}')
        body.addWidget(self.hints, 1)
        self.hint_timer = QTimer(self)
        self.hint_timer.setSingleShot(True)
        self.hint_timer.setInterval(160)
        self.hint_timer.timeout.connect(self.refresh_hints)
        self.input.textChanged.connect(self.queue_hints)

        self.reveal = button('揭晓', self.toggle_reference, 'go')
        self.hide_reference()
        self.close_button = button('关闭', self.reject, 'ghost')
        row(layout, label('切句保留输入，关闭面板后清空全部听写草稿。', 'muted'),
            None, self.close_button, self.reveal)
        for action in (self.previous, self.replay, self.next, self.reveal, self.close_button):
            # Keep Return in the editor for both IME confirmation and newlines.
            action.setAutoDefault(False)
            action.setFocusPolicy(Qt.TabFocus)
        self.input.setFocus()
        self.watch = QTimer(self)
        self.watch.setInterval(400)
        self.watch.timeout.connect(self.check_source)
        self.session.error.connect(self.audio_error)
        self.finished.connect(self.shutdown)

    def showEvent(self, event):
        super().showEvent(event)
        if not self.started:
            self.started = True
            self.watch.start()
            self.show_line()

    def check_source(self):
        if self.expired:
            return False
        if self.session.valid():
            return True
        self.shutdown()
        self.message.setText('课程或字幕已变化，请关闭后重新打开听写。')
        return False

    def show_line(self):
        if not self.check_source():
            return
        index, count = self.session.index, self.session.count
        self.position.setText(f'第 {index+1} 句  /  共 {count} 句')
        self.previous.setEnabled(index > 0)
        self.next.setEnabled(index+1 < count)
        self.hide_reference()
        # setPlainText also discards the previous sentence's undo/redo history.
        self.input.setPlainText(self.drafts.get(index, ''))
        self.input.moveCursor(QTextCursor.End)
        self.input.setFocus()
        self.play()

    def change_line(self, delta):
        if not self.check_source():
            return
        if self.input.hasFocus():
            QApplication.inputMethod().commit()
        self.drafts[self.session.index] = self.input.toPlainText()
        if self.session.move(delta):
            self.show_line()
        elif self.check_source():
            self.message.setText('这句暂时无法听写。')

    def play(self):
        if self.check_source():
            self.audio_issue = ''
            self.update_message()
            error = self.session.replay()
            if error:
                self.audio_error(error)

    def update_message(self):
        if self.audio_issue:
            self.message.setText(self.audio_issue)
        elif self.reference.toPlainText():
            self.message.setText('可继续修改左侧听写，不会覆盖右侧原句。')
        else:
            self.message.setText('可反复回听，写好后点击「揭晓」自行对照。')

    def audio_error(self, message):
        if not self.expired:
            self.audio_issue = message
            self.update_message()

    def toggle_reference(self):
        if not self.check_source():
            return
        if self.reference.toPlainText():
            self.hide_reference()
        else:
            self.reference.setPlainText(self.session.answer())
            self.reveal.setText('隐藏参考')
            self.refresh_hints()
        self.update_message()

    def hide_reference(self):
        self.hint_timer.stop()
        self.hints.clear()
        self.hints.hide()
        self.hint_title.clear()
        self.hint_title.hide()
        self.reference.clear()
        self.reveal.setText('揭晓')

    def queue_hints(self):
        if not self.expired and not self.reference.document().isEmpty():
            self.hints.clear()
            self.hint_title.setText('听写提示  ·  不计分')
            self.hint_timer.start()

    def refresh_hints(self):
        if self.reference.document().isEmpty() or not self.check_source():
            return
        result = dictation_diff.compare(self.input.toPlainText(), self.reference.toPlainText(), self.tokenizer)
        self.hints.setPlainText('\n\n'.join(hint_text(item) for item in result))
        count = f'  ·  {len(result)} 条' if len(result)>1 else ''
        self.hint_title.setText(f'听写提示{count}  ·  不计分')
        self.hint_title.show()
        self.hints.show()

    def shutdown(self):
        if self.expired:
            return
        self.expired = True
        self.watch.stop()
        self.hide_reference()
        self.session.stop()
        self.drafts.clear()
        for field in (self.input, self.reference):
            field.clear()
            field.setEnabled(False)
        for action in (self.previous, self.next, self.replay, self.reveal):
            action.setEnabled(False)
