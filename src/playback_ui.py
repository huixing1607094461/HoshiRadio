"""Playback keys and download feedback for the main window."""
import time
from resume353 import speed_text
from PySide6.QtCore import QEvent, QObject, Qt, QPoint
from PySide6.QtWidgets import (
    QSlider, QStyle, QStyleOptionSlider,
    QAbstractSpinBox, QApplication, QMessageBox, QComboBox, QLabel, QLineEdit,
    QPlainTextEdit, QProgressBar, QTextEdit, QVBoxLayout, QWidget,
)


class PlaybackKeys(QObject):
    def __init__(self, window):
        super().__init__(window)
        QApplication.instance().installEventFilter(self)

    def eventFilter(self, obj, event):
        kind = event.type()
        if kind not in (QEvent.KeyPress, QEvent.KeyRelease, QEvent.ShortcutOverride):
            return False
        key = event.key()
        w = self.parent()
        page = w.current_page()
        expand = (page=='studio' and event.modifiers()==Qt.ShiftModifier
                  and key in (Qt.Key_Up,Qt.Key_Down))
        special = page=='studio' and event.modifiers()==Qt.NoModifier and key in (
            Qt.Key_R,Qt.Key_A,Qt.Key_D,Qt.Key_E,Qt.Key_F11,Qt.Key_Escape)
        escape_full = key in (Qt.Key_Escape, Qt.Key_F11) and w.playback_full and event.modifiers()==Qt.NoModifier
        if escape_full:
            special = True
        elif page == 'review':
            if key == Qt.Key_Z:
                if event.modifiers() != Qt.ControlModifier:
                    return False
            elif event.modifiers() not in (Qt.NoModifier, Qt.KeypadModifier):
                return False
            elif key not in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter) and key not in w.collection.RATING_KEYS:
                return False
        elif not (expand or special) and (page != 'studio' or event.modifiers() != Qt.NoModifier or key not in
              (Qt.Key_Space, Qt.Key_Up, Qt.Key_Down, Qt.Key_Left, Qt.Key_Right)):
            return False
        host = w.full_surface or w
        modal = QApplication.activeModalWidget()
        if (not isinstance(obj, QWidget) or obj.window() not in (host, w)
                or (modal and modal is not host) or QApplication.activePopupWidget()):
            return False
        # An editor can ignore an arrow and propagate it to its parents.
        # Only handle the first delivery, never its propagated copies.
        if not escape_full and obj is not host.focusWidget() and not (obj is host and host.focusWidget() is None):
            return False
        if w.playlist_bar.isAncestorOf(obj):
            return False
        if not escape_full and isinstance(obj, (QLineEdit, QComboBox, QAbstractSpinBox, QPlainTextEdit)):
            return False
        if isinstance(obj,QTextEdit) and (page!='review' or not obj.isReadOnly()):
            return False
        event.accept()
        if kind != QEvent.KeyPress:
            return True
        if page == 'review' and not escape_full:
            if event.isAutoRepeat():
                return True
            view = w.collection
            if key == Qt.Key_Z:
                view.undo_grade()
            elif key == Qt.Key_Space:
                view.toggle_clip()
            elif key in (Qt.Key_Return, Qt.Key_Enter):
                if view.reveal.isVisible():
                    view.reveal.click()
            else:
                view.grade(view.RATING_KEYS[key])
            return True
        allow_edits = not (w.hidden_answers or w.peeking or w.downloading)
        if expand:
            if allow_edits:
                w.sentences.extend(-1 if key==Qt.Key_Up else 1)
        elif special:
            if event.isAutoRepeat():
                return True
            if key==Qt.Key_F11 or escape_full:
                w.toggle_fullscreen()
            elif key==Qt.Key_R and not w.downloading:
                w.play()
            elif allow_edits:
                if key==Qt.Key_A:w.sentences.save('save')
                elif key==Qt.Key_D:w.sentences.save('hard')
                elif key==Qt.Key_E and w.lines.currentRow() in w.cues:
                    if QMessageBox.question(w,'讲解选中内容','将发送选中台词与上下文，云端可能计费。继续？',
                            QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes:
                        (w.passage.explain if w.passage.rows else w.explain).click()
                elif key==Qt.Key_Escape and w.passage.rows:w.passage.leave()
        elif key in (Qt.Key_Up, Qt.Key_Down):
            w.vol.setValue(w.vol.value() + (5 if key == Qt.Key_Up else -5))
        elif not event.isAutoRepeat() and not w.downloading:
            if key == Qt.Key_Space:
                w.toggle_video()
            elif (w.streaming or w.start.isEnabled()) and w.cues:
                w.step(-1 if key == Qt.Key_Left else 1)
        return True


class DownloadPanel(QWidget):
    def __init__(self):
        super().__init__()
        self.setStyleSheet("""
            QWidget { background:#14263b; color:#e4f3ff; }
            QProgressBar { background:#304961; border:0; border-radius:5px; }
            QProgressBar::chunk { background:#49d4b7; border-radius:5px; }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 12, 28, 12)
        layout.addStretch()
        self.baseline = None
        self.stage = QLabel()
        self.stage.setStyleSheet('font-size:13pt;font-weight:bold')
        self.bar = QProgressBar()
        self.bar.setFixedHeight(11)
        self.bar.setTextVisible(False)
        self.bar.setAccessibleName('视频下载总进度')
        self.detail = QLabel()
        self.detail.setStyleSheet('color:#bbd4eb')
        for item in (self.stage, self.bar, self.detail):
            layout.addWidget(item)
        layout.addStretch()

    def waiting(self, stage):
        self.baseline = None
        self.stage.setText(stage)
        self.bar.setRange(0, 0)
        self.detail.setText('请稍候…')

    def transfer(self, label, received, total):
        self.stage.setText('正在下载  ·  ' + label)
        now=time.monotonic()
        if label=="音视频" or self.baseline is None or received<self.baseline[1]:
            self.baseline=(now,received)
            self.rate=''
        dt=now-self.baseline[0]
        if dt>=.35:
            self.rate=speed_text((received-self.baseline[1])/dt,total-received)
            if dt>=3:self.baseline=(now,received)
        if total:
            percent = min(100, received * 100 // total)
            self.bar.setRange(0, 100)
            self.bar.setValue(percent)
            self.detail.setText(f'{percent}%     {received/1e6:.1f} / {total/1e6:.1f} MB')
        else:
            self.bar.setRange(0, 0)
            self.detail.setText(f'已下载 {received/1e6:.1f} MB  ·  总大小待确认')
        if self.rate and received!=total:
            self.detail.setText(self.detail.text()+'   '+self.rate)


class SeekBar(QSlider):
    """Absolute pointing on the groove, with grab offset when dragging the thumb."""
    def __init__(self):
        super().__init__(Qt.Horizontal)
        self.setCursor(Qt.PointingHandCursor)
        self.setMouseTracking(True)
        self.setAccessibleDescription('悬停预览，单击跳转，按住拖动定位')
        self.setAccessibleName('播放进度')
        self._grab = 0
        self.preview = None
        self.rangeChanged.connect(self.dismiss)

    def attach_preview(self, stage, describe):
        # Keep the label out of the layout, with no focus or pointer capture.
        self.describe = describe
        self.stage = stage
        self.preview = QLabel(stage.parentWidget())
        self.preview.setObjectName('scrub')
        self.preview.setTextFormat(Qt.PlainText)
        self.preview.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.preview.hide()
        self.preview.ensurePolished()

    def dismiss(self, *_):
        if self.preview is not None:
            self.preview.hide()
            self.preview.clear()

    def preview_at(self, ms, x):
        if self.preview is None or self.maximum() <= self.minimum():
            return
        tip = self.preview
        width = min(440, self.width()-24)
        if width < 60:
            self.dismiss()
            return
        text = ' '.join(self.describe(ms).split())
        tip.setText(tip.fontMetrics().elidedText(text, Qt.ElideRight, width-24))
        tip.adjustSize()
        left = min(self.width()-tip.width(), max(0, round(x-tip.width()/2)))
        anchor = self.mapTo(tip.parentWidget(), QPoint(left, 0))
        anchor.setY(self.stage.geometry().bottom()-tip.height()-10)
        tip.move(anchor)
        tip.raise_()
        tip.show()

    def leaveEvent(self, event):
        if not self.isSliderDown():
            self.dismiss()
        super().leaveEvent(event)

    def hideEvent(self, event):
        self.dismiss()
        super().hideEvent(event)

    def resizeEvent(self, event):
        self.dismiss()
        super().resizeEvent(event)

    def handle(self):
        opt = QStyleOptionSlider()
        self.initStyleOption(opt)
        rect = self.style().subControlRect(QStyle.CC_Slider, opt, QStyle.SC_SliderHandle, self)
        return rect, opt.upsideDown

    def point_value(self, event, grab=0):
        rect, reverse = self.handle()
        span = max(1, self.width() - rect.width())
        x = round(event.position().x() - rect.width()/2 - grab)
        return QStyle.sliderValueFromPosition(
            self.minimum(), self.maximum(), max(0, min(x, span)), span, reverse)

    def move_to(self, event):
        value = self.point_value(event, self._grab)
        self.setSliderPosition(value)
        self.preview_at(value, event.position().x()-self._grab)

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton or self.maximum() <= self.minimum():
            return super().mousePressEvent(event)
        rect, _ = self.handle()
        x = event.position().x()
        self._grab = x - rect.x() - rect.width()/2 if rect.left() <= x <= rect.right() else 0
        self.setSliderDown(True)
        self.move_to(event)
        event.accept()

    def mouseMoveEvent(self, event):
        if self.isSliderDown() and event.buttons() & Qt.LeftButton:
            self.move_to(event)
            event.accept()
        else:
            self.preview_at(self.point_value(event), event.position().x())
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.isSliderDown():
            self.move_to(event)
            self.setSliderDown(False)
            self.dismiss()
            event.accept()
        else:
            super().mouseReleaseEvent(event)
