"""A keyboard-navigable grid of file icons. Drawing never reads the media."""
from PySide6.QtCore import QCoreApplication, QEvent, QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (QColor, QFont, QFontMetrics, QIcon, QLinearGradient, QPainter,
                           QPainterPath, QPalette, QPen, QPixmap, QPolygonF, QTextLayout, QTextOption)
from PySide6.QtWidgets import (QListWidget, QListWidgetItem, QScrollArea, QSizePolicy, QStyle,
                               QStyledItemDelegate)

_HEIGHT = 86


def _icon(video, dark):
    # Two shared high-resolution glyphs per palette, independent of system file associations.
    pix = QPixmap(216, 216)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.scale(3, 3)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    top, bottom = ('#9786ff', '#5445cd') if video else ('#2ec9bb', '#087977')
    gradient = QLinearGradient(16, 4, 48, 68)
    gradient.setColorAt(0, QColor(top).lighter(110 if dark else 100))
    gradient.setColorAt(1, QColor(bottom).lighter(125 if dark else 100))
    sheet = QPainterPath(QPointF(18, 3))
    sheet.lineTo(44, 3)
    sheet.lineTo(62, 21)
    sheet.lineTo(62, 61)
    sheet.quadTo(62, 69, 54, 69)
    sheet.lineTo(18, 69)
    sheet.quadTo(10, 69, 10, 61)
    sheet.lineTo(10, 11)
    sheet.quadTo(10, 3, 18, 3)
    p.fillPath(sheet, gradient)
    fold = QPainterPath(QPointF(44, 3))
    fold.lineTo(44, 15)
    fold.quadTo(44, 21, 50, 21)
    fold.lineTo(62, 21)
    p.fillPath(fold, QColor(255, 255, 255, 140))
    p.setBrush(Qt.white)
    if video:
        p.drawPolygon(QPolygonF([QPointF(29, 29), QPointF(48, 41), QPointF(29, 53)]))
    else:
        p.setPen(QPen(Qt.white, 3.5, Qt.SolidLine, Qt.RoundCap))
        for x, height in zip(range(24, 49, 6), (4, 10, 14, 7, 3)):
            p.drawLine(x, 41-height, x, 41+height)
    p.end()
    return QIcon(pix)


def _lines(name, font, width):
    metrics = QFontMetrics(font)
    length = metrics.horizontalAdvance(name)
    if length <= width:
        return (name,)
    stem, dot, ext = name.rpartition('.')
    suffix = dot + ext
    if not stem or width <= metrics.horizontalAdvance('…'+suffix):
        return (metrics.elidedText(name, Qt.ElideLeft, max(1, width)),)
    layout = QTextLayout(stem, font)
    option = QTextOption()
    option.setWrapMode(QTextOption.WrapAnywhere)
    layout.setTextOption(option)
    layout.beginLayout()
    first = layout.createLine()
    first.setLineWidth(min(width, length/2 + metrics.averageCharWidth()))
    layout.endLayout()
    # QTextLine positions count UTF-16 units, including surrogate pairs.
    raw, end = stem.encode('utf-16-le'), 2 * first.textLength()
    tail = raw[end:].decode('utf-16-le').lstrip()
    return (raw[:end].decode('utf-16-le').rstrip(),
            metrics.elidedText(tail, Qt.ElideMiddle, width - metrics.horizontalAdvance(suffix)) + suffix)


def _preview(painter, area, image, video):
    target = QRectF()
    target.setSize(image.size().scaled(area.size(), Qt.KeepAspectRatio).toSizeF())
    target.moveCenter(QRectF(area).center())
    painter.save()
    painter.setRenderHint(QPainter.SmoothPixmapTransform)
    shape = QPainterPath()
    shape.addRoundedRect(target, 8, 8)
    painter.setClipPath(shape, Qt.IntersectClip)
    painter.drawImage(target, image)
    if target.width() >= 36 and target.height() >= 28:
        painter.translate(target.right()-16, target.bottom()-15)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(19, 22, 39, 190))
        painter.drawEllipse(QPointF(), 11, 11)
        painter.setBrush(Qt.white)
        if video:
            painter.drawPolygon(QPolygonF([QPointF(-3, -5), QPointF(5, 0), QPointF(-3, 5)]))
        else:
            painter.setPen(QPen(Qt.white, 2, Qt.SolidLine, Qt.RoundCap))
            for x, h in zip(range(-6, 7, 3), (1, 3, 6, 4, 2)):
                painter.drawLine(x, -h, x, h)
    painter.restore()


