"""Palette changes for formatted results, without re-running a search or a review."""
import re

from PySide6.QtWidgets import QTextBrowser

from themes454 import is_dark


_DARK = {
    '#242442': '#eef0fc', '#242847': '#eef0fc', '#282547': '#eef0fc',
    '#6455bf': '#c2bcff', '#6055b2': '#c2bcff', '#5752c6': '#c2bcff',
    '#655eb3': '#c2bcff', '#787e9d': '#bfc5e0', '#555d7d': '#cbd0e8',
    '#6b718f': '#bfc5e0', '#555b80': '#cbd0e8', '#717692': '#bfc5e0',
    '#666c8c': '#bfc5e0', '#f0effd': '#363b58', '#f7f7fe': '#2b3047',
}


def _night_tag(tag):
    # Text and notes are HTML-escaped by the renderer. Leave their literal colors alone.
    return re.sub(r'#[0-9a-f]{6}\b', lambda m: _DARK.get(m[0], m[0]), tag[0])


class ReadingBrowser(QTextBrowser):
    def __init__(self):
        super().__init__()
        self._markup = None
        self.textChanged.connect(self._forget)

    def _forget(self):
        # clear() also removes the cached answer for a blind exercise.
        self._markup = None

    def setHtml(self, text):
        super().setHtml(re.sub(r'<[^>]+>', _night_tag, text) if is_dark(self) else text)
        self._markup = text

    def refresh_colors(self):
        if self._markup is None:
            return
        cursor = self.textCursor()
        start, end = cursor.anchor(), cursor.position()
        scroll = self.verticalScrollBar().value()
        self.setHtml(self._markup)
        cursor.setPosition(start)
        cursor.setPosition(end, cursor.MoveMode.KeepAnchor)
        self.setTextCursor(cursor)
        self.verticalScrollBar().setValue(scroll)
