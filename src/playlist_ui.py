"""Session playlist. Neither the review player nor the studio timeline is reused."""
from collections import Counter
from html import escape
import sqlite3
import threading

from PySide6.QtCore import Qt, QSignalBlocker, QTimer, Signal
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtWidgets import (QDialog, QDoubleSpinBox, QListWidget, QPushButton,
                               QSizePolicy, QSpinBox, QVBoxLayout)

import playlist424 as playlist
from design import Check, Choice, button, label, panel, row
from dictation421 import ClipPlayer
from example_ui import stamp
from playlist425 import SleepTimer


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
    changed = Signal()

    def __init__(self, w):
        super().__init__(w)
        self.setAttribute(Qt.WA_DontShowOnScreen, w.testAttribute(Qt.WA_DontShowOnScreen))
        self.setWindowModality(Qt.WindowModal)
        self.setWindowTitle('原声播放列表')
        self.resize(816, 540)
        self.host = w
        self.path = w.db_path
        self.tracks = self.items = self.results = ()
        self.current = self.item = None
        self.serial = self.workers = 0
        self.pending = None
        self.state = 'idle'
        self.paused = False
        self.background = False
        self.sleep = SleepTimer(self)
        self.sleep.expired.connect(self.expire)
        self.sleep.changed.connect(self.update_timer)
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
        self.minutes = QSpinBox()
        self.minutes.setAccessibleName('定时停止分钟数')
        self.minutes.setRange(1, 180)
        self.minutes.setValue(15)
        self.minutes.setSuffix(' 分钟')
        self.start_timer = button('开始定时', self.arm_timer)
        self.cancel_timer = button('取消定时', self.cancel_sleep, 'ghost')
        self.countdown = label('', 'tag')
        row(body, label('定时停止', 'muted'), self.minutes, self.start_timer, self.cancel_timer,
            self.countdown, None, label('暂停和句间停顿也计入倒计时。', 'hint'))
        self.background_button = button('后台播放', self.send_to_background, 'go')
        self.background_button.setToolTip('收起面板，切换页面后可在底栏暂停、继续或停止原声。')
        self.message = label('', 'muted')
        self.message.setWordWrap(True)
        row(layout, self.message, self.background_button,
            button('关闭', self.reject, 'ghost')).setStretch(0, 1)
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
            self.host.status.setText('无法读取收藏，请稍后再打开原声列表。')
            return
        results = playlist.order(available[i] for i in ids if i in available)
        self.set_candidates(results, available.get(selected_id) if selected_id in ids else None)
        if self.background:
            self.reopen(from_collection=True)
            return
        # The collection can change while this dialog is closed. SQLite may reuse a removed ID.
        self.replace(tuple(t for t in self.tracks if available.get(t.id) == t))
        self.show()
        self.list.setFocus()

    def set_candidates(self, results, current):
        self.results, self.current = results, current
        self.add_current.setEnabled(self.current is not None)
        self.add_results.setEnabled(bool(self.results))
        self.add_results.setText(f'加入结果  {len(self.results)} 条')

    def send_to_background(self):
        if self.background_button.isEnabled() and self.active():
            self.background = True
            self.hide()
            self.changed.emit()

    def reopen(self, *_, from_collection=False):
        if self.background and self.active():
            self.background = False
            if not from_collection:
                # The previous catalog and its search may no longer be visible.
                self.set_candidates((), None)
            self.show()
            self.list.setFocus()
            self.sync()

    def arm_timer(self):
        if self.active():
            self.sleep.arm(self.minutes.value()*60000)

    def cancel_sleep(self):
        if not self.sleep.check():
            self.sleep.cancel()

    def update_timer(self):
        ms = self.sleep.remaining()
        self.start_timer.setEnabled(self.item is not None)
        self.start_timer.setText('开始定时' if ms is None else '重新定时')
        self.cancel_timer.setEnabled(ms is not None)
        self.countdown.setVisible(ms is not None)
        self.countdown.setText('剩余 ' + stamp((ms+999)//1000) if ms is not None else '')

    def reset(self):
        self.reject()
        self.set_candidates((), None)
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
        if show_all and self.state in ('loading', 'playing', 'waiting'):
            # Appending from another search must not restart the playing clip or the timer.
            self.items = self.tracks
            self.shuffle()
        else:
            self.filter_program(keep=True)

    def filter_program(self, *_, keep=False):
        if self.tracks:
            self.release_clip()
        else:
            self.stop()
        key = self.program.currentData()
        self.items = tuple(t for t in self.tracks if not key or t.program == key)
        self.shuffle(keep=keep)
        self.message.setText('列表仅在本次会话保留。切页继续听请选「后台播放」，关闭会停播。')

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
        else:
            self.sync()

    def select(self, index):
        self.release_clip()
        self.item = self.items[index] if 0 <= index < len(self.items) else None
        self.message.setText('点击播放，或双击列表中的一条开始回听。')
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
        self.background_button.setEnabled(self.stop_button.isEnabled())
        self.remove.setEnabled(bool(self.item))
        self.clear.setEnabled(bool(self.tracks))
        self.toggle.setText('取消加载' if self.loading else '继续' if self.paused else
                            '暂停' if self.state in ('playing', 'waiting') else
                            '从头播放' if self.state == 'done' else '播放')
        t = self.item
        self.source.setVisible(bool(self.source.text()))
        self.position.setText(f'{i+1} / {len(self.items)}   ·   {timestamp(t.start)} – {timestamp(t.end)}'
                              f'   ·   {self.names[t.program]}' if t else '')
        self.update_timer()
        self.changed.emit()

    def active(self):
        if self.sleep.check():
            return False
        w = self.host
        if (w.retired or w.archiving or w.account_page.frozen or self.path != w.db_path
                or not (self.isVisible() or self.background)):
            self.stop()
            return False
        return True

    def release_clip(self):
        # Changing tracks invalidates a decoder and a gap, but never renews a sleep deadline.
        self.serial += 1
        self.pending = None
        self.pause_timer.stop()
        self.paused = False
        self.state = 'idle'
        self.clip.stop()
        self.source.clear()

    def finish(self, message, state='idle'):
        background, self.background = self.background, False
        self.sleep.cancel()
        self.release_clip()
        self.state = state
        self.message.setText(message)
        if background:
            self.host.status.setText('原声列表  ·  ' + message)
        self.sync()

    def stop(self):
        self.finish('已停止。')

    def expire(self):
        self.finish('定时已结束。已停止播放，保留当前条目。')

    def update_speed(self):
        self.player.setPlaybackRate(self.speed.currentData())

    def step(self, delta):
        index = self.list.currentRow() + delta
        if 0 <= index < len(self.items) and self.active():
            with QSignalBlocker(self.list):
                self.list.setCurrentRow(index)
            self.item = self.items[index]
            self.play()

    def toggle_play(self):
        if not self.active():
            return
        if self.loading:
            self.stop()
        elif self.waiting:
            self.paused = not self.paused
            if self.paused:
                self.remaining = max(0, self.pause_timer.remainingTime())
                self.pause_timer.stop()
                self.message.setText('句间停顿已暂停。定时停止仍按实际时间计算。')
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
        if self.item is None or not self.active():
            return
        self.release_clip()
        self.state = 'loading'
        self.message.setText('正在读取本地原声…')
        self.pending = (self.serial, self.path, self.item)
        self.sync()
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
        if self.sleep.check():
            return
        self.start_pending()
        if self.serial != serial or not self.loading or not self.active():
            return
        if isinstance(result, str):
            self.play_error(message=result)
            return
        data, source = result
        self.state = 'playing'
        self.source.setText(source)
        self.message.setText('双击可切换播放起点。列表播放完会停止。')
        self.sync()
        self.update_speed()
        if self.serial == serial and self.active() and self.clip.play_bytes(data):
            self.play_error()

    def play_error(self, *_, message=''):
        hint = '可按「下一条」跳过。' if self.next.isEnabled() else '请检查原片或收藏存档。'
        self.finish(message or '本条音频不可用。' + hint)

    def media_status(self, status):
        if (self.state != 'playing' or status != QMediaPlayer.EndOfMedia
                or self.player.mediaStatus() != status or not self.clip.buffer.isOpen() or not self.active()):
            return
        if self.list.currentRow()+1 >= len(self.items):
            self.complete()
        else:
            self.clip.stop()
            self.paused = False
            self.state = 'waiting'
            self.message.setText('句间停顿后将继续播放。')
            self.pause_timer.start(round(self.gap.value()*1000))
            self.sync()

    def complete(self):
        self.finish('本轮已播放完。', 'done')

    def advance(self):
        if self.waiting and not self.paused:
            self.step(1)
