"""Local font choices for studio reading surfaces, in logical pixels."""
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QFontDatabase, QGuiApplication
from PySide6.QtWidgets import QFrame, QListWidget, QScrollArea, QVBoxLayout, QWidget


def family(font, *, chinese=False):
    # Only fixed candidates can reach a style sheet, never a value from JSON.
    preferred = {
        'gothic': ('MS Gothic', 'MS PGothic', 'Noto Sans Mono CJK JP', 'Meiryo'),
        'serif': ('Yu Mincho', 'MS Mincho', 'Noto Serif CJK JP', 'Hiragino Mincho ProN', 'SimSun'),
    }.get(font, ())
    jp = ('Yu Gothic UI', 'Yu Gothic', 'Hiragino Sans', 'Noto Sans CJK JP', 'Meiryo')
    zh = ('Microsoft YaHei UI', 'Microsoft YaHei', 'PingFang SC', 'Noto Sans CJK SC')
    candidates = preferred + (zh + jp if chinese else jp + zh)
    installed = set(QFontDatabase.families()) if QGuiApplication.instance() else set()
    return next((name for name in candidates if name in installed), 'sans-serif')


class CaptionArea(QScrollArea):
    """Fit the current captions to the video and scroll unusually long lines."""
    def __init__(self, jp, zh, stage):
        super().__init__()
        self.labels = jp, zh
        self.stage = stage
        self.content = ()
        self.setFrameShape(QFrame.NoFrame)
        self.setFocusPolicy(Qt.NoFocus)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setStyleSheet('QScrollArea {background:transparent;border:none}')
        body = QWidget()
        box = QVBoxLayout(body)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        for caption in self.labels:
            caption.setMaximumHeight(16777215)
            box.addWidget(caption)
        self.setWidget(body)
        body.setAutoFillBackground(False)
        self.viewport().setAutoFillBackground(False)
        self.setFixedHeight(0)
        stage.installEventFilter(self)

    def eventFilter(self, obj, event):
        if ((obj is self.widget() and event.type() == QEvent.LayoutRequest)
                or (obj is self.stage and event.type() == QEvent.Resize)):
            self._fit()
        return super().eventFilter(obj, event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()

    def _fit(self):
        shown = [label for label in self.labels if not label.isHidden()]
        width = max(1, self.width())
        limit = max(58, min(180, int(self.stage.height() * .45)))
        height = sum(label.heightForWidth(width) for label in shown)
        if height > limit:
            width = max(1, width - self.verticalScrollBar().sizeHint().width())
            height = sum(label.heightForWidth(width) for label in shown)
        self.widget().resize(width, height)
        if self.height() != min(height, limit):
            self.setFixedHeight(min(height, limit))
        content = tuple(label.text() for label in shown)
        if content != self.content:
            self.content = content
            self.verticalScrollBar().setValue(0)


class ReadingStyle:
    def __init__(self, w):
        self.host = w
        self.current = None
        self.styles = {}

    def _style(self, widget, name, pixels):
        base = self.styles.setdefault(widget, widget.styleSheet())
        font = f'font-family:"{name}";font-size:{pixels}px'
        if '{' in base:
            selector = 'QListWidget' if isinstance(widget, QListWidget) else 'QPlainTextEdit'
            widget.setStyleSheet(base + f' {selector} {{{font}}}')
        else:
            widget.setStyleSheet(f'{base};{font}' if base else font)
        widget.ensurePolished()

    def apply(self, settings):
        key = settings.font, settings.size
        if key == self.current:
            return
        w = self.host
        jp = family(settings.font)
        zh = family(settings.font, chinese=True)
        for widget, name, size in (
            (w.jp_caption, jp, 17), (w.zh_caption, zh, 14), (w.lines, jp, 14),
            (w.edit, jp, 17), (w.guide, jp, 15), (w.ocrline, zh, 14),
            (w.passage.source, jp, 16), (w.passage.output, zh, 15),
            (w.passage.notes, zh, 15), (w.notes, zh, 15), (w.blind_note, zh, 15),
        ):
            self._style(widget, name, size + settings.size)
        for caption in (w.jp_caption, w.zh_caption):
            height = caption.fontMetrics().height()
            caption.setMinimumHeight(height + 6)
        w.guide.setWordWrap(True)
        w.lines.doItemsLayout()
        w.words.reading_family = jp
        w.words.reading_size = settings.size
        w.words.reflow()
        if w.jp_caption.text():
            w.captions()
        self.current = key
