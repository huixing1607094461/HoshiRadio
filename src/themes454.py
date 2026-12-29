"""Resolve a library's color preference without changing the process-wide theme."""
from dataclasses import dataclass, replace

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication, QPalette, QColor


@dataclass(frozen=True)
class Theme:
    name: str
    accent: str
    surface: str


THEMES = {
    'light': Theme('浅色', '#625acf', '#f5f6fb'),
    'dark': Theme('深色', '#6b5bd6', '#151826'),
    'system': Theme('跟随系统', '#625acf', '#f5f6fb'),
}


def _check(key):
    if type(key) is not str or key not in THEMES:
        raise ValueError('请选择浅色、深色或跟随系统。')


def preset(settings, key):
    _check(key)
    return replace(settings, theme=key)


def effective(key, scheme=None):
    _check(key)
    if key != 'system':
        return key
    if scheme is None and QGuiApplication.instance() is not None:
        scheme = QGuiApplication.styleHints().colorScheme()
    return 'dark' if scheme == Qt.ColorScheme.Dark else 'light'


def is_dark(widget):
    while widget is not None:
        dark = widget.property('dark')
        if dark is not None:
            return bool(dark)
        widget = widget.parentWidget()
    return effective('system') == 'dark'


def stylesheet(key):
    from design import STYLE, DARK_STYLE
    return DARK_STYLE if effective(key) == 'dark' else STYLE


def palette(mode):
    """Give plain Qt controls and rich text a consistent window-local fallback."""
    dark = effective(mode) == 'dark'
    result = QPalette()
    for role, light, night in (
        (QPalette.Window, '#f5f6fb', '#151826'),
        (QPalette.Base, '#ffffff', '#202437'),
        (QPalette.AlternateBase, '#f5f6fb', '#2b3047'),
        (QPalette.Button, '#eeeef9', '#333851'),
        (QPalette.Highlight, '#6259ce', '#6b5bd6'),
        (QPalette.HighlightedText, '#ffffff', '#ffffff'),
        (QPalette.Link, '#5146bf', '#c2bcff'),
        (QPalette.LinkVisited, '#7841a0', '#dfa8fa'),
        (QPalette.PlaceholderText, '#676b84', '#b0b5cf'),
    ):
        result.setColor(role, QColor(night if dark else light))
    for role in (QPalette.Text, QPalette.WindowText, QPalette.ButtonText):
        result.setColor(role, QColor('#eef0fc' if dark else '#252945'))
        result.setColor(QPalette.Disabled, role, QColor('#a7abc3' if dark else '#71748c'))
    return result
