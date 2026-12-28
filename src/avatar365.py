"""Local-only square avatar editor. The saved PNG contains newly rendered pixels."""
from PySide6.QtCore import Qt, QPointF, QRectF, QSaveFile, QIODevice
from PySide6.QtGui import QImage, QImageReader, QPainter, QPainterPath, QPixmap, QColor
from PySide6.QtWidgets import QDialog, QSlider, QVBoxLayout, QWidget

from design import button, label, row
from twilight import icon


def read_image(path):
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    size = reader.size()
    if (reader.format().data().lower() not in (b'jpeg', b'png', b'webp', b'bmp')
            or not size.isValid() or size.width() * size.height() > 32_000_000):
        raise ValueError
    image = reader.read()
    if image.isNull():
        raise ValueError
    return image


def portrait(path=None):
    pixmap = QPixmap(180, 180)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    circle = QPainterPath()
    circle.addEllipse(QRectF(0, 0, 180, 180))
    painter.setClipPath(circle)
    painter.fillRect(pixmap.rect(), QColor('#f2f0ff'))
    try:
        if not path or not path.is_file():
            raise ValueError
        painter.drawImage(pixmap.rect(), read_image(path))
    except (ValueError, OSError):
        painter.drawPixmap(42, 42, icon('person').pixmap(96, 96))
    finally:
        painter.end()
    return pixmap.scaled(90, 90, Qt.KeepAspectRatio, Qt.SmoothTransformation)


class Crop(QWidget):
    def __init__(self, image):
        super().__init__()
        self.setFixedSize(300, 300)
        self.setCursor(Qt.OpenHandCursor)
        self.image = image
        self.center = QPointF(image.width() / 2, image.height() / 2)
        self.anchor = None
        self.zoom(100)

    def zoom(self, percent):
        self.side = min(self.image.width(), self.image.height()) * 100 / percent
        self.clamp()

    def clamp(self):
        half = self.side / 2
        self.center.setX(max(half, min(self.center.x(), self.image.width() - half)))
        self.center.setY(max(half, min(self.center.y(), self.image.height() - half)))
        self.update()

    def mousePressEvent(self, event):
        self.anchor = event.position()
        self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        if self.anchor is not None:
            self.center += (self.anchor - event.position()) * (self.side / self.width())
            self.anchor = event.position()
            self.clamp()

    def mouseReleaseEvent(self, event):
        self.anchor = None
        self.setCursor(Qt.OpenHandCursor)

    def draw(self, painter, rect):
        source = QRectF(0, 0, self.side, self.side)
        source.moveCenter(self.center)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.drawImage(QRectF(rect), self.image, source)

    def paintEvent(self, event):
        painter = QPainter(self)
        self.draw(painter, self.rect())
        mask = QPainterPath()
        mask.addRect(QRectF(self.rect()))
        mask.addEllipse(QRectF(self.rect()))
        painter.setRenderHint(QPainter.Antialiasing)
        painter.fillPath(mask, QColor(15, 16, 45, 150))
        painter.end()

    def save(self, path):
        image = QImage(320, 320, QImage.Format_ARGB32)
        image.fill(Qt.transparent)
        painter = QPainter(image)
        self.draw(painter, image.rect())
        painter.end()
        file = QSaveFile(str(path))
        if not (file.open(QIODevice.WriteOnly) and image.save(file, 'PNG') and file.commit()):
            raise OSError


class AvatarDialog(QDialog):
    def __init__(self, parent, image):
        super().__init__(parent)
        self.setWindowTitle('裁剪头像')
        box = QVBoxLayout(self)
        box.setContentsMargins(22, 20, 22, 20)
        box.setSpacing(14)
        box.addWidget(label('拖动图片调整位置，圆内为显示范围', 'head'))
        self.crop = Crop(image)
        box.addWidget(self.crop, 0, Qt.AlignCenter)
        slider = QSlider(Qt.Horizontal)
        slider.setRange(100, 400)
        slider.setAccessibleName('缩放头像')
        slider.valueChanged.connect(self.crop.zoom)
        row(box, label('缩放'), slider)
        box.addWidget(label('仅在当前账号的本机学习库保存方形副本。', 'muted'))
        row(box, None, button('取消', self.reject), button('保存头像', self.accept, 'go'))
