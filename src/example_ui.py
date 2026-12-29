"""Local concordance and an independent player for short listening comparisons."""
from collections import Counter
from html import escape
import sqlite3
import threading
import wave

from PySide6.QtCore import Qt, QBuffer, QIODevice, QSignalBlocker, QSize, QUrl
from PySide6.QtGui import QColor, QFont
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLineEdit, QListWidget,
                               QListWidgetItem, QStyledItemDelegate, QStyle,
                               QComboBox, QSizePolicy)

from courses import programs
from reading455 import ReadingBrowser
from themes454 import is_dark
from design import button, label, panel, row, Choice, Check
from examples352 import SCOPES, search, clip, norm, validate
from knowledge430 import Index
from knowledge433 import Catalog
import knowledge434
from twilight import icon, IRIS


ANNOTATIONS = SCOPES[10:13]


def stamp(seconds):
    t = int(seconds)
    return (f'{t//3600}:' if t >= 3600 else '')+f'{t//60%60:02d}:{t%60:02d}'


def match_span(text, term):
    if not term:
        return None
    start = text.find(term)
    if start >= 0:
        return start, start+len(term)
    key = norm(term)
    start = norm(text).find(key)
    stop = start+len(key)
    # Kana normalization and whitespace trimming can change character offsets.
    if key and start >= 0 and norm(text[start:stop]) == key:
        return start, stop


def marked(text, term):
    span = match_span(text, term)
    if span:
        start, stop = span
        html = (escape(text[:start])+'<span style="background:#ffedaf;color:#503314">'
                +escape(text[start:stop])+'</span>'+escape(text[stop:]))
    else:
        html = escape(text)
    return html.replace('\n', '<br>')


def named_programs(entries, index=None, stop=None):
    groups = index.programs(entries, stop) if index is not None else programs(entries)
    counts = Counter(group['title'] for group in groups)
    # Assign labels before filtering and keep the actual lesson keys for navigation.
    labeled = {}
    seen = Counter()
    for group in sorted(groups, key=lambda e: e['folder'].name):
        title = group['title']
        if counts[title] > 1:
            seen[title] += 1
            # Never pass a disambiguation prefix to the studio as a saved title.
            labeled[group['folder']] = dict(group, title=f'{seen[title]} · {title}',
                                             variants=group.get('variants') or [group])
    return [labeled.get(g['folder'], g) for g in groups]


def origin(hit):
    if hit.card:
        return '收藏存档' if hit.sound else '收藏 · 无关联音频'
    if not hit.sound:
        return '本地记录'
    return '分离人声' if hit.entry.get('clean') else '本地音轨'


def sentence_range(hit):
    if hit.index < 0:
        return '需复核' if hit.category in ANNOTATIONS else ''
    if hit.category in ANNOTATIONS and len(hit.rows) > 1:
        return f'第 {hit.rows[0]+1}–{hit.rows[-1]+1} 句'
    return f'第 {hit.index+1} 句'


def hit_title(hit):
    parts = [hit.category]
    if hit.relation:
        parts.append(hit.relation)
    if hit.category in ANNOTATIONS:
        parts.append(sentence_range(hit))
        if hit.depth:
            parts.append(hit.depth)
    elif hit.card and hit.category != '收藏句子':
        parts.append('收藏')
    if hit.end > hit.start:
        parts.append(stamp(hit.start))
    parts.append(hit.entry['display_title'])
    return '  ·  '.join(parts)


def snippet(hit):
    if hit.category in ANNOTATIONS:
        span = match_span(hit.note, hit.match)
        start = max(0, span[0]-8) if span else 0
        return ('…' if start else '') + hit.note[start:start+100]
    detail = hit.extra if hit.card or hit.category != '台词' else hit.zh
    return detail or hit.zh or hit.extra or '暂无中文'


