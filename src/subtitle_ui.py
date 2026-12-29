"""Subtitle import, editing and local video crop tools for the listening room."""
from html import escape
from pathlib import Path
import re
import threading

from PySide6.QtCore import Qt, QRect
from PySide6.QtGui import QCursor, QImage, QPixmap
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QMenu, QMessageBox, QFileDialog, QLineEdit,
                               QDoubleSpinBox, QLabel, QRubberBand, QPlainTextEdit, QInputDialog)

from examples352 import STATES, highlights
from themes454 import is_dark
from captions351 import FORMATS, parse, attach, edit_rows, revision
from courses import timeline, write, update_info
from design import Choice, label, row, button, Check
from import_video import AUDIO, VIDEO


def dialog(parent, title, hint):
    d = QDialog(parent)
    d.setWindowTitle(title)
    d.setMinimumWidth(490)
    layout = QVBoxLayout(d)
    layout.setContentsMargins(24, 21, 24, 21)
    layout.setSpacing(14)
    layout.addWidget(label(title, 'title'))
    layout.addWidget(label(hint, 'muted'))
    return d, layout


def finish(d, layout, text):
    ok = button(text, d.accept, 'go')
    row(layout, None, button('取消', d.reject), ok)
    ok.setDefault(True)
    return ok


def choose_subtitles(parent, path):
    d, layout = dialog(parent, '导入外挂字幕', '核对前几句的语言和顺序。手动校正的中文会优先保留。')
    d.resize(610, 420)
    order, codec = Choice(), Choice()
    order.addItems(['自动判断双语', '仅日语', '仅中文 · 对齐日语', '上日文 · 下中文', '上中文 · 下日文'])
    codec.addItems(['UTF-8 / UTF-16 BOM', '简体中文 GB18030', '日文 Shift-JIS', '繁体中文 Big5'])
    row(layout, label('排列'), order, None, label('编码'), codec)
    preview = QPlainTextEdit()
    preview.setReadOnly(True)
    layout.addWidget(preview)
    status = label('', 'muted')
    layout.addWidget(status)
    ok = finish(d, layout, '应用字幕')
    result = []

    def refresh():
        result.clear()
        try:
            data = parse(path, ['auto', 'ja', 'zh', 'ja-zh', 'zh-ja'][order.currentIndex()],
                         ['utf-8-sig', 'gb18030', 'cp932', 'big5'][codec.currentIndex()])
            result.extend(data)
            preview.setPlainText('\n\n'.join(f'{a:.2f} – {b:.2f} s    {jp}\n{zh}'.rstrip()
                                              for a, b, jp, _, zh in data[:8]))
            status.setText(f'共 {len(data)} 句  ·  ' + ('按时间匹配已有台词或语音识别稿' if not data[0][2]
                                                      else '使用文件中的日语时间轴，可撤销替换'))
        except (OSError, ValueError) as exc:
            preview.clear()
            status.setText(str(exc)[:100])
        ok.setEnabled(bool(result))

    order.currentIndexChanged.connect(refresh)
    codec.currentIndexChanged.connect(refresh)
    refresh()
    return result if d.exec() else None


def spin(value):
    field = QDoubleSpinBox()
    field.setDecimals(3)
    field.setRange(0, 99999999)
    field.setSingleStep(.05)
    field.setSuffix(' 秒')
    field.setValue(value)
    return field


def split_text(field):
    # QLineEdit cursor positions count UTF-16 code units.
    value = field.text().encode('utf-16-le')
    cut = field.cursorPosition()*2
    return value[:cut].decode('utf-16-le'), value[cut:].decode('utf-16-le')


class Crop(QLabel):
    def __init__(self, image, region):
        super().__init__()
        self.setPixmap(QPixmap.fromImage(image))
        self.setFixedSize(image.size())
        self.setCursor(Qt.CrossCursor)
        self.band = QRubberBand(QRubberBand.Rectangle, self)
        x, y, end, bottom = region
        self.band.setGeometry(round(x*self.width()), round(y*self.height()),
                              round((end-x)*self.width()), round((bottom-y)*self.height()))
        self.band.show()
        self.anchor = None

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.anchor = event.position().toPoint()

    def mouseMoveEvent(self, event):
        if self.anchor is not None:
            rect = QRect(self.anchor, event.position().toPoint()).normalized()
            self.band.setGeometry(rect.intersected(self.rect()))

    def mouseReleaseEvent(self, event):
        self.mouseMoveEvent(event)
        self.anchor = None

    def region(self):
        rect = self.band.geometry()
        if rect.width() < 24 or rect.height() < 8:
            raise ValueError('框选范围太小，请重新拖动')
        return (rect.x()/self.width(), rect.y()/self.height(),
                (rect.right()+1)/self.width(), (rect.bottom()+1)/self.height())


