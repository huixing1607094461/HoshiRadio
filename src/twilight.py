"""Station artwork, backgrounds and control glyphs."""
from functools import lru_cache
from pathlib import Path
import sys
import math
import random
from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtGui import (QColor, QImage, QPainter, QPainterPath, QPen, QPolygonF, QPixmap,
                           QIcon, QLinearGradient, QRadialGradient)
from PySide6.QtWidgets import QWidget, QLabel

INK = '#222644'
IRIS = '#5752c6'
GLYPHS = {
    'home': '2,11 12,3 22,11;5,9 5,21 10,21 10,15 14,15 14,21 19,21 19,9',
    'person': '3,21 3,19 4,16 7,14 17,14 20,16 21,19 21,21',
    'shelf': '3,4 8,4 8,20 3,20 3,4;12,4 12,20;16,5 20,4 23,19 19,20 16,5',
    'play': '6,3 21,12 6,21 6,3',
    'pause': '8,5 8,19;16,5 16,19',
    'search': '16,16 21,21',
    'save': '6,3 18,3 18,21 12,17 6,21 6,3',
    'plus': '4,12 20,12;12,4 12,20',
    'settings': '3,7 7,7;11,7 21,7;3,17 13,17;17,17 21,17',
    'archive': '3,4 21,4 21,9 3,9 3,4;5,10 5,20 19,20 19,10;10,13 14,13',
    'notes': '4,3 20,3 20,21 4,21 4,3;8,8 16,8;8,12 16,12;8,16 12,16',
    'link': '10,15 14,11;7,10 4,13 3,16 4,19 7,21 10,20 13,17;11,7 14,4 17,3 20,5 21,8 20,11 17,14',
    'focus': '3,9 3,3 9,3;15,3 21,3 21,9;3,15 3,21 9,21;15,21 21,21 21,15',
    'wave': '3,10 3,14;7,6 7,18;12,3 12,21;17,7 17,17;21,10 21,14',
    'leftPanel': '3,4 21,4 21,20 3,20 3,4;9,4 9,20',
    'rightPanel': '3,4 21,4 21,20 3,20 3,4;15,4 15,20',
    'sound': '3,9 7,9 12,5 12,19 7,15 3,15 3,9;16,9 17,12 16,15;19,6 21,12 19,18',
    'menu': '',
}


def icon(key, color=INK):
    pm = QPixmap(48,48)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(2,2)
    p.setPen(QPen(QColor(color), 1.85, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    for stroke in GLYPHS[key].split(';'):
        if stroke:
            p.drawPolyline(QPolygonF([QPointF(*map(float, pt.split(','))) for pt in stroke.split()]))
    if key == 'search':
        p.drawEllipse(QPointF(10,10),7.5,7.5)
    if key == 'person':
        p.drawEllipse(QPointF(12,6.5),4,4)
    if key == 'settings':
        for x,y in [(9,7),(15,17)]:
            p.drawEllipse(QPointF(x,y),2.3,2.3)
    if key == 'menu':
        p.setBrush(QColor(color))
        for x in (5,12,19):
            p.drawEllipse(QPointF(x,12),0.8,0.8)
    p.end()
    return QIcon(pm)


def star(p, x, y, s, c):
    p.setBrush(QColor(c))
    p.setPen(Qt.NoPen)
    p.drawPolygon(QPolygonF([QPointF(x+s*dx,y+s*dy) for dx,dy in
        [(0,-1),(.19,-.21),(.8,0),(.19,.21),(0,1),(-.19,.21),(-.8,0),(-.19,-.21)]]))


def station_icon():
    root = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parents[1]))
    return QIcon(str(root / 'assets' / 'HoshiRadio.ico'))


