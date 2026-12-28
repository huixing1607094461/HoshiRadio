"""Local concordance and an independent player for short listening comparisons."""
from html import escape
import sqlite3
import threading
import wave

from PySide6.QtCore import Qt, QBuffer, QIODevice, QSize, QUrl
from PySide6.QtGui import QColor, QFont
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLineEdit, QListWidget,
                               QListWidgetItem, QStyledItemDelegate, QStyle, QTextBrowser,
                               QComboBox, QSizePolicy)

from courses import scan, programs
from design import button, label, panel, row, Choice, Check
from examples352 import SCOPES, search, clip, lines, norm
from twilight import icon, IRIS


def stamp(seconds):
    t = int(seconds)
    return (f'{t//3600}:' if t >= 3600 else '')+f'{t//60%60:02d}:{t%60:02d}'


def marked(text, term):
    key = norm(term)
    start = norm(text).find(key)
    if not key or start < 0:
        return escape(text)
    stop = start+len(key)
    return (escape(text[:start])+'<span style="background:#ffedaf;color:#503314">'
            +escape(text[start:stop])+'</span>'+escape(text[stop:]))


class ExampleDelegate(QStyledItemDelegate):
    def sizeHint(self, option, index):
        return QSize(180, 94)

    def paint(self, painter, option, index):
        hit = index.data(Qt.UserRole)
        if not hit:
            return
        painter.save()
        rect = option.rect.adjusted(1, 2, -4, -2)
        painter.setClipRect(rect)
        selected = option.state & QStyle.State_Selected
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor('#eeedff' if selected else '#f6f6fd' if option.state & QStyle.State_MouseOver else '#ffffff'))
        painter.drawRoundedRect(rect, 11, 11)
        if selected:
            painter.fillRect(rect.left()+2, rect.top()+18, 3, rect.height()-36, QColor(IRIS))

        def line(text, y, size, color, bold=False):
            font = QFont('Microsoft YaHei UI')
            font.setPixelSize(size)
            font.setBold(bold)
            painter.setFont(font)
            painter.setPen(QColor(color))
            value = painter.fontMetrics().elidedText(text, Qt.ElideRight, max(10, rect.width()-34))
            painter.drawText(rect.left()+16, rect.top()+y, value)

        line(f"{stamp(hit.start)}   ·   {hit.kind}    {hit.entry['display_title']}", 21, 12, '#635bb1', True)
        line(hit.text, 49, 16, '#252945', True)
        line(hit.zh or hit.extra or '暂无中文', 73, 13, '#747994')
        painter.restore()