class _Tile(QStyledItemDelegate):
    def sizeHint(self, option, index):
        return self.parent().gridSize()

    def paint(self, painter, option, index):
        kind, name, size, modified = index.data(Qt.UserRole)
        palette = option.palette
        rect = option.rect.adjusted(5, 5, -5, -5)
        if rect.width() <= 16:
            return
        selected = option.state & QStyle.State_Selected
        focus = option.state & QStyle.State_HasFocus
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        if selected or focus or option.state & QStyle.State_MouseOver:
            tint = palette.color(QPalette.Highlight)
            if palette.base().color().lightness() < 128:
                tint = tint.lighter(160)
            painter.setPen(QPen(tint, 2 if focus else 1) if selected or focus else Qt.NoPen)
            tint.setAlpha(32 if selected else 14)
            painter.setBrush(tint)
            painter.drawRoundedRect(rect, 12, 12)
        rect.adjust(8, 8, -8, -8)
        painter.setClipRect(rect, Qt.IntersectClip)
        area = QRect(rect.left(), rect.top(), rect.width(), _HEIGHT)
        previews = self.parent().previews
        image = previews.image(index.row()) if previews else None
        if image is None:
            index.data(Qt.DecorationRole).paint(painter, area)
        else:
            _preview(painter, area, image, kind == '视频')
        title = QFont(option.font)
        title.setWeight(QFont.Medium)
        painter.setFont(title)
        painter.setPen(palette.color(QPalette.Text))
        lines = _lines(name, title, rect.width())
        h = painter.fontMetrics().height()
        y = rect.top()+_HEIGHT+4 + (2-len(lines))*h//2
        for line in lines:
            painter.drawText(QRect(rect.left(), y, rect.width(), h), Qt.AlignCenter, line)
            y += h
        small = QFont(option.font)
        small.setPixelSize(12)
        painter.setFont(small)
        secondary = palette.color(QPalette.Text)
        secondary.setAlpha(200)
        painter.setPen(secondary)
        y = rect.top()+_HEIGHT+8 + 2*h
        for text in (f'{kind}   ·   {size}', modified):
            painter.drawText(QRect(rect.left(), y, rect.width(), 18), Qt.AlignCenter,
                             painter.fontMetrics().elidedText(text, Qt.ElideRight, rect.width()))
            y += 18
        painter.restore()


class MediaGrid(QListWidget):
    resized = Signal()

    def __init__(self):
        super().__init__()
        self.previews = None
        self.columns = 1
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setViewMode(QListWidget.IconMode)
        self.setMovement(QListWidget.Static)
        self.setResizeMode(QListWidget.Adjust)
        self.setUniformItemSizes(True)
        self.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setMouseTracking(True)
        self.setItemDelegate(_Tile(self))
        self._fit()
        self._icons()

    def sizeHint(self):
        # Reserve two rows on first show so the outer page can reveal the
        # section before the asynchronous scan finishes. Empty lists are hidden.
        rows = 1 if 0 < self.count() <= self.columns else 2
        return QSize(0, rows * self.gridSize().height() + 2 * self.frameWidth())

    def _fit(self):
        # IconMode reserves space for the scrollbar even while it is hidden.
        bar = self.verticalScrollBar()
        reserve = self.style().pixelMetric(QStyle.PM_ScrollBarExtent, None, bar)
        width = max(1, self.maximumViewportSize().width()-reserve-1)
        columns = max(1, (width+40)//174)
        size = QSize(width//columns, _HEIGHT+74 + 2*self.fontMetrics().height())
        if size != self.gridSize() or self.columns != columns:
            self.columns = columns
            self.setGridSize(size)
            self.updateGeometry()

    def visible_rows(self):
        height = self.gridSize().height()
        top = self.verticalScrollBar().value()
        start = top//height * self.columns
        end = ((top + self.viewport().height() + height-1)//height) * self.columns
        return range(start, min(end, self.count()))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()
        self.resized.emit()

    def wheelEvent(self, event):
        super().wheelEvent(event)
        if not event.isAccepted() and event.angleDelta().y():
            # Pass unconsumed wheel steps to the profile page at either edge.
            outer = self.parentWidget()
            while outer is not None and not isinstance(outer, QScrollArea):
                outer = outer.parentWidget()
            if outer is not None:
                QCoreApplication.sendEvent(outer.verticalScrollBar(), event)

    def mousePressEvent(self, event):
        super().mousePressEvent(event)
        if event.button() == Qt.LeftButton and self.itemAt(event.position().toPoint()) is None:
            self.setCurrentRow(-1)

    def _icons(self):
        dark = self.palette().base().color().lightness() < 128
        self.icons = {'视频': _icon(True, dark), '音频': _icon(False, dark)}
        for i in range(self.count()):
            item = self.item(i)
            item.setIcon(self.icons[item.data(Qt.UserRole)[0]])

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.PaletteChange:
            self._icons()
        elif event.type() == QEvent.FontChange:
            self._fit()

    def add_file(self, kind, name, size, modified):
        item = QListWidgetItem(self.icons[kind], '    '.join((name, kind, size, modified)))
        item.setData(Qt.UserRole, (kind, name, size, modified))
        item.setToolTip(name)
        self.addItem(item)