class Emblem(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(42,42)
        self.icon = station_icon()

    def paintEvent(self, event):
        p = QPainter(self)
        if self.icon.availableSizes():
            self.icon.paint(p, self.rect())
            p.end()
            return
        # Retain the previous star if an incomplete installation lacks the icon.
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        g=QLinearGradient(0,0,40,40)
        g.setColorAt(0,QColor('#8676f5'))
        g.setColorAt(1,QColor('#4037a5'))
        p.setBrush(g)
        p.drawRoundedRect(1,1,40,40,13,13)
        p.translate(21,21)
        p.rotate(-32)
        p.setPen(QPen(QColor('#d6cdff'),1.4))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QRectF(-17,-6,34,12))
        p.rotate(32)
        star(p,-1,0,15,'#fffaff')
        star(p,10,-10,4,'#ffdc96')
        p.end()


PALETTES = [
    ('#292969','#7157b7','#fa9caa','#ffe7ae','#7769b7','#3e3c85','#202155'),
    ('#0c4067','#397ab2','#87ced3','#ffedc3','#5487b0','#2e527f','#142e54'),
    ('#563566','#bc638b','#ffa174','#ffe9ae','#ba6584','#693e6c','#302149'),
    ('#25356b','#5267bd','#a8abfe','#ffdae4','#666cc1','#434e9e','#222957'),
    ('#21395b','#477f91','#95ccc0','#fff1bd','#62979f','#376578','#153853'),
]


def scene(p, k, wide):
    rng=random.Random(871+k)
    rand=rng.uniform
    sky, mid, peach, glow, hills, town, dark = PALETTES[k%len(PALETTES)]
    def box(x,y,w,h,c):
        p.fillRect(QRectF(x,y,w,h),QColor(c))
    def poly(points,c):
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(c))
        p.drawPolygon(QPolygonF([QPointF(x,y) for x,y in points]))
    def line(x,y,a,b,c,w=1):
        p.setPen(QPen(QColor(c),w))
        p.drawLine(QPointF(x,y), QPointF(a,b))
    def dot(x,y,r,c):
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(c))
        p.drawEllipse(QPointF(x,y),r,r)
    g=QLinearGradient(0,0,0,280)
    for y,c in [(0,sky),(.29,mid),(.54,peach),(.68,glow),(.69,hills),(.99,dark)]:
        g.setColorAt(y,QColor(c))
    p.fillRect(QRectF(-1200,0,2410,280),g)
    x=840 if wide else 829+(k%3)*40
    halo=QRadialGradient(x,115,132)
    halo.setColorAt(0,QColor('#9bfff2da'))
    halo.setColorAt(1,QColor('#00ffeaab'))
    p.fillRect(QRectF(x-150,0,300,270),halo)
    for _ in range(146):
        dot(rand(90,1210),rand(0,108),rand(.24,1.05),'#cdfff7f2')
    for sx,sy,sz in [(470,58,5),(725,39,6),(813,75,3),(953,22,4),(1054,68,5),(1136,31,3),(622,99,4)]:
        star(p,sx,sy,sz,'#fff7de')
    for ox,oy in [(631,41),(992,62),(780,15)]:
        line(ox,oy,ox+64,oy-22,'#6bfff7ee',.8)
        line(ox,oy,ox+19,oy-6.5,'#e0fff7ee',1.3)
        dot(ox,oy,1.5,'#fff8e3')
    p.save()
    p.translate(x,115)
    p.scale(1,p.transform().m11()/p.transform().m22())
    dot(0,0,33,'#fff5d6')
    p.restore()
    for _ in range(38):
        a,y=rand(350,1220),rand(75,160)
        b=rand(35,150)
        poly([(a-b,y),(a-14,y-1.4),(a,y-rand(1,7)),(a+22,y-2),(a+b*.6,y+.6)],
             rng.choice(['#60ffdfce','#55ffc5c3','#40fff8ea']))
    for layer,c in enumerate((hills,town)):
        y=163+layer*12
        pts=[(-100,200)]
        for a in range(-100,1230,12):
            pts.append((a,y+math.sin(a*.022+layer)*6+math.sin(a*.043)*3+rand(-3,3)
                        -max(0,a-1090)*.19-max(0,660-a)*.07))
        poly(pts+[(1230,192),(-100,192)],c)
    for _ in range(170):
        a=rand(350,1200)
        if abs(a-x)<70:
            continue
        y=rand(153,188)-max(0,a-1070)*.19
        w=rand(4,23)
        box(a,y,w,193-y,town)
        for yy in range(int(y+3),191,5):
            if rand(0,1)>.42:
                box(a+2,yy,rand(1,4),1.3,'#c8ffcf91')
    # Lattice radio mast and beacon
    tx=1015 if wide else 1002
    for side in (-1,1):
        line(tx,69,tx+side*5,129,town,2.4)
        line(tx+side*5,129,tx+side*19,179,town,3)
        line(tx+side*5,129,tx-side*12,155,town,1.7)
        line(tx+side*12,155,tx-side*18,178,town,2)
    for a,y in [(6,103),(10,126),(13,151)]:
        box(tx-a,y,a*2,4,town)
        box(tx-a+1,y+1,a*2-2,1,'#ffd99f')
    dot(tx,68,2,'#ff9589')
    for _ in range(420):
        a,y=rand(280,1210),rand(192,277)
        box(a,y,rand(1,27),rand(.3,1.4),'#81ffca9f' if abs(a-x)<rand(5,65) else '#314695dc')
    # Bridge, windows and catenary wires
    p.save()
    p.translate(0,11)
    p.rotate(-1.5)
    for a in range(405,1240,102):
        box(a,226,13,85,dark)
        poly([(a-15,223),(a+27,223),(a+12,246),(a,246)],dark)
    box(200,220,1060,10,dark)
    for i in range(4):
        a=639+i*109+(k%3)*16
        box(a,192,107,28,dark)
        box(a+4,190,99,2,town)
        box(a,212,107,2,peach)
        for j in range(9):
            box(a+4+j*11.3,196,8,10,rng.choice([glow,'#ffbf93','#fff2bf']))
        for j in (12,82):
            box(a+j,187,16,4,dark)
            box(a+j,218,12,5,dark)
    for a in range(398,1300,166):
        box(a,154,3,70,dark)
        box(a-5,158,23,2,dark)
        for s in (157,167):
            path=QPainterPath(QPointF(a,s))
            path.quadTo(a+83,s+14,a+166,s)
            p.setPen(QPen(QColor(dark),1))
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)
    p.restore()
    for a in range(338,1220,2):
        b=39*math.sin(a*.007+.3)+rand(0,13)
        if b>0:
            box(a,280-b,3,b,dark)
    if wide:
        shade=QLinearGradient(165,0,789,0)
        for at,c in [(0,'#222051'),(.44,'#de2b265f'),(1,'#00252360')]:
            shade.setColorAt(at,QColor(c))
        p.fillRect(QRectF(-1200,0,2410,280),shade)