class SubtitleTools:
    def render_japanese(self, text, kana, *, stage=None):
        interactive = stage is None or stage == 3 and not self.peeking
        self.caption_source = text if interactive else ''
        if not text or stage == 1 or text != self.edit.text():
            self.jp_caption.setText(escape(text))
            return
        states = self.words.states
        if stage is not None and self.words.data and not self.colors.isChecked():
            states = highlights(self.words.data, self.normalized, self.saved_words)
        spans = []
        pos = 0
        dark = is_dark(self.jp_caption)
        for index, (word, reading, *_) in enumerate(self.words.data):
            start = text.find(word, pos)
            if start < 0:
                break
            spans.append(escape(text[pos:start]))
            body = escape(word)
            color = STATES.get(states.get(index))
            ink = '#eef0fc' if dark and not color else '#272845'
            if kana and reading and re.search('[一-龥々]', word):
                size = 13 + self.words.reading_size
                ruby = '#c2bcff' if dark and not color else '#6758a5'
                body += f'<span style="color:{ruby};font-size:{size}px">〔{escape(reading)}〕</span>'
            bg = f';background-color:{color}' if color else ''
            mark = 'underline' if stage is not None and index in self.words.marked else 'none'
            style = f'text-decoration:{mark};color:{ink}{bg}'
            if interactive:
                spans.append(f'<a style="{style}" href="{index}">{body}</a>')
            else:
                spans.append(f'<span style="{style}">{body}</span>')
            pos = start+len(word)
        self.jp_caption.setText(''.join(spans)+escape(text[pos:]))

    def caption_lookup(self, link):
        if (not self.hidden_answers and self.caption_source and self.caption_source == self.edit.text()
                and link.isdecimal() and int(link) < len(self.words.data)):
            self.lookup(int(link))

    def subtitle_menu(self):
        self.silence()
        menu = QMenu(self)
        i = self.lines.currentRow()
        ready = bool(self.lesson_dir and i in self.cues)
        actions = {}

        def item(title, action, enabled=True):
            key = menu.addAction(title)
            key.setEnabled(enabled)
            actions[key] = action

        item('选择媒体和外挂字幕…', 'pair')
        item('为本期导入字幕…', 'import', bool(self.lesson_dir))
        menu.addSeparator()
        item('调整本句起止时间…', 'time', ready)
        item('在光标处拆分…', 'split', ready)
        item('与下一句合并', 'merge', ready and i+1 in self.cues)
        item('删除本句…', 'delete', ready and len(self.cues) > 1)
        menu.addSeparator()
        item('框选中文 · 重新识别本句…', 'ocr', ready and bool(self.active))
        item('撤销上次时间轴操作', 'undo', bool(self.lesson_dir))
        item('恢复初始时间轴…', 'reset', bool(self.lesson_dir))
        chosen = menu.exec(QCursor.pos())
        if chosen:
            self.subtitle_action(actions[chosen])

    def drop_captions(self, paths):
        captions = [p for p in paths if Path(p).suffix.lower() in FORMATS]
        if not captions:
            return False
        media = [p for p in paths if p not in captions]
        if len(captions) != 1 or len(media) > 1:
            self.status.setText('每次请拖入一个字幕文件，可同时拖入一个媒体文件')
        else:
            self.subtitle_action('pair' if media or not self.lesson_dir else 'import',
                                 captions[0], media[0] if media else '')
        return True

    def subtitle_action(self, action, path='', media=''):
        if action!='pair' and not media and self.lesson_dir and not (self.lesson_dir/'turbo10.json').exists():
            self.status.setText('请先重新导入原文件完成转写，再编辑字幕时间轴')
            return
        if not self.available():
            return
        self.silence()
        if not self.allow_switch():
            return
        try:
            if action in ('pair', 'import'):
                if action == 'pair' and not media:
                    media = QFileDialog.getOpenFileName(self, '选择视频或音频')[0]
                    if not media:
                        return
                if not path:
                    path = QFileDialog.getOpenFileName(self, '选择外挂字幕', '', '字幕 (*.srt *.ass *.vtt)')[0]
                subs = choose_subtitles(self, path) if path else None
                if not subs:
                    return
                if media:
                    self.source.setText(media)
                    audio = self.audio_only.isChecked() or Path(media).suffix.lower() in (
                        '.wav', '.mp3', '.aac', '.m4a', '.ogg', '.flac')
                    self.launch_analysis(media, AUDIO if audio else VIDEO, self.analysis_options(), subs)
                    return
                self.apply_timeline(action, attach(self.timeline, subs))
            elif action in ('undo', 'reset', 'delete'):
                if action != 'undo':
                    prompt = '恢复到首次编辑前的字幕？' if action == 'reset' else '从本期时间轴删除这句？'
                    if QMessageBox.question(self, '字幕工具', prompt+'原有学习记录会保留。',
                                            QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                        return
                if action == 'delete':
                    self.edit_timeline(action)
                else:
                    self.apply_timeline(action)
            elif action == 'ocr':
                self.crop_ocr()
            else:
                self.edit_timeline(action)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, '字幕工具', str(exc)[:200])

    def edit_timeline(self, action):
        i = self.lines.currentRow()
        a, b = self.cues[i][:2]
        args = {}
        if action == 'time':
            d, v = dialog(self, '调整本句时间', '按原片秒数设置，播放时另加全局字幕偏移。')
            start, end = spin(a), spin(b)
            row(v, label('开始'), start, None, label('结束'), end)
            finish(d, v, '保存时间')
            if not d.exec():
                return
            if self.player.duration() and end.value()*1000 > self.player.duration()+50:
                raise ValueError('结束时间超过媒体时长')
            args['times'] = [start.value(), end.value()]
        elif action == 'split':
            d, v = dialog(self, '拆分本句', '在文字中点击分界位置。原中文保留在前半句，可分别修订。')
            field = QLineEdit(self.rows[i][1])
            field.setReadOnly(True)
            v.addWidget(field)
            point = self.player.position()/1000-self.offset.value()
            mid = spin(point if a < point < b else (a+b)/2)
            row(v, label(f'分界时间   {a:.3f} – {b:.3f}'), None, mid)
            preview = label('', 'muted')
            preview.setTextFormat(Qt.PlainText)
            preview.setWordWrap(True)
            v.addWidget(preview)
            ok = finish(d, v, '拆成两句')

            def update():
                left, right = split_text(field)
                preview.setText(left+'   │   '+right)
                ok.setEnabled(bool(left.strip() and right.strip()))

            field.cursorPositionChanged.connect(update)
            cursor = self.edit.cursorPosition()
            text = field.text()
            if cursor == 0 or cursor >= len(text.encode('utf-16-le'))//2:
                cursor = len(text[:len(text)//2].encode('utf-16-le'))//2
            field.setCursorPosition(cursor)
            update()
            if not d.exec():
                return
            args['split'] = (*split_text(field), mid.value())
        rows = edit_rows(self.timeline, i, action, [r[1] for r in self.rows], self.zh, **args)
        self.apply_timeline(action, rows)

    def apply_timeline(self, action, rows=None):
        folder = self.lesson_dir
        before = timeline(folder)
        data = revision(before, self.timeline, action, rows)
        if data == before:
            self.status.setText('时间轴没有变化')
            return
        self.checkpoint()
        if self.book_dirty:
            raise ValueError('当前笔记未保存，请检查写入权限')
        write(folder/'timeline351.json', data)
        self.load(self.wav, [r[:4] for r in data['rows']], '已更新字幕', self.active,
                  [r[4] for r in data['rows']], self.clean, self.card_source, opening=dict(self.info))
        self.shelf.refresh()

    def crop_ocr(self):
        import av
        from study import frames, subtitles
        i = self.lines.currentRow()
        key = self.key_at(i)
        source = self.active
        a, b = self.bounds(i)
        point = self.player.position()/1000
        if not a <= point < b:
            point = (a+b)/2
        with av.open(source) as container:
            if not container.streams.video:
                raise ValueError('此文件没有视频画面')
            frame = next((f for t, f in frames(container, point, threading.Event()) if t >= point), None)
            if frame is None:
                raise ValueError('无法读取本句画面，请检查字幕时间')
            rgb = frame.to_ndarray(format='rgb24')
            pixels = rgb.tobytes()
            image = QImage(pixels, frame.width, frame.height, frame.width*3, QImage.Format_RGB888)
            image = image.scaled(780, 390, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        d, layout = dialog(self, '框选中文字幕', '拖动鼠标框住中文行。区域会保存在本期，结果确认后才写入。')
        area = Crop(image, self.info.get('crop351', [0, .7, 1, 1]))
        layout.addWidget(area, 0, Qt.AlignCenter)
        precise = Check('三帧识别 · 优先采用重复出现的中文')
        precise.setChecked(True)
        layout.addWidget(precise)
        finish(d, layout, '重新识别本句')
        if not d.exec():
            return
        region = area.region()
        self.info = update_info(self.lesson_dir, {'crop351': list(region)})
        multi = precise.isChecked()
        self.busy(True)
        stop, course = self.stop, self.course

        def worker():
            try:
                result = subtitles(source, [(a, b)], stop, self.emit, 0, multi, region)
                self.emit('crop_done', (course, i, key, result[0]))
            except InterruptedError:
                self.emit('status', '已停止识别')
            except Exception as exc:
                self.emit('status', '本句识别失败  '+str(exc)[:100])
            finally:
                self.emit('done', None)

        threading.Thread(target=worker, daemon=True).start()

    def crop_done(self, course, i, key, result):
        if (self.stop.is_set() or course != self.course or self.lines.currentRow() != i
                or i not in self.cues or self.key_at(i) != key):
            self.status.setText('已取消或切换台词，未写入结果')
        elif not result:
            self.status.setText('未识别到中文，原字幕已保留')
        else:
            value, ok = QInputDialog.getText(self, '核对本句中文', '确认后替换本句中文', text=result)
            if ok and value.strip() and course == self.course and self.lines.currentRow() == i:
                self.ocrline.setText(value.strip())
                self.save_zh(value.strip())
                if not self.book_dirty:
                    self.status.setText('已保存本句中文')
            else:
                self.status.setText('已保留原字幕')
