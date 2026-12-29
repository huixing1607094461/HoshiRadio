"""Scope explicit widget colors and late-created dialogs to one library."""
from PySide6.QtCore import QEvent, QObject
from PySide6.QtWidgets import QApplication, QPushButton, QWidget

from design import dark_sheet
from themes454 import palette, stylesheet
from twilight import INK, IRIS, icon


class WindowColors(QObject):
    def __init__(self, host):
        super().__init__(host)
        self.host = host
        self.mode = None

    def apply(self, mode):
        self.shutdown()
        self.mode = mode
        dark = mode == 'dark'
        self.host.setProperty('dark', dark)
        self.host.setPalette(palette(mode))
        self.host.setStyleSheet(stylesheet(mode))
        for widget in self.host.findChildren(QWidget):
            self._adapt(widget, dark)
        if dark:
            QApplication.instance().installEventFilter(self)

    def shutdown(self):
        if self.mode == 'dark':
            QApplication.instance().removeEventFilter(self)

    def eventFilter(self, obj, event):
        if (event.type() in (QEvent.Polish, QEvent.Show, QEvent.StyleChange)
                and isinstance(obj, QWidget) and obj is not self.host
                and (obj.styleSheet() or isinstance(obj, QPushButton))):
            # A dialog is a separate native window, but still has a Qt owner.
            owner = obj.parentWidget()
            while owner is not None and owner is not self.host:
                owner = owner.parentWidget()
            if owner is self.host:
                self._adapt(obj, True)
        return False

    @staticmethod
    def _adapt(widget, dark):
        if isinstance(widget, QPushButton) and (glyph := widget.property('glyph')):
            selected = widget.objectName() == 'navTab' and widget.isChecked()
            tint = ('#d6d2ff' if selected else '#c7cbe0') if dark else (
                IRIS if selected or widget.objectName() in ('hero', 'accountSection') else INK)
            if getattr(widget, '_glyph_tint', None) != tint:
                widget._glyph_tint = tint
                widget.setIcon(icon(glyph, tint))
        # A local sheet takes precedence over a window rule, even a more specific one.
        # Restore the original only if application code hasn't changed it meanwhile.
        current = widget.styleSheet()
        original, night = getattr(widget, '_local_colors', (None, None))
        if current == night:
            if not dark:
                del widget._local_colors
                widget.setStyleSheet(original)
        elif dark and current and 'QWidget#root' not in current:
            replacement = dark_sheet(current)
            if replacement != current:
                widget._local_colors = current, replacement
                widget.setStyleSheet(replacement)
