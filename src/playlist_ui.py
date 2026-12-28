"""Session playlist. Neither the review player nor the studio timeline is reused."""
from collections import Counter
from html import escape
import sqlite3
import threading

from PySide6.QtCore import Qt, QSignalBlocker, QTimer, Signal
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtWidgets import (QDialog, QDoubleSpinBox, QListWidget, QPushButton,
                               QSizePolicy, QVBoxLayout)

import playlist424 as playlist
from design import Check, Choice, button, label, panel, row
from dictation421 import ClipPlayer
from example_ui import stamp


def timestamp(seconds):
    ms = round(seconds * 1000)
    whole, fraction = divmod(ms, 1000)
    return f'{stamp(whole)}.{fraction:03d}'


def read_audio(signal, serial, path, track):
    try:
        result = playlist.audio(path, track)
    except Exception as exc:
        # Always settle a decoder request. Never show raw decoder or filesystem errors.
        result = next((message for message in (playlist.LIMIT_MESSAGE, playlist.CHANGED_MESSAGE)
                       if isinstance(exc, ValueError) and exc.args == (message,)), '')
    try:
        signal.emit(serial, result)
    except RuntimeError:
        pass  # The account window has already been destroyed.


class PlaylistDialog(QDialog):
    loaded = Signal(int, object)

    def __init__(self, w):
        super().__init__(w)
        self.setAttribute(Qt.WA_DontShowOnScreen, w.testAttribute(Qt.WA_DontShowOnScreen))
        self.setWindowModality(Qt.WindowModal)
        self.setWindowTitle('原声播放列表')
        self.resize(816, 512)
        self.host = w
        self.path = w.db_path
        self.tracks = self.items = self.results = ()
        self.current = self.item = None
        self.serial = self.workers = 0
        self.pending = None
        self.state = 'idle'
        self.paused = False
        self.pause_timer = QTimer(self)
        self.pause_timer.setSingleShot(True)
        self.pause_timer.setTimerType(Qt.PreciseTimer)
        self.pause_timer.timeout.connect(self.advance)
        self.clip = ClipPlayer(w, self)
        self.player = self.clip.player
        self.clip.error.connect(self.play_error)
        self.player.mediaStatusChanged.connect(self.media_status, Qt.QueuedConnection)
        self.loaded.connect(self.ready, Qt.QueuedConnection)
        self.finished.connect(self.stop)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)
        self.count = label('', 'tag')
        self.add_current = button('加入当前', lambda: self.add((self.current,)))
        self.add_results = button('加入结果', lambda: self.add(self.results), 'go')
        row(layout, label('原声播放列表', 'title'), self.count, None, self.add_current, self.add_results)
        box, body = panel(14, 10)
        layout.addWidget(box, 1)
        self.program = Choice()
        self.program.setAccessibleName('按节目筛选播放列表')
        self.program.setSizeAdjustPolicy(Choice.AdjustToMinimumContentsLengthWithIcon)
        self.program.setMinimumContentsLength(9)
        self.randomize = Check('随机播放')
        self.remove = button('从列表移除', self.remove_item)
        self.clear = button('清空列表', lambda: self.replace(()), 'ghost')
        self.clear.setToolTip('清空全部节目的播放列表，保留原收藏')
        row(body, label('节目', 'muted'), self.program, self.randomize, None, self.remove,
            self.clear).setStretch(1, 3)
        self.list = QListWidget()
        self.list.setAccessibleName('播放顺序')
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setTextElideMode(Qt.ElideRight)
        self.list.setUniformItemSizes(True)
        body.addWidget(self.list, 1)
        self.empty = label('先加入当前收藏，或加入收藏页本次筛选的结果。', 'muted')
        self.empty.setAlignment(Qt.AlignCenter)
        body.addWidget(self.empty, 1)
        self.position = label('', 'head')
        self.position.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.source = label('', 'tag')
        row(body, self.position, self.source).setStretch(0, 1)

        self.previous = button('上一条', lambda: self.step(-1))
        self.toggle = button('播放', self.toggle_play, 'go')
        self.toggle.setMinimumWidth(86)
        self.next = button('下一条', lambda: self.step(1))
        self.stop_button = button('停止', self.stop)
        self.speed = Choice()
        self.speed.setAccessibleName('播放倍速')
        for rate in (0.6, 0.8, 1.0, 1.2, 1.5, 2.0):
            self.speed.addItem(f'{rate}×', rate)
        self.speed.setCurrentIndex(2)
        self.speed.currentIndexChanged.connect(self.update_speed)
        self.gap = QDoubleSpinBox()
        self.gap.setAccessibleName('句间停顿秒数')
        self.gap.setDecimals(1)
        self.gap.setRange(0, 30)
        self.gap.setSingleStep(.5)
        self.gap.setSuffix(' 秒')
        row(body, self.previous, self.toggle, self.next, self.stop_button, None,
            label('倍速', 'muted'), self.speed, label('句间停顿', 'muted'), self.gap)
        self.message = label('', 'muted')
        self.message.setWordWrap(True)
        row(layout, self.message, button('关闭', self.reject, 'ghost')).setStretch(0, 1)
        for action in self.findChildren(QPushButton):
            action.setAutoDefault(False)
        self.list.currentRowChanged.connect(self.select)
        self.list.itemDoubleClicked.connect(self.play)
        self.program.currentIndexChanged.connect(self.filter_program)
        self.randomize.toggled.connect(self.shuffle)

    def present(self, ids, selected_id):
        if self.path != self.host.db_path:
            self.reset()
        self.path = self.host.db_path
        self.clip.sound.setVolume(self.host.audio.volume())
        self.clip.sound.setMuted(self.host.audio.isMuted())
        try:
            available = {t.id: t for t in playlist.items(self.host)}
        except (OSError, ValueError, sqlite3.Error):
            self.stop()
            self.host.status.setText('无法读取收藏，请稍后再打开原声列表。')
            return
        self.results = tuple(available[i] for i in ids if i in available)
        self.current = available.get(selected_id) if selected_id in ids else None
        self.add_current.setEnabled(self.current is not None)
        self.add_results.setEnabled(bool(self.results))
        self.add_results.setText(f'加入结果  {len(self.results)} 条')
        # The collection can change while this dialog is closed. SQLite may reuse a removed ID.
        self.replace(tuple(t for t in self.tracks if available.get(t.id) == t))
        self.show()
        self.list.setFocus()

    def reset(self):
        self.reject()
        self.current = None
        self.results = ()
        self.replace(())

    def add(self, tracks):
        existing = {t.id for t in self.tracks}
        extra = tuple(t for t in tracks if t and t.id not in existing)
        if not extra:
            self.message.setText('已在播放列表中，无需重复添加。')
            return
        self.replace(self.tracks + extra, show_all=True)
        self.message.setText(f'已加入 {len(extra)} 条。双击一条可从这里开始播放。')

    def remove_item(self):
        if self.item:
            self.replace(tuple(t for t in self.tracks if t.id != self.item.id))
            self.message.setText('已从播放列表移除，原收藏仍保留。')

    def replace(self, tracks, *, show_all=False):
        if self.item not in tracks:
            self.item = None
        self.tracks = tracks
        titles = {t.program: t.title for t in tracks}
        counts = Counter(titles.values())
        self.names = {key: f'{i} · {title}' if counts[title] > 1 else title
                      for i, (key, title) in enumerate(titles.items(), 1)}
        with QSignalBlocker(self.program):
            selected = '' if show_all else self.program.currentData()
            self.program.clear()
            self.program.addItem('全部节目', '')
            for key, title in self.names.items():
                self.program.addItem(title, key)
            self.program.setCurrentIndex(max(0, self.program.findData(selected)))
        self.filter_program(keep=True)

    def filter_program(self, *_, keep=False):
        self.stop()
        key = self.program.currentData()
        self.items = tuple(t for t in self.tracks if not key or t.program == key)
        self.shuffle(keep=keep)
        self.message.setText('列表仅在本次会话保留。关闭面板会停播，回听不评分。')

    def shuffle(self, *_, keep=True):
        current = self.item.id if keep and self.item else None
        ids = {t.id for t in self.items}
        subset = tuple(t for t in self.tracks if t.id in ids)
        self.items = playlist.order(subset, randomize=self.randomize.isChecked(), current=current)
        self.count.setText(f'{len(self.items)} / {len(self.tracks)} 条')
        self.list.setVisible(bool(self.items))
        self.empty.setVisible(not self.items)
        with QSignalBlocker(self.list):
            self.list.clear()
            for i, t in enumerate(self.items, 1):
                title = ' '.join(self.names[t.program].split())
                line = ' '.join(t.text.split())
                word = ' '.join(t.word.split())
                entry = f'【{word}】{line}' if word else line
                self.list.addItem(f'{i:02d}   {stamp(t.start)}   ·   {title}   ·   {entry}')
                self.list.item(i-1).setToolTip(f'<p>{escape(title)} · {stamp(t.start)}'
                                               f'<br>{escape(entry)}</p>')
            index = next((i for i, t in enumerate(self.items) if t.id == current), 0)
            self.list.setCurrentRow(index)
        self.item = self.items[index] if self.items else None
        if self.waiting and index+1 >= len(self.items):
            self.complete()
        self.sync()

    def select(self, index):
        self.stop()
        self.item = self.items[index] if 0 <= index < len(self.items) else None
        self.sync()

    @property
    def loading(self):
        return self.state == 'loading'

    @property
    def waiting(self):
        return self.state == 'waiting'

    def sync(self):
        i = self.list.currentRow()
        self.previous.setEnabled(i > 0)
        self.next.setEnabled(0 <= i < len(self.items)-1)
        self.toggle.setEnabled(bool(self.item))
        self.stop_button.setEnabled(self.state in ('playing', 'loading', 'waiting'))
        self.remove.setEnabled(bool(self.item))
        self.clear.setEnabled(bool(self.tracks))
        self.toggle.setText('取消加载' if self.loading else '继续' if self.paused else
                            '暂停' if self.state in ('playing', 'waiting') else
                            '从头播放' if self.state == 'done' else '播放')
        t = self.item
        self.source.setVisible(bool(self.source.text()))
        self.position.setText(f'{i+1} / {len(self.items)}   ·   {timestamp(t.start)} – {timestamp(t.end)}'
                              f'   ·   {self.names[t.program]}' if t else '')

    def active(self):
        w = self.host
        return (self.isVisible() and not w.retired and not w.archiving
                and self.path == w.db_path and w.current_page() == 'review')

    def stop(self):
        self.serial += 1
        self.pending = None
        self.pause_timer.stop()
        self.paused = False
        self.state = 'idle'
        self.clip.stop()
        self.source.clear()
        self.message.setText('已停止。')
        self.sync()

    def update_speed(self):
        self.player.setPlaybackRate(self.speed.currentData())

    def step(self, delta):
        index = self.list.currentRow() + delta
        if 0 <= index < len(self.items):
            self.list.setCurrentRow(index)
            self.play()

    def toggle_play(self):
        if self.loading:
            self.stop()
        elif self.waiting:
            self.paused = not self.paused
            if self.paused:
                self.remaining = max(0, self.pause_timer.remainingTime())
                self.pause_timer.stop()
                self.message.setText('已暂停，继续后将接着倒计时。')
            else:
                self.pause_timer.start(self.remaining)
                self.message.setText('句间停顿后将继续播放。')
            self.sync()
        elif self.state == 'playing':
            self.paused = not self.paused
            if self.paused:
                self.player.pause()
            else:
                self.player.play()
            self.sync()
        else:
            if self.state == 'done':
                self.list.setCurrentRow(0)
            self.play()

    def play(self):
        self.stop()
        if self.item is None or not self.active():
            return
        self.state = 'loading'
        self.message.setText('正在读取本地原声…')
        self.sync()
        self.pending = (self.serial, self.path, self.item)
        self.start_pending()

    def start_pending(self):
        # Bound concurrent decoders; only the latest queued selection matters.
        if self.pending is not None and self.workers < 2:
            self.workers += 1
            args = (self.loaded, *self.pending)
            self.pending = None
            try:
                threading.Thread(target=read_audio, args=args, daemon=True).start()
            except RuntimeError:
                self.workers -= 1
                self.play_error()

    def ready(self, serial, result):
        self.workers -= 1
        self.start_pending()
        if self.serial != serial or not self.loading:
            return
        if not self.active():
            self.stop()
            return
        if isinstance(result, str):
            self.play_error()
            if result:
                self.message.setText(result)
            return
        data, source = result
        self.state = 'playing'
        self.source.setText(source)
        self.message.setText('双击可切换播放起点。列表播放完会停止。')
        self.sync()
        self.update_speed()
        if self.clip.play_bytes(data):
            self.play_error()

    def play_error(self, *_):
        self.stop()
        hint = '可按「下一条」跳过。' if self.next.isEnabled() else '请检查原片或收藏存档。'
        self.message.setText('本条音频不可用。' + hint)

    def media_status(self, status):
        if (self.state != 'playing' or status != QMediaPlayer.EndOfMedia
                or self.player.mediaStatus() != status or not self.clip.buffer.isOpen()):
            return
        self.clip.stop()
        self.paused = False
        if self.list.currentRow()+1 >= len(self.items):
            self.complete()
        else:
            self.state = 'waiting'
            self.message.setText('句间停顿后将继续播放。')
            self.pause_timer.start(round(self.gap.value()*1000))
        self.sync()

    def complete(self):
        self.pause_timer.stop()
        self.paused = False
        self.state = 'done'
        self.message.setText('本轮已播放完。')

    def advance(self):
        if self.waiting and not self.paused and self.active():
            self.step(1)
