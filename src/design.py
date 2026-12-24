"""Widget styles and reusable navigation."""
from PySide6.QtCore import Qt, QSize, QPointF
from PySide6.QtGui import QPainter, QPen, QColor
from PySide6.QtWidgets import QComboBox, QSpinBox, QDoubleSpinBox, QCheckBox
from PySide6.QtWidgets import QPushButton, QFrame, QHBoxLayout, QVBoxLayout, QLabel
from twilight import icon, IRIS, INK

STYLE = """
QWidget { font:14px "Microsoft YaHei UI"; color:#252945 }
QWidget#root, QDialog {background:#f5f6fb}
QLabel, QCheckBox, QScrollArea, QScrollArea>QWidget>QWidget {background:transparent}
QFrame#nav {background:#ffffff; border-bottom:1px solid #e3e5f1}
QFrame#panel {background:white; border:1px solid #e6e7f2; border-radius:16px}
QFrame#program {background:white;border:1px solid #e1e3f0;border-radius:16px}
QFrame#program:hover {border-color:#a09bea;background:#fdfcff}
QFrame#soft {background:#eeedfb;border-radius:12px}
QLabel#brand {font-size:20px;font-weight:700;color:#232345}
QLabel#title {font-size:21px;font-weight:700;color:#232345}
QLabel#head {font-size:16px;font-weight:700}
QLabel#muted {color:#606784;font-size:13px}
QLabel#hint {color:#666c89;font-size:12px}
QLabel#heroTitle {font-size:28px;font-weight:700;color:white}
QLabel#heroLabel {color:#c7c5ff;font-size:13px;font-weight:600;letter-spacing:1px}
QLabel#eyebrow {font-size:12px;font-weight:700;letter-spacing:2px;color:#6861c8}
QLabel#white {color:#f2edff;font-size:14px}
QLabel#timecode {font:600 13px "Consolas";color:#555875;padding-left:4px}
QLabel#scrub {background:#252447;color:white;font-size:14px;font-weight:600;border-radius:9px;padding:7px 11px}
QLabel#badge {background:#aa181933;color:white;font-size:12px;border-radius:6px;padding:3px 7px}
QLabel#tag {background:#edeafd;color:#544caf;font-size:12px;font-weight:600;border-radius:6px;padding:4px 7px}
QLabel#keycap {background:white;color:#554fad;border:1px solid #d6d3f1;border-bottom:3px solid #d6d3f1;border-radius:7px;padding:4px 11px;font-size:13px;font-weight:600}
QLabel#spark {font-size:28px;color:#847be4}
QPushButton {padding:7px 11px;background:#eeeef9;color:#3b4164;border:none;border-radius:9px;font-weight:500}
QPushButton:hover {background:#e0dffc;color:#3d349a}
QPushButton:pressed {background:#cfcbf6}
QPushButton#go, QPushButton:checked {background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #665bdb,stop:1 #4942b2);color:white;font-weight:600}
QPushButton#go:hover {background:#433bb2}
QPushButton#navTab {background:transparent;padding:10px 17px;color:#666a88;font-weight:600}
QPushButton#navTab:hover, QPushButton#navTab:checked {background:#eeedfd;color:#504abf}
QWidget#stationNav QPushButton#navTab {padding:8px 15px;background:transparent;color:#595f7e}
QWidget#stationNav QPushButton#navTab:hover {background:#70ffffff;color:#4940ad}
QWidget#stationNav QPushButton#navTab:checked {background:transparent;color:#5146bf}
QPushButton#ghost {background:transparent;color:#525977}
QPushButton#ghost:hover {background:#eeeefd}
QPushButton#hero {background:white;color:#332d82;font-weight:700;padding:10px 20px;border-radius:11px}
QPushButton#hero:hover {background:#e9e5ff}
QPushButton#icon {background:#f1f2fa;border-radius:10px;padding:8px}
QPushButton#icon:hover {background:#e5e5fb}
QPushButton#go:pressed,QPushButton#hero:pressed {background:#383293;color:white}
QPushButton:disabled,QPushButton#go:disabled {background:#eff0f6;color:#9fa4b8}
QPushButton:focus {outline:2px solid #8984dd;outline-offset:-2px}
QLineEdit,QComboBox,QSpinBox,QDoubleSpinBox,QPlainTextEdit,QListWidget {
 background:#fff;border:1px solid #dedfee;border-radius:9px;padding:7px 9px;selection-background-color:#6259ce;selection-color:white}
QLineEdit:focus,QComboBox:focus,QPlainTextEdit:focus {border:1px solid #8079df}
QLineEdit#jp {font:17px "Yu Gothic UI";font-weight:600}
QLineEdit:disabled {background:#f0f1f7}
QComboBox,QSpinBox,QDoubleSpinBox {padding:5px 8px}
QComboBox[custom="true"]::drop-down {border:0;width:22px}
QDoubleSpinBox[custom="true"]::up-button,QDoubleSpinBox[custom="true"]::down-button,
QSpinBox[custom="true"]::up-button,QSpinBox[custom="true"]::down-button {width:23px;background:transparent;border:0}
QCheckBox::indicator {width:13px;height:13px;border:1px solid #bdc2db;background:#fcfcff;border-radius:5px}
QCheckBox::indicator:hover {border:1px solid #6962cb}
QCheckBox::indicator:checked {background:#625acf;border:1px solid #625acf}
QCheckBox::indicator:disabled {background:#e2e2ef}
QComboBox QAbstractItemView {background:white;selection-background-color:#e9e8ff;selection-color:#38309a}
QCheckBox {spacing:5px;color:#4a5174;font-size:13px}
QCheckBox:disabled {color:#9a9fb4}
QListWidget {padding:3px;border:0;background:white;outline:0}
QListWidget::item {padding:9px 10px;border-radius:7px}
QListWidget::item:hover {background:#f6f5ff}
QListWidget::item:selected {background:#edecff;color:#40369e;font-weight:600;border-left:3px solid #7166d7;padding-left:7px}
QPlainTextEdit {font-size:15px;padding:11px;background:#f9f9fe;border:none}
QSlider::groove:horizontal {height:5px;background:#dfe1f0;border-radius:2px}
QSlider::sub-page:horizontal {background:#625acf;border-radius:2px}
QSlider::handle:horizontal {background:#625acf;width:12px;margin:-4px 0;border-radius:6px}
QSlider:horizontal {min-height:16px}
QScrollArea {border:none}
QScrollBar:vertical {background:transparent;width:9px;margin:0}
QScrollBar::handle:vertical {background:#c9cbe0;border-radius:4px;min-height:25px}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0}
QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical {background:transparent}
QSplitter::handle {background:transparent}
QProgressBar {background:#ececf8;border:none;border-radius:2px}
QProgressBar::chunk {background:qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #655bd6,stop:1 #9587ef);border-radius:2px}
QMenu {background:white;padding:5px;border:1px solid #d6d8e8}
QMenu::item {padding:7px 20px}
QMenu::item:selected {background:#eceaff;color:#5249b7}
QToolTip {background:#202343;color:white;padding:5px;border:0}
"""