def hit_html(hit):
    source = origin(hit)
    tags = [hit.category]
    if hit.relation and not hit.reason.startswith(hit.relation):
        tags.append(hit.relation)
    if hit.category in ANNOTATIONS:
        tags.append(hit.extra)
    elif not hit.card and not hit.relation.startswith(hit.kind):
        tags.append(hit.kind)
    tags.append(source)
    chunks = [f'<b style="color:#6455bf">{escape(hit.entry["display_title"])}</b>',
              '<p style="color:#6055b2">' + escape('  ·  '.join(dict.fromkeys(filter(None, tags)))) + '</p>']
    if hit.reason:
        chunks.append('<p style="color:#6055b2;white-space:pre-wrap">'+marked(hit.reason, hit.match)+'</p>')
    if hit.extra and hit.extra != hit.reason and hit.category not in ANNOTATIONS:
        chunks.append('<p style="color:#6055b2">'+marked(hit.extra, hit.match)+'</p>')
    if hit.before:
        chunks.append('<p style="color:#787e9d">前句　'+escape(hit.before)+'</p>')
    chunks.append('<p style="font-size:20px;color:#242442;font-weight:600">'+marked(hit.text, hit.match)+'</p>')
    if hit.zh:
        chunks.append('<p style="font-size:16px;color:#555d7d">'+marked(hit.zh, hit.match)+'</p>')
    if hit.after:
        chunks.append('<p style="color:#787e9d">后句　'+escape(hit.after)+'</p>')
    if hit.note:
        title = hit.category if hit.category in ANNOTATIONS else '已保存的讲解'
        chunks.append(f'<p><b>{title}</b></p>'+marked(hit.note, hit.match))
    return ''.join(chunks)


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
        dark = is_dark(option.widget)
        active, hover, normal = (('#393962', '#2b3047', '#202437') if dark
                                 else ('#eeedff', '#f6f6fd', '#ffffff'))
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(active if selected else hover if option.state & QStyle.State_MouseOver else normal))
        painter.drawRoundedRect(rect, 11, 11)
        if selected:
            painter.fillRect(rect.left()+2, rect.top()+18, 3, rect.height()-36, QColor(IRIS))

        def line(text, y, size, color, bold=False):
            font = QFont('Microsoft YaHei UI')
            font.setPixelSize(size)
            font.setBold(bold)
            painter.setFont(font)
            painter.setPen(QColor(color))
            value = painter.fontMetrics().elidedText(' '.join(text.split()), Qt.ElideRight, max(10, rect.width()-34))
            painter.drawText(rect.left()+16, rect.top()+y, value)

        line(hit_title(hit), 21, 12, '#c9c2ff' if dark else '#635bb1', True)
        line(hit.text, 49, 16, '#eef0fc' if dark else '#252945', True)
        line(index.data(Qt.UserRole+1), 73, 13, '#c4cae2' if dark else '#747994')
        painter.restore()