@lru_cache(maxsize=1)
def feather_background():
    root = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parents[1]))
    return QImage(str(root / 'assets' / 'rainbow-feather.png'))


def draw_background(p, image, w, h):
    # Keep the stage near the right edge. Extend the night sky on panoramic banners.
    height = max(h, min(w * image.height() / image.width(), h * 1.12))
    width = height * image.width() / image.height()
    x = w-width if w>=width else max((w-width)*.83, w*.5-width*.59)
    bounds = QRectF(0,0,w,h)
    if x>0:
        p.fillRect(bounds,QColor('#141341'))
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    p.drawImage(QRectF(x,(h-height)*.65,width,height),image)
    if x>0:
        blend = QLinearGradient(x-1,0,x+width*.24,0)
        blend.setColorAt(0,QColor('#141341'))
        blend.setColorAt(1,QColor('#00141341'))
        p.fillRect(bounds,blend)
        # Continue the star field across the title area on wide displays.
        sky = QLinearGradient(0,0,x,0)
        sky.setColorAt(0,QColor('#1d1a50'))
        sky.setColorAt(.65,QColor('#27215f'))
        sky.setColorAt(1,QColor('#141341'))
        p.fillRect(QRectF(0,0,x,h),sky)
        rng = random.Random(35)
        for _ in range(int(x*h/4100)):
            sx,sy = rng.uniform(.08*x,x),rng.uniform(0,h)
            star(p,sx,sy,rng.uniform(.6,2.7),QColor('#65d8dbff'))
    shade = QLinearGradient(0,h,0,0)
    shade.setColorAt(0,QColor('#77100e32'))
    shade.setColorAt(.5,QColor('#00100e32'))
    p.fillRect(bounds,shade)