def label(text, style=''):
    widget=QLabel(str(text))
    widget.setTextFormat(Qt.PlainText)
    widget.setObjectName(style)
    return widget


def button(text, fn=None, style='', symbol=None):
    b=QPushButton(text)
    b.setObjectName(style)
    b.setCursor(Qt.PointingHandCursor)
    if fn:
        b.clicked.connect(fn)
    if symbol:
        b.setIcon(icon(symbol, 'white' if style=='go' else IRIS if style=='hero' else INK))
        b.setIconSize(QSize(18,18))
    return b


def row(parent, *items, gap=8):
    box=QHBoxLayout()
    box.setSpacing(gap)
    for w in items:
        if w is None:
            box.addStretch()
        else:
            box.addWidget(w)
    parent.addLayout(box)
    return box


def panel(pad=14, gap=9, style='panel'):
    frame=QFrame()
    frame.setObjectName(style)
    body=QVBoxLayout(frame)
    body.setContentsMargins(pad,pad,pad,pad)
    body.setSpacing(gap)
    return frame,body



class Arrows:
    def __init__(self,*args):
        super().__init__(*args)
        self.setProperty('custom',True)

    def paintEvent(self,event):
        super().paintEvent(event)
        p=QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor('#707594'),1.5,Qt.SolidLine,Qt.RoundCap))
        x=self.width()-13
        spin=isinstance(self,(QSpinBox,QDoubleSpinBox))
        for sign in ((-1,1) if spin else (1,)):
            y=self.height()*(.5+sign*.23 if spin else .5)
            for dx in (-3.5,3.5):
                p.drawLine(QPointF(x+dx,y-sign*1.5),QPointF(x,y+sign*1.5))
        p.end()


class Choice(Arrows, QComboBox):
    pass


class Percent(Arrows, QSpinBox):
    pass


class Offset(Arrows, QDoubleSpinBox):
    pass


class Check(QCheckBox):
    def paintEvent(self,event):
        super().paintEvent(event)
        if self.isChecked():
            p=QPainter(self)
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(QPen(QColor('white'),1.6,Qt.SolidLine,Qt.RoundCap))
            y=self.height()/2
            p.drawLine(QPointF(4,y),QPointF(7,y+3))
            p.drawLine(QPointF(7,y+3),QPointF(11,y-3))
            p.end()