class ExampleRoom:
    def build_search(self):
        self.search_index = Index(self.home)
        self.indexed.connect(self.index_update)
        self.rebuilding = False
        self.comparison = None
        self.search_db = None
        self.term_rows = self.catalog = None
        self.search_page = QWidget()
        page = QVBoxLayout(self.search_page)
        page.setContentsMargins(12, 8, 12, 4)
        page.setSpacing(13)
        header, box = panel(18, 12)
        page.addWidget(header)
        self.message = label('联查台词、生词、语法、表达、讲解和笔记，按回车搜索。', 'muted')
        self.message.setWordWrap(True)
        self.message.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.stop_btn = button('停止搜索', lambda: self.stopped_search(keep=True), 'ghost')
        self.stop_btn.hide()
        self.compare_btn = button('跨节目对照', self.compare, 'ghost')
        self.compare_btn.setToolTip('在全部节目中查同一个表达，选择左侧台词，再对照另一期节目。')
        self.clear_index_btn = button('清除索引', self.clear_index, 'ghost')
        self.clear_index_btn.setToolTip('只清除本窗口的内存索引。下次检索自动按需建立，学习资料不变。')
        self.rebuild_btn = button('重建索引', self.rebuild_index, 'ghost')
        self.rebuild_btn.setToolTip('重新读取本学习库所有节目的台词和校正，完成后可重新搜索。')
        row(box, label('搜台词', 'title'), label('本地搜索', 'tag'),
            self.message, self.stop_btn, self.compare_btn, self.clear_index_btn,
            self.rebuild_btn).setStretch(2, 1)
        self.text = QLineEdit()
        self.text.setClearButtonEnabled(True)
        self.text.addAction(icon('search', IRIS), QLineEdit.LeadingPosition)
        self.text.setPlaceholderText('搜索台词、生词、语法、人名、讲解或笔记')
        self.text.returnPressed.connect(self.search)
        self.scope, self.program = Choice(), Choice()
        self.scope.addItems(SCOPES)
        self.scope.setMaxVisibleItems(len(SCOPES))
        self.program.addItem('全部节目', '')
        self.program.setMinimumContentsLength(8)
        self.program.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.program.setMaximumWidth(195)
        self.forms = Check('含变形与口语')
        self.forms.setChecked(True)
        self.forms.setToolTip('搜「食べる」也能找到「食べた」，「てしまう」和「ちゃう」可以互查。\n'
                              '取消勾选后重新搜索，「全部内容」「日语台词」「台词」只查原文。\n'
                              '「语法」保留语法规则和词形匹配，不展开口语。')
        self.scope.setAccessibleName('搜索范围')
        self.program.setAccessibleName('按节目筛选')
        self.text.setAccessibleName('搜索关键词')
        row(box, self.text, self.scope, self.program, self.forms,
            button('搜索', self.search, 'go')).setStretch(0, 1)
        self.scope.currentIndexChanged.connect(self.scope_changed)
        self.text.textChanged.connect(self.query_changed)
        self.program.currentIndexChanged.connect(lambda: self.query_changed(keep_entity=True))
        self.forms.toggled.connect(self.query_changed)
        body = QHBoxLayout()
        body.setSpacing(14)
        page.addLayout(body, 1)
        left, column = panel(14, 8)
        body.addWidget(left, 11)
        self.count_hits = label('0', 'tag')
        self.hit_hint = label('双击定位原句、选段或试听存档', 'hint')
        self.entity = Choice()
        self.entity.setAccessibleName('按对象筛选')
        self.entity.setAccessibleDescription('选择单个对象时，只显示能区分的匹配。选「全部对象」可查看共用称呼。')
        self.entity.setPlaceholderText('词库已更新，请重选对象')
        self.entity.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.entity.setFixedWidth(352)
        self.entity.hide()
        self.entity.currentIndexChanged.connect(self.search)
        row(column, label('搜索结果', 'head'), self.count_hits, None, self.hit_hint, self.entity)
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
        self.context_view = ReadingBrowser()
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
        self.sample.errorOccurred.connect(self.preview_error)
        self.detail(-1)

    def sample_state(self, *_):
        self.listen.setText('停止' if self.sample.isPlaying() else '听原声')

    def scope_changed(self, scope):
        self.forms.setEnabled(scope not in (2, 3, 4))
        hints = ('搜索台词、生词、语法、人名、讲解或笔记', '例如 食べた、楽しい',
                 '输入中文字幕中的词语', '例如 ～てみる、～てしまう', '输入姓名、昵称、译名或歌名')
        self.text.setPlaceholderText(hints[scope] if scope < 5 else f'可留空，浏览「{SCOPES[scope]}」')
        self.query_changed()

    def set_entities(self, choices=None):
        selected = self.entity.currentData() if choices is not None else None
        # Keep a removed choice invalid, even on a second Enter, until the user chooses again.
        filtered = selected is not None or self.entity.count() > 0 and self.entity.currentIndex() != 0
        invalid = choices is not None and filtered and selected not in choices
        with QSignalBlocker(self.entity):
            self.entity.clear()
            if choices is not None and (len(choices) > 1 or filtered):
                self.entity.addItem(f'全部对象（{len(choices)}）' if choices else '全部对象')
                for key in choices:
                    title = ' · '.join(key)
                    self.entity.addItem(title, key)
                    self.entity.setItemData(self.entity.count()-1, '<p>'+escape(title)+'</p>', Qt.ToolTipRole)
                index = choices.index(selected)+1 if selected in choices else 0
                self.entity.setCurrentIndex(-1 if invalid else index)
        title = self.entity.currentText() or self.entity.placeholderText()
        self.entity.setToolTip('<b>'+escape(title)+'</b><br>'+self.entity.accessibleDescription())
        self.entity.setVisible(bool(self.entity.count()))
        self.hit_hint.setVisible(not self.entity.count())
        return not invalid

    def query_changed(self, *_, keep_entity=False):
        if self.result_set or not self.stop_btn.isHidden():
            self.stopped_search(keep_entity=True)
        if not keep_entity:
            self.set_entities()
        self.empty_hits.setText('按回车开始搜索')
        self.message.setText('按回车或点击「搜索」查看当前条件的结果。')

    def search_choices(self):
        previous = self.program.currentData()
        with QSignalBlocker(self.program):
            self.program.clear()
            self.program.addItem('全部节目', '')
            for entry in named_programs(self.search_index.scan()[0], self.search_index):
                self.program.addItem(entry['title'], entry['folder'].name)
            self.program.setCurrentIndex(max(0, self.program.findData(previous)))
        if previous != self.program.currentData():
            self.query_changed(keep_entity=True)

    def find_examples(self, phrase):
        self.host.switch('search')
        if self.host.current_page() != 'search':
            return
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

    def stopped_search(self, *, keep=False, keep_entity=False):
        # Queued result batches may already be on the GUI thread's event queue.
        if self.comparison is not None:
            self.comparison.reject()
        running = not self.stop_btn.isHidden()
        rebuilding = self.rebuilding
        self.run_id += 1
        self.stopped.set()
        self.stop_preview()
        self.stop_btn.hide()
        self.stop_btn.setText('停止搜索')
        self.rebuilding = False
        self.rebuild_btn.setEnabled(True)
        if not keep:
            if not keep_entity:
                self.set_entities()
                self.term_rows = self.catalog = None
            self.result_set = []
            self.hits.clear()
            self.count_hits.setText('0')
            self.detail(-1)
            self.empty_hits.setText('还没有搜索结果')
            self.message.setText('按回车或点击「搜索」查看当前条件的结果。')
        elif rebuilding:
            self.message.setText('已停止重建，原索引仍可用。')
            self.empty_hits.setText('可按回车重新检索')
        elif running:
            self.message.setText(f'已停止搜索，保留 {len(self.result_set)} 条结果。')
            self.empty_hits.setText('已停止搜索')

    def search_active(self):
        w = self.host
        return (not w.retired and not w.archiving and not w.account_page.frozen
                and w.current_page() == 'search' and w.study_home == self.home)

    def clear_index(self):
        if not self.search_active():
            return
        self.stopped_search(keep_entity=True)
        self.term_rows = self.catalog = None
        self.search_index.clear()
        self.message.setText('已清除内存索引，学习资料不变。再次搜索时会自动建立。')

    def rebuild_index(self):
        if self.rebuilding or not self.search_active():
            return
        self.stopped_search(keep_entity=True)
        self.stopped = threading.Event()
        self.search_db = self.host.db_path
        self.rebuilding = True
        self.rebuild_btn.setEnabled(False)
        self.stop_btn.setText('停止重建')
        self.stop_btn.show()
        self.empty_hits.setText('正在整理本库全部节目…')
        self.message.setText('正在扫描本地课程…')
        args = (self.run_id, self.search_index, self.stopped)
        try:
            threading.Thread(target=self.build_index, args=args, daemon=True).start()
        except RuntimeError:
            self.index_update(self.run_id, self.search_index, -1, 0, None)

    def build_index(self, seq, old, stop):
        def send(done, total, report=None):
            if not stop.is_set():
                try:
                    self.indexed.emit(seq, old, done, total, report)
                except RuntimeError:
                    if not stop.is_set():
                        raise
        try:
            report = knowledge434.rebuild(old.home, stop, send)
        except Exception:
            report = None
        send(-1, 0, report)

    def index_update(self, seq, old, done, total, report):
        if (not self.rebuilding or seq != self.run_id or self.stopped.is_set()
                or old is not self.search_index or not self.search_active()
                or self.host.db_path != self.search_db):
            return
        if done >= 0:
            self.message.setText(f'正在重建索引　{done} / {total}')
            return
        self.stopped_search(keep_entity=True)
        if not report or report.index.home != self.home or (report.skipped and not report.count):
            self.message.setText('未能重建，已保留原索引。请检查课程缓存后再试。')
            return
        self.search_index = report.index
        self.term_rows = self.catalog = None
        old.clear()
        summary = f'已重建 {report.count} 份课程索引，共 {report.lines} 句。'
        if report.skipped:
            summary += f'跳过 {report.skipped} 份异常缓存。'
        self.message.setText(summary)
        self.empty_hits.setText('索引已更新，按回车重新搜索。')

    def search(self):
        if self.host.retired or self.host.archiving or self.host.current_page() != 'search':
            return
        phrase = self.text.text().strip()
        scope = self.scope.currentIndex()
        self.stopped_search(keep_entity=True)
        if not phrase and scope < 5:
            self.message.setText('请输入关键词，或选择「我的收藏」及其下方的分类直接浏览。')
            self.text.setFocus()
            return
        forms = self.forms.isEnabled() and self.forms.isChecked()
        terms = ()
        if scope == 4 or scope == 0 and forms:
            # The worker retains this immutable snapshot even if the local glossary is reloaded.
            rows = tuple(tuple(row) for row in self.host.terms.rows)
            if self.term_rows != rows:
                self.catalog = Catalog(rows)
                self.term_rows = rows
            terms = self.catalog
            if not self.set_entities(terms.choices(phrase)):
                self.message.setText('词库已变化，请重新选择对象。')
                self.empty_hits.setText('请在右上方重选对象。')
                return
        self.stopped = threading.Event()
        self.search_db = self.host.db_path
        self.message.setText('正在搜索当前学习库…')
        self.empty_hits.setText('搜索中…')
        self.stop_btn.show()
        args = (self.run_id, phrase, forms, scope, self.program.currentData(), terms,
                self.search_db, self.stopped, self.entity.currentData(), self.search_index)
        try:
            threading.Thread(target=self.lookup, args=args, daemon=True).start()
        except RuntimeError:
            self.stopped_search()
            self.message.setText('搜索暂时无法启动，请稍后重试。')

    def lookup(self, seq, phrase, forms, scope, program, terms, db, stop, entity, index):
        chunk = []
        warnings = []
        total = 0
        try:
            entries, skipped = index.scan(stop)
            if stop.is_set():
                return
            groups = named_programs(entries, index, stop)
            if stop.is_set():
                return
            if program:
                groups = [e for e in groups if any(v['folder'].name == program for v in e.get('variants', [e]))]
            for match in search(groups, phrase, forms, stop, scope, terms, db,
                                restricted=bool(program), index=index, warnings=warnings, entity=entity):
                if stop.is_set():
                    return
                chunk.append(match)
                total += 1
                if total == 1 or len(chunk) == 16:
                    self.results.emit(seq, chunk, '')
                    chunk = []
            if warnings:
                msg = '收藏暂时无法读取，仍显示可查的资料。可稍后重试。' if total else '收藏暂时无法读取，请稍后重试。'
            else:
                msg = '显示前 300 条，请缩小范围' if total == 300 else '搜索完成'
            if skipped:
                msg += f'  ·  跳过 {skipped} 份异常缓存'
        except Exception:
            msg = '部分内容未能搜索，请检查学习缓存或关闭变形匹配'
        if stop.is_set():
            return
        try:
            self.results.emit(seq, chunk, msg)
        except RuntimeError:
            if not stop.is_set():
                raise

    def show_results(self, seq, chunk, msg):
        if (seq != self.run_id or self.stopped.is_set() or self.host.retired
                or self.host.current_page() != 'search' or self.host.db_path != self.search_db):
            return
        self.result_set.extend(chunk)
        for hit in chunk:
            item = QListWidgetItem(hit.text)
            item.setData(Qt.UserRole, hit)
            summary = snippet(hit)
            item.setData(Qt.UserRole+1, summary)
            item.setData(Qt.AccessibleTextRole, '  '.join((hit_title(hit), hit.text, summary)))
            item.setToolTip('<p>' + '<br>'.join(map(escape, (hit_title(hit), hit.text, summary))) + '</p>')
            self.hits.addItem(item)
        if self.hits.currentRow() < 0 and self.result_set:
            self.hits.setCurrentRow(0)
        self.next_hit.setEnabled(0 <= self.hits.currentRow() < len(self.result_set)-1)
        self.count_hits.setText(str(len(self.result_set)))
        if msg:
            self.stop_btn.hide()
            empty = ('没有能区分的匹配，选「全部对象」可查看共用称呼。' if self.entity.currentData()
                     else '没有匹配的资料，试试更短的关键词或其他节目。')
            self.empty_hits.setText(msg if '无法读取' in msg else empty)
        if msg and self.result_set:
            types = Counter(hit.category for hit in self.result_set)
            msg += '  ·  ' + '  '.join(f'{name} {n}' for name, n in types.items())
            count = len({hit.entry.get('program_id') for hit in self.result_set if hit.entry.get('program_id')})
            if count:
                msg += f'  ·  来自 {count} 期节目'
        self.message.setText(msg or '正在搜索当前学习库…')

    def selected_hit(self):
        i = self.hits.currentRow()
        if (0 <= i < len(self.result_set) and not self.host.retired and self.host.db_path == self.search_db):
            return self.result_set[i]

    def detail(self, i):
        self.stop_preview()
        hit = self.selected_hit()
        self.hits.setVisible(bool(hit))
        self.empty_hits.setVisible(not hit)
        self.previous_hit.setEnabled(bool(hit and i > 0))
        self.next_hit.setEnabled(bool(hit and i+1 < len(self.result_set)))
        self.listen.setEnabled(bool(hit and hit.sound))
        self.enter.setEnabled(bool(hit and hit.index >= 0))
        self.save_example.setVisible(bool(hit and not hit.card and hit.category not in ANNOTATIONS))
        self.location.setText('')
        self.preview_status.clear()
        if not hit:
            self.kind.setText('本地资料')
            self.context_view.setHtml(
                '<h2>在节目和收藏里找例句</h2>'
                '<p>用日语或中文联查台词、生词、语法和表达。也可以选择一期节目缩小范围。</p>'
                '<h3>含变形与口语</h3><p>搜「食べる」找「食べた」，搜「てしまう」找「ちゃう」。取消勾选后再搜，可只看原文命中。</p>'
                '<h3>～てみる</h3><p>选择「语法表达」，对照前后文。</p>'
                '<h3>声优、角色与歌曲</h3><p>用昵称或歌名搜索。一个名称对应多个对象时，可在结果上方筛选。</p>'
                '<h3>讲解与笔记</h3><p>选「单句讲解」「选段讲解」或「个人笔记」可留空浏览，双击回到原句或完整选段。</p>')
            return
        self.kind.setText(hit.category)
        at = stamp(hit.start) if hit.end > hit.start else ''
        self.location.setText('   ·   '.join(filter(None, (at, sentence_range(hit)))))
        source = origin(hit)
        self.context_view.setHtml(hit_html(hit))
        if hit.category in ANNOTATIONS and hit.index < 0:
            self.preview_status.setText(f'{source}  ·  需复核，原文或范围已变化，暂时无法定位。')
        else:
            self.preview_status.setText(source + ('  ·  暂无可定位的原句' if hit.index < 0 else ''))

    def collect_example(self):
        hit = self.selected_hit()
        if not hit or hit.card or hit.category in ANNOTATIONS:
            return
        try:
            saved = self.host.save_card(hit.entry['folder'].name, hit.entry.get('source', ''),
                                        hit.start, hit.end, hit.text, hit.zh, hit.note,
                                        clip(hit, self.host.db_path, preview=False))
            self.preview_status.setText('已加入「收藏与复习」' if saved else '已收藏，保留原有复习进度')
        except (OSError, EOFError, wave.Error, sqlite3.Error, ValueError):
            self.preview_status.setText('未能收藏，请检查节目音频和收藏库后重新搜索。')

    def move_hit(self, step):
        i = self.hits.currentRow()+step
        if 0 <= i < len(self.result_set):
            self.hits.setCurrentRow(i)
            self.preview()

    def compare(self):
        from compare_ui import Compare
        if self.comparison is not None or not self.search_active() or self.rebuilding:
            return
        left = self.selected_hit()
        if not left or not self.text.text().strip():
            self.message.setText('先在全部节目里搜索一个表达，选中一条结果。')
            return
        choices = knowledge434.alternatives(left, self.result_set)
        if not choices:
            self.message.setText('需要两期可定位的结果。请选「全部节目」，换个关键词或选择其他台词。')
            return
        self.stop_preview()
        dialog = self.comparison = Compare(self, left, choices)

        def finished():
            if self.comparison is dialog:
                self.comparison = None
                self.stop_preview()
            dialog.deleteLater()

        dialog.finished.connect(finished)
        dialog.open()

    def current_result(self, hit):
        return (self.search_active() and self.search_db == self.host.db_path
                and any(hit is item for item in self.result_set))

    def preview(self):
        hit = self.selected_hit()
        if not hit or not hit.sound:
            return
        if self.sample.isPlaying():
            self.stop_preview()
            return
        self.preview_hit(hit)

    def preview_hit(self, hit):
        if not hit.sound or not self.current_result(hit):
            return False
        self.stop_preview()
        try:
            if self.comparison is not None:
                validate(hit, self.host.db_path, location=True)
            self.buffer.setData(clip(hit, self.host.db_path))
            if not self.buffer.open(QIODevice.ReadOnly):
                raise ValueError()
            self.speaker.setVolume(self.host.vol.value()/100)
            self.speaker.setMuted(self.host.audio.isMuted())
            self.sample.setSourceDevice(self.buffer, QUrl('sample.wav'))
            self.sample.play()
            return True
        except (OSError, EOFError, wave.Error, sqlite3.Error, ValueError, TypeError, AttributeError):
            self.stop_preview()
            self.preview_status.setText('无法试听，资料或音频可能已变化，请重新搜索。')
            return False

    def preview_error(self, *_):
        if not self.sample.source().isEmpty() and self.sample.error() != QMediaPlayer.NoError:
            self.stop_preview()
            self.preview_status.setText('试听失败，请检查本地音频。')

    def play_match(self):
        hit = self.selected_hit()
        if not hit:
            return
        if hit.index < 0:
            self.preview()
            return
        self.open_hit(hit)

    def open_hit(self, hit):
        if hit.index < 0 or not self.current_result(hit):
            return False
        self.stop_preview()
        try:
            validate(hit, self.host.db_path, location=True)
        except (OSError, ValueError, TypeError, AttributeError, sqlite3.Error):
            self.preview_status.setText('台词或记录已变化，请重新搜索。')
            return False
        self.host.open_entry(hit.entry, hit if hit.category in ANNOTATIONS else hit.index)
        if self.host.current_page() != 'studio':
            self.preview_status.setText('未切换节目。请检查当前任务或未保存的文字。')
            return False
        return True