def _title_shade(w, left, right):
    shade = QLinearGradient(w * .65, 0, w, 0)
    shade.setColorAt(0, left)
    shade.setColorAt(1, right)
    return shade


class Landscape(QLabel):
    def __init__(self, palette=0, wide=False):
        super().__init__()
        self.palette=palette
        self.wide=wide
        self.background=None
        self.effects=(0, 0, 0)
        self.theme = 'rainbow'
        self.pix=None
        self.setMinimumWidth(0)

    def set_background(self, image, settings=None):
        if self.wide:
            self.background = image
            self.theme = settings.theme if settings is not None else 'rainbow'
            self.effects = ((settings.brightness, settings.mask, settings.blur)
                            if settings is not None else (0, 0, 0))
            self.pix = None
            self.update()

    def _art(self, p, w, h):
        image = self.background
        if image is not None:
            # Crop at the source to keep even a one-pixel panorama within the banner.
            scale = min(image.width() / w, image.height() / h)
            a, b = max(1, w * scale), max(1, h * scale)
            source = QRectF((image.width() - a) / 2, (image.height() - b) / 2, a, b)
            bounds = QRectF(0, 0, w, h)
            p.fillRect(bounds, QColor('#191938'))
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.drawImage(bounds, image, source)
        elif not feather_background().isNull():
            draw_background(p, feather_background(), w, h)
        else:
            p.save()
            p.scale(w / 1200, h / 280)
            scene(p, self.palette, True)
            p.restore()

    def _banner(self, p, w, h):
        brightness, mask, blur = self.effects
        bounds = QRectF(0, 0, w, h)
        if blur:
            # Soften only the visible artwork, at most 16 MiB before downsampling.
            layer = QImage(min(w, 2048), min(h, 2048), QImage.Format_RGB32)
            layer.fill(QColor('#191938'))
            with QPainter(layer) as painter:
                painter.setRenderHint(QPainter.Antialiasing)
                painter.scale(layer.width() / w, layer.height() / h)
                self._art(painter, w, h)
            small = layer.scaled(max(1, layer.width() // (blur + 1)),
                                 max(1, layer.height() // (blur + 1)),
                                 Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.drawImage(bounds, small)
        else:
            self._art(p, w, h)
        if self.background is None and self.theme != 'rainbow':
            # Keep the original feather asset and any personal photo untouched.
            from themes454 import THEMES
            tint = QColor(THEMES[self.theme].accent)
            tint.setAlpha(52)
            p.fillRect(bounds, _title_shade(w, QColor(15, 16, 43, 48), tint))
        if brightness:
            alpha = round(abs(brightness) * 255 / 100)
            tone = 255 if brightness > 0 else 0
            color = QColor(tone, tone, tone, alpha)
            if brightness > 0 and self.background is None:
                p.fillRect(bounds, _title_shade(w, QColor(255, 255, 255, alpha // 4), color))
            else:
                p.fillRect(bounds, color)
        if self.background is not None:
            p.fillRect(bounds, _title_shade(w, QColor(12, 14, 42, 186), QColor(12, 14, 42, 144)))
        if mask:
            p.fillRect(bounds, QColor(0, 0, 0, round(mask * 255 / 100)))

    def paintEvent(self, event):
        ratio=self.devicePixelRatioF()
        size=self.size()*ratio
        if not self.pix or self.pix.size()!=size:
            self.pix=QPixmap(size)
            self.pix.setDevicePixelRatio(ratio)
            self.pix.fill(Qt.transparent)
            p=QPainter(self.pix)
            p.setRenderHint(QPainter.Antialiasing)
            w,h=self.width(),self.height()
            clip=QPainterPath()
            clip.addRoundedRect(QRectF(0,0,w,h),18 if self.wide else 11,18 if self.wide else 11)
            p.setClipPath(clip)
            photo=getattr(self,'photo',None)
            if photo is not None:
                p.setRenderHint(QPainter.SmoothPixmapTransform)
                factor=max(w/photo.width(),h/photo.height())
                a,b=photo.width()*factor,photo.height()*factor
                p.drawImage(QRectF((w-a)/2,(h-b)/2,a,b),photo)
            elif self.wide:
                self._banner(p, w, h)
            else:
                scale=h/280
                p.translate(w/2-280*scale,0)
                p.scale(scale,scale)
                album(p,self.palette)
            p.end()
        q=QPainter(self)
        q.drawPixmap(0,0,self.pix)
        q.end()
        super().paintEvent(event)


def album(p,k):
    """Silkscreen-inspired audio sleeves, drawn in a 560 x 280 frame."""
    sky,mid,peach,glow,hills,town,dark=PALETTES[k%len(PALETTES)]
    g=QLinearGradient(10,0,480,300)
    g.setColorAt(0,QColor(mid))
    g.setColorAt(1,QColor(dark))
    p.fillRect(QRectF(-500,0,1650,280),g)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor('#22ffffff'))
    for i in range(5):
        path=QPainterPath(QPointF(-150,240+i*24))
        path.cubicTo(130,-80+i*33,210,370+i*12,700,10+i*26)
        p.setPen(QPen(QColor('#33ffffff'),1.5))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
    for x,y,s in [(119,176,15),(395,70,13),(439,131,7),(164,84,7),(347,233,6)]:
        star(p,x,y,s,glow)
    p.save()
    p.translate(280,140)
    p.rotate(-11)
    def rect(x,y,w,h,r,c):
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(c))
        p.drawRoundedRect(QRectF(x,y,w,h),r,r)
    def circle(x,y,r,c):
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(c))
        p.drawEllipse(QPointF(x,y),r,r)
    if k%3==0:
        rect(-100,-61,214,142,15,'#55151b38')
        rect(-107,-69,214,138,15,glow)
        rect(-99,-61,198,97,9,peach)
        rect(-99,-16,198,52,5,mid)
        rect(-77,-47,108,4,2,dark)
        rect(-77,-37,145,2,1,dark)
        rect(-70,-18,140,44,21,dark)
        for a in (-47,47):
            circle(a,4,17,glow)
            circle(a,4,10,town)
        rect(-26,-5,52,17,5,peach)
        rect(-61,44,122,24,6,peach)
        for a in (-43,43):
            circle(a,56,5,dark)
    elif k%3==1:
        circle(6,8,104,'#55151b38')
        circle(0,0,104,'#191833')
        for n in range(53,101,6):
            p.setPen(QPen(QColor('#669295c9'),1))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QPointF(),n,n)
        for a in (24,204):
            p.setPen(QPen(QColor('#33edefff'),50))
            p.drawArc(QRectF(-76,-76,152,152),a*16,23*16)
        circle(0,0,49,peach)
        circle(0,0,29,glow)
        circle(0,0,8,dark)
        star(p,85,-61,17,glow)
    else:
        rect(-104,-44,216,128,18,'#55151b38')
        p.setPen(QPen(QColor(glow),5))
        p.drawLine(-65,-44,66,-101)
        circle(66,-101,6,peach)
        rect(-110,-60,220,132,18,glow)
        rect(-100,-49,200,110,11,peach)
        circle(-46,6,46,mid)
        circle(-46,6,35,dark)
        for n in range(-4,5):
            for j in range(-4,5):
                if j*j+n*n<20:
                    circle(-46+n*7,6+j*7,2,hills)
        rect(10,-30,78,23,5,dark)
        for x in range(18,86,9):
            rect(x,-27,2,12,0,glow)
        for x in (28,70):
            circle(x,22,17,town)
            circle(x-2,20,14,glow)
    p.restore()
