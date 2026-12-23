"""Inline look-up in the explanation pane. Never send selections to a service."""
import re
from PySide6.QtCore import Qt, QEvent
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QApplication, QFrame, QGraphicsDropShadowEffect, QGridLayout,
                               QLineEdit, QPlainTextEdit, QVBoxLayout)

from design import label, button, row


def plain(text, style=''):
    widget = label('', style)
    widget.setTextFormat(Qt.PlainText)
    widget.setText(text)
    widget.setWordWrap(True)
    widget.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return widget


def forms_panel(base, detail, pairs):
    panel = QFrame()
    panel.setObjectName('soft')
    v = QVBoxLayout(panel)
    v.setContentsMargins(14, 11, 14, 12)
    v.setSpacing(8)
    info = plain(detail, 'muted')
    info.setWordWrap(len(detail) > 24)
    row(v, plain('原形', 'eyebrow'), plain(base, 'head'), None, info)
    if pairs:
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(6)
        for idx, (name, form) in enumerate(pairs):
            r, col = divmod(idx, 2)
            grid.addWidget(plain(name, 'muted'), r, col*2)
            grid.addWidget(plain(form), r, col*2+1)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        v.addLayout(grid)
    return panel


class Explanation(QPlainTextEdit):
    def __init__(self, host):
        super().__init__()
        self.host = host
        self.popup = None
        self.setReadOnly(True)
        self.selectionChanged.connect(self.dismiss)
        self.textChanged.connect(self.dismiss)
        self.verticalScrollBar().valueChanged.connect(self.dismiss)
        host.lines.currentRowChanged.connect(self.dismiss)

    def dismiss(self, *_):
        if self.popup:
            self.popup.close()
            self.popup = None

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        if event.button() != Qt.LeftButton or self.host.hidden_answers:
            return
        self.dismiss()
        text = self.textCursor().selectedText().strip(' \t「」『』【】“”〈〉。，、！？')
        if not re.fullmatch(r'[ぁ-ゖァ-ヺ一-鿿々〇ー・]{1,32}', text):
            return
        self.host.silence()
        result = self.host.selected_word(text)
        if not result:
            return
        self.popup = Definition(self, result)
        area = self.cursorRect()
        anchor = self.viewport().mapTo(self.host, area.topLeft())
        card = self.popup
        card.adjustSize()
        x = min(anchor.x()-22, self.host.width()-card.width()-16)
        y = anchor.y()-card.height()-9
        if y < 12:
            y = anchor.y()+area.height()+9
        card.move(max(12, x), max(12, min(y, self.host.height()-card.height()-12)))
        card.show()
        card.raise_()


class Definition(QFrame):
    def __init__(self, editor, result):
        super().__init__(editor.host)
        self.editor = editor
        self.result = result
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setObjectName('definition')
        self.setStyleSheet('QFrame#definition{background:white;border:1px solid #c9c8ef;border-radius:14px}')
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(26)
        shadow.setColor(QColor(29, 26, 86, 52))
        shadow.setOffset(0, 5)
        self.setGraphicsEffect(shadow)
        self.setFixedWidth(368)
        word, _, entries, error = result
        surface, kana, base, pos, brief = word
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 13, 16, 13)
        v.setSpacing(9)
        row(v, plain(surface, 'title'), None, button('×', editor.dismiss, 'ghost'))
        row(v, plain('原形  '+base, 'tag'), plain(kana, 'muted'), None)
        self.meaning = brief or (entries[0][2].splitlines()[0] if entries else '')
        self.custom = None
        if self.meaning:
            v.addWidget(plain(self.meaning[:112]+('…' if len(self.meaning)>112 else '')))
            if entries:
                v.addWidget(plain('JMdict © EDRDG  ·  中文 © Y1Z  ·  CC BY-SA 4.0', 'hint'))
        else:
            v.addWidget(plain(error or '未匹配到释义。可缩短选区，或补充中文后收藏。', 'muted'))
            self.custom = QLineEdit()
            self.custom.setPlaceholderText('输入中文释义')
            self.custom.returnPressed.connect(self.save)
            v.addWidget(self.custom)
        self.add = button('加入生词库', self.save, 'go')
        row(v, button('查看词条', self.details, 'ghost'), button('查例句', self.examples, 'ghost'), None, self.add)
        QApplication.instance().installEventFilter(self)

    def eventFilter(self, obj, event):
        kind = event.type()
        if kind == QEvent.KeyPress and event.key() == Qt.Key_Escape:
            self.editor.dismiss()
            return True
        if kind in (QEvent.MouseButtonPress, QEvent.Wheel):
            if not self.rect().contains(self.mapFromGlobal(event.globalPosition().toPoint())):
                self.editor.dismiss()
        elif obj is self.editor.host and kind in (QEvent.WindowDeactivate, QEvent.Resize, QEvent.Hide):
            self.editor.dismiss()
        elif obj is self.editor and kind == QEvent.Hide:
            self.editor.dismiss()
        return False

    def closeEvent(self, event):
        QApplication.instance().removeEventFilter(self)
        super().closeEvent(event)

    def save(self):
        meaning = self.custom.text().strip() if self.custom else self.meaning
        if not meaning:
            self.custom.setFocus()
            return
        word = (*self.result[0][:4], meaning)
        if self.editor.host.bookmark(word, quick=True):
            self.editor.dismiss()

    def examples(self):
        self.editor.dismiss()
        self.editor.host.shelf.find_examples(self.result[0][2] or self.result[0][0])

    def details(self):
        self.editor.dismiss()
        self.editor.host.show_word(*self.result)