class ExampleRoom:
    def build_search(self):
        self.search_page = QWidget()
        page = QVBoxLayout(self.search_page)
        page.setContentsMargins(12, 8, 12, 4)
        page.setSpacing(13)
        header, box = panel(18, 12)
        page.addWidget(header)
        self.message = label('输入关键词，或切到「我的收藏」浏览全部收藏。', 'muted')
        self.message.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.stop_btn = button('停止搜索', self.stopped_search, 'ghost')
        self.stop_btn.hide()
        row(box, label('真实例句库', 'title'), label('本地搜索', 'tag'),
            self.message, self.stop_btn).setStretch(2, 1)
        self.text = QLineEdit()
        self.text.setClearButtonEnabled(True)
        self.text.addAction(icon('search', IRIS), QLineEdit.LeadingPosition)
        self.text.setPlaceholderText('搜索日语、中文、语法或人名')
        self.text.returnPressed.connect(self.search)
        self.scope, self.program = Choice(), Choice()
        self.scope.addItems(SCOPES)
        self.program.addItem('全部节目', '')
        self.program.setMinimumContentsLength(8)
        self.program.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.program.setMaximumWidth(195)
        self.forms = Check('含变形')
        self.forms.setChecked(True)
        self.forms.setToolTip('例如搜索「食べた」，也能找到「食べる」「食べない」。')
        row(box, self.text, self.scope, self.program, self.forms,
            button('搜索例句', self.search, 'go')).setStretch(0, 1)
        self.scope.currentIndexChanged.connect(self.scope_changed)
        body = QHBoxLayout()
        body.setSpacing(14)
        page.addLayout(body, 1)
        left, column = panel(14, 8)
        body.addWidget(left, 11)
        self.count_hits = label('0', 'tag')
        row(column, label('匹配台词', 'head'), self.count_hits, None, label('双击进入精听室', 'hint'))
        self.hits = QListWidget()
        self.hits.setItemDelegate(ExampleDelegate(self.hits))
        self.hits.setUniformItemSizes(True)
        self.hits.setMouseTracking(True)
        self.hits.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.hits.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.hits.itemDoubleClicked.connect(lambda _: self.play_match())
        self.hits.currentRowChanged.connect(self.detail)
        column.addWidget(self.hits, 1)
        self.empty_hits = label('还没有搜索结果', 'muted')
        self.empty_hits.setAlignment(Qt.AlignCenter)
        column.addWidget(self.empty_hits, 1)
        right, detail = panel(18, 10)
        body.addWidget(right, 10)
        self.kind = label('试听', 'tag')
        self.location = label('', 'muted')
        self.save_example = button('收藏本句', self.collect_example, 'ghost', 'save')
        row(detail, label('原声对照', 'head'), self.kind, None, self.location, self.save_example)
        self.context_view = QTextBrowser()
        self.context_view.setOpenLinks(False)
        self.context_view.setStyleSheet('QTextBrowser{background:#f8f8fd;border:0;border-radius:12px;padding:9px}')
        detail.addWidget(self.context_view, 1)
        self.preview_status = label('', 'muted')
        self.preview_status.setWordWrap(True)
        self.preview_status.setTextFormat(Qt.PlainText)
        detail.addWidget(self.preview_status)
        self.previous_hit = button('上一条', lambda: self.move_hit(-1))
        self.next_hit = button('下一条', lambda: self.move_hit(1))
        self.listen = button('听原声', self.preview, 'go', 'play')
        self.enter = button('进入精听室', self.play_match, 'ghost')
        row(detail, self.previous_hit, self.listen, self.next_hit, None, self.enter)
        self.sample = QMediaPlayer(self)
        self.speaker = QAudioOutput(self)
        self.sample.setAudioOutput(self.speaker)
        self.buffer = QBuffer(self)
        self.sample.playbackStateChanged.connect(self.sample_state)
        self.sample.errorOccurred.connect(lambda *_: self.preview_status.setText('试听失败，请检查本地音频'))
        self.detail(-1)

    def sample_state(self, *_):
        self.listen.setText('停止' if self.sample.isPlaying() else '听原声')

    def scope_changed(self, scope):
        self.forms.setEnabled(scope in (0, 1, 5))
        self.text.setPlaceholderText(('搜索日语、中文、语法或人名', '例如 食べた、楽しい',
                                      '输入中文字幕中的词语', '例如 ～てみる、～てしまう',
                                      '输入姓名、译名或昵称', '可留空，浏览已收藏的词与句')[scope])

    def search_choices(self):
        previous = self.program.currentData()
        self.program.clear()
        self.program.addItem('全部节目', '')
        for entry in programs(scan(self.home)[0]):
            self.program.addItem(entry['title'], entry['folder'].name)
        self.program.setCurrentIndex(max(0, self.program.findData(previous)))

    def find_examples(self, phrase):
        self.host.switch('search')
        self.scope.setCurrentIndex(0)
        self.program.setCurrentIndex(0)
        self.forms.setChecked(True)
        self.text.setText(phrase)
        self.search()

    def stop_preview(self):
        self.sample.stop()
        self.sample.setSource(QUrl())
        self.buffer.close()
        self.buffer.setData(b'')

    def stopped_search(self):
        self.stopped.set()
        self.stop_preview()

    def search(self):
        phrase = self.text.text().strip()
        scope = self.scope.currentIndex()
        self.stopped_search()
        self.run_id += 1
        self.result_set = []
        self.hits.clear()
        self.count_hits.setText('0')
        self.detail(-1)
        if not phrase and scope != 5:
            self.stop_btn.hide()
            self.message.setText('输入关键词，或切到「我的收藏」浏览全部收藏。')
            self.text.setFocus()
            return
        self.stopped = threading.Event()
        self.message.setText('正在搜索本机节目…')
        self.empty_hits.setText('搜索中…')
        self.stop_btn.show()
        args = (self.run_id, phrase, self.forms.isChecked(), scope, self.program.currentData(),
                self.host.terms.rows, self.host.db_path, self.stopped)
        threading.Thread(target=self.lookup, args=args, daemon=True).start()

    def lookup(self, seq, phrase, forms, scope, program, terms, db, stop):
        chunk = []
        total = 0
        try:
            entries, skipped = scan(self.home)
            groups = programs(entries)
            if program:
                groups = [e for e in groups if any(v['folder'].name == program for v in e.get('variants', [e]))]
            for match in search(groups, phrase, forms, stop, scope, terms, db, restricted=bool(program)):
                chunk.append(match)
                total += 1
                if total == 1 or len(chunk) == 16:
                    self.results.emit(seq, chunk, '')
                    chunk = []
            msg = '已停止' if stop.is_set() else '显示前 300 条，请缩小范围' if total == 300 else '搜索完成'
            if skipped:
                msg += f'  ·  跳过 {skipped} 份异常缓存'
        except Exception:
            msg = '部分内容未能搜索，请检查学习缓存或关闭变形匹配'
        try:
            self.results.emit(seq, chunk, msg)
        except RuntimeError:
            if not stop.is_set():
                raise

    def show_results(self, seq, chunk, msg):
        if seq != self.run_id:
            return
        self.result_set.extend(chunk)
        for hit in chunk:
            item = QListWidgetItem(hit.text)
            item.setData(Qt.UserRole, hit)
            self.hits.addItem(item)
        if self.hits.currentRow() < 0 and self.result_set:
            self.hits.setCurrentRow(0)
        self.next_hit.setEnabled(0 <= self.hits.currentRow() < len(self.result_set)-1)
        self.count_hits.setText(str(len(self.result_set)))
        if msg:
            self.stop_btn.hide()
            self.empty_hits.setText('未找到例句，试试更短的关键词或其他节目。')
        if msg and self.result_set:
            count = len({hit.entry.get('program_id') for hit in self.result_set if hit.entry.get('program_id')})
            if count:
                msg += f'  ·  来自 {count} 期节目'
        self.message.setText(msg or '正在搜索本机节目…')

    def selected_hit(self):
        i = self.hits.currentRow()
        return self.result_set[i] if 0 <= i < len(self.result_set) else None

    def detail(self, i):
        self.stop_preview()
        hit = self.selected_hit()
        self.hits.setVisible(bool(hit))
        self.empty_hits.setVisible(not hit)
        self.previous_hit.setEnabled(bool(hit and i > 0))
        self.next_hit.setEnabled(bool(hit and i+1 < len(self.result_set)))
        self.listen.setEnabled(bool(hit and hit.sound))
        self.enter.setEnabled(bool(hit and hit.index >= 0))
        self.save_example.setVisible(bool(hit and not hit.card))
        self.location.setText('')
        self.preview_status.clear()
        if not hit:
            self.kind.setText('听力练习')
            self.context_view.setHtml(
                '<h2>听同一个词，在不同节目里怎么说</h2>'
                '<p>从单词卡、讲解划词或生词库进入，也可以在上方直接搜索。</p>'
                '<h3>食べる</h3><p>勾选「含变形」，查找不同活用。</p>'
                '<h3>～てみる</h3><p>选择「语法表达」，对照前后文。</p>'
                '<h3>我的收藏</h3><p>不输入关键词直接搜索，回听已存的片段。</p>')
            return
        self.kind.setText(hit.kind)
        self.location.setText(stamp(hit.start)+(f'   ·   第 {hit.index+1} 句' if hit.index >= 0 else ''))
        chunks = [f'<b style="color:#6455bf">{escape(hit.entry["display_title"])}</b>']
        if hit.before:
            chunks.append('<p style="color:#787e9d">前句　'+escape(hit.before)+'</p>')
        chunks.append('<p style="font-size:20px;color:#242442;font-weight:600">'+marked(hit.text, hit.match)+'</p>')
        if hit.zh:
            chunks.append('<p style="font-size:16px;color:#555d7d">'+marked(hit.zh, hit.match)+'</p>')
        if hit.extra:
            chunks.append('<p style="color:#6055b2">'+escape(hit.extra)+'</p>')
        if hit.after:
            chunks.append('<p style="color:#787e9d">后句　'+escape(hit.after)+'</p>')
        if hit.note:
            chunks.append('<p><b>已保存的讲解</b></p>'+escape(hit.note).replace('\n', '<br>'))
        self.context_view.setHtml(''.join(chunks))
        self.preview_status.setText('收藏存档' if hit.card and hit.sound else '这条收藏没有关联音频'
                                    if hit.card else '分离人声' if hit.entry.get('clean') else '本地音轨')

    def collect_example(self):
        hit = self.selected_hit()
        if not hit or hit.card:
            return
        try:
            saved = self.host.save_card(hit.entry['folder'].name, hit.entry.get('source', ''),
                                        hit.start, hit.end, hit.text, hit.zh, hit.note,
                                        clip(hit, self.host.db_path, preview=False))
            self.preview_status.setText('已加入「收藏与复习」' if saved else '已收藏，保留原有复习进度')
        except (OSError, EOFError, wave.Error, sqlite3.Error, ValueError):
            self.preview_status.setText('未能收藏，请检查本地音频和收藏库')

    def move_hit(self, step):
        i = self.hits.currentRow()+step
        if 0 <= i < len(self.result_set):
            self.hits.setCurrentRow(i)
            self.preview()

    def preview(self):
        hit = self.selected_hit()
        if not hit or not hit.sound:
            return
        if self.sample.isPlaying():
            self.stop_preview()
            return
        self.stop_preview()
        try:
            self.buffer.setData(clip(hit, self.host.db_path))
            self.buffer.open(QIODevice.ReadOnly)
            self.speaker.setVolume(self.host.vol.value()/100)
            self.speaker.setMuted(self.host.audio.isMuted())
            self.sample.setSourceDevice(self.buffer, QUrl('sample.wav'))
            self.sample.play()
        except (OSError, EOFError, wave.Error, sqlite3.Error, ValueError) as exc:
            self.preview_status.setText('无法试听，'+str(exc)[:60])

    def play_match(self):
        hit = self.selected_hit()
        if not hit:
            return
        if hit.index < 0:
            self.preview()
            return
        self.stop_preview()
        try:
            current = lines(hit.entry)
            if (hit.index >= len(current) or current[hit.index][2] != hit.text
                    or abs(current[hit.index][0]-hit.start) > .15):
                raise ValueError()
        except (OSError, ValueError, TypeError, AttributeError):
            self.preview_status.setText('本期台词已变化，请重新搜索。')
            return
        self.host.open_entry(hit.entry, hit.index)
