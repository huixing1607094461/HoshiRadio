"""Collection page. One active player and a separate schedule for each example."""
from functools import lru_cache
from datetime import date, datetime, timedelta
from html import escape
from pathlib import Path
from random import choice
import sqlite3
import time

from PySide6.QtCore import Qt, QTimer, QUrl, QBuffer, QIODevice, QRectF, QSignalBlocker
from PySide6.QtGui import QColor, QPainter
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLineEdit,
                               QStackedWidget, QListWidget, QSizePolicy,
                               QMessageBox, QApplication, QComboBox, QProgressBar,
                               QDialog, QDialogButtonBox, QFormLayout, QInputDialog)
from design import panel, label, button, row, Choice, Check, Percent
from reading455 import ReadingBrowser
from themes454 import is_dark
from twilight import Landscape, icon, IRIS
from examples352 import STATES, learning_state, lines
from word_forms import forms
import difficult415 as difficult
import review354 as review
import rounds413 as rounds
import sentences


class Week(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedHeight(84)
        self.values = [0]*7

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        width = self.width()/7
        peak = max(1, max(self.values))
        dark = is_dark(self)
        for i, n in enumerate(self.values):
            x = width*i
            h = 4+37*n/peak
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(('#363b58' if dark else '#efeffa') if not n else IRIS if i==6 else '#b2acef'))
            p.drawRoundedRect(QRectF(x+width/2-6,60-h,12,h),4,4)
            p.setPen(QColor('#c6cbe0' if dark else '#777898'))
            day = date.today()-timedelta(days=6-i)
            p.drawText(QRectF(x,63,width,18),Qt.AlignCenter,'今' if i==6 else '一二三四五六日'[day.weekday()])
            if n:
                p.drawText(QRectF(x,41-h,width,18),Qt.AlignCenter,str(n))
        p.end()


def flexible(widget):
    widget.setMinimumWidth(0)
    widget.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
    return widget


def paragraph(text, color='#242847', size=15, bold=False):
    safe = escape(text or '').replace('\n','<br>')
    return (f'<p style="margin:5px 0;color:{color};font-size:{size}px;'
            f'font-weight:{600 if bold else 400}">{safe}</p>' if safe else '')


class ReviewPage(QWidget):
    # Left to right on screen. Values are the original grades stored in reviews354.
    RATING_KEYS = {Qt.Key_1:3, Qt.Key_2:2, Qt.Key_3:1, Qt.Key_4:0}

    def __init__(self, host):
        super().__init__()
        self.host = host
        host.playlist_dialog = None
        self.db = self.card = None
        self.focus_group = None
        self.difficult_practice = None
        self.difficult_words = {}
        self.selected_id = None
        self.tokenizer = None
        self.rows = self.ids = []
        self.mode = review.STUDY
        self.question = None
        self.mixed_choice = None
        self.round_state = None
        self.completed = 0
        self.setFocusPolicy(Qt.StrongFocus)
        self.due_count = 0
        self.badges = {name:icon('save',color) for name,color in (
            ('已收藏','#d49b1b'),('学习中','#568ad2'),('待加强','#d65468'),('已掌握','#259870'))}
        self.end = self.pending = None
        self.archived = self.pause_pending = self.finished_clip = False
        self.buffer = QBuffer(self)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        layout.setSpacing(12)
        self.sidebar(layout)
        self.center(layout)
        self.details(layout)
        self.timer = QTimer(self)
        self.timer.setInterval(15000)
        self.timer.timeout.connect(self.check_due)
        self.search.textChanged.connect(self.filter_rows)
        self.list.currentRowChanged.connect(self.select)
        self.occurrence.currentIndexChanged.connect(self.choose_example)
        self.player = QMediaPlayer(self)
        self.sound = QAudioOutput(self)
        self.player.setAudioOutput(self.sound)
        self.player.setVideoOutput(self.video)
        self.player.positionChanged.connect(self.check_end)
        self.player.mediaStatusChanged.connect(self.ready)
        self.player.hasVideoChanged.connect(self.video_changed)
        self.player.playbackStateChanged.connect(self.play_state)
        self.player.errorOccurred.connect(self.clip_error)

    def sidebar(self, layout):
        box, v = panel(14,6)
        box.setFixedWidth(194)
        layout.addWidget(box)
        v.addWidget(label('收藏与复习','title'))
        self.filters = []
        for i,name in enumerate(review.FILTERS):
            b = button('',lambda _,j=i:self.choose_mode(j),'navTab',
                       ('save','notes','wave','archive','focus','shelf','play','notes')[i])
            b.setCheckable(True)
            b.setAccessibleName(name)
            b.setStyleSheet('text-align:left;padding:7px 7px')
            count = label('','muted')
            count.setAlignment(Qt.AlignRight|Qt.AlignVCenter)
            count.setAttribute(Qt.WA_TransparentForMouseEvents)
            counts = QHBoxLayout(b)
            counts.setContentsMargins(0,0,8,0)
            counts.addStretch()
            counts.addWidget(count)
            b.setText('  '+name)
            self.filters.append((b,count))
            if i==review.STUDY:
                b.setToolTip('全部到期卡片，包含因每日新词额度暂缓的卡片。可练数量见本轮进度。')
                v.insertWidget(1,b)
            else:
                v.addWidget(b)
        v.addStretch()
        self.learned = label('','muted')
        self.summary = label('','head')
        self.days = label('','muted')
        self.chart = Week()
        self.week = label('','hint')
        for item in (self.learned,self.summary,self.days,self.chart,self.week):
            v.addWidget(item)
        self.chart.setToolTip('最近七天的评分次数，重复练习计入次数')

    def center(self, layout):
        middle = QVBoxLayout()
        middle.setSpacing(10)
        layout.addLayout(middle, 6)
        box, v = panel(12,7)
        middle.addWidget(box, 5)
        self.stage = QStackedWidget()
        self.stage.setMinimumHeight(122)
        self.cover = Landscape(wide=True)
        image = QVBoxLayout(self.cover)
        image.setContentsMargins(20,14,20,16)
        image.addStretch()
        self.cover_title = label('收藏回听','heroTitle')
        self.cover_title.setWordWrap(True)
        self.cover_title.setMaximumHeight(88)
        image.addWidget(self.cover_title)
        self.cover_hint = label('空格  ·  播放或暂停','white')
        image.addWidget(self.cover_hint)
        self.video = QVideoWidget()
        self.video.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Ignored)
        self.stage.addWidget(self.cover)
        self.stage.addWidget(self.video)
        v.addWidget(self.stage,1)
        self.source = flexible(label('','muted'))
        v.addWidget(self.source)
        self.original = button('回看原片',lambda:self.replay(False),'go','play')
        self.audio = button('听存档',lambda:self.replay(True))
        self.toggle = button('播放',self.toggle_clip)
        self.toggle.setToolTip('空格键暂停或继续')
        self.stop_button = button('停止',self.stop)
        self.undo_button = button('撤销评分',self.undo_grade,'ghost')
        self.undo_button.setMaximumWidth(108)
        self.undo_button.setToolTip('撤销本页最近一次评分，回到上一题重新作答  ·  Ctrl+Z')
        self.clear_undo()
        row(v,self.original,self.audio,self.toggle,self.stop_button,self.undo_button)
        self.study_box, study = panel(14,6)
        middle.addWidget(self.study_box, 4)
        self.question_type = Choice()
        self.question_type.addItems(review.QUESTION_TYPES)
        self.question_type.setAccessibleName('学习题型')
        self.question_type.setToolTip('切换题型会重新隐藏答案，不改变这张卡的复习进度')
        self.question_type.currentIndexChanged.connect(self.change_question_type)
        self.kind = label('','tag')
        self.progress_text = label('','muted')
        row(study,label('题型','muted'),self.question_type,self.kind,None,self.progress_text,gap=6)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(5)
        study.addWidget(self.progress)
        self.round_counts = label('','muted')
        self.round_settings = button('分轮设置',self.open_round_settings,'ghost')
        self.next_round = button('下一轮',lambda:self.change_round(next_round=True),'go')
        self.next_round.hide()
        row(study,self.round_counts,None,self.round_settings,self.next_round,gap=6)
        self.prompt = ReadingBrowser()
        self.prompt.setStyleSheet('QTextBrowser{background:transparent;border:none}')
        self.prompt.setMinimumHeight(56)
        self.prompt.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Ignored)
        study.addWidget(self.prompt,1)
        self.study_hint = label('','muted')
        self.study_hint.setAlignment(Qt.AlignCenter)
        self.study_hint.setWordWrap(True)
        study.addWidget(self.study_hint)
        self.catalog, v = panel(14,8)
        # Start in study mode. The unfiltered catalog would otherwise reserve
        # space for mutually exclusive controls on every page at startup.
        self.catalog.hide()
        middle.addWidget(self.catalog, 4)
        self.heading = label('','head')
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText('搜日语、读音、原形或中文')
        self.search.addAction(icon('search'),QLineEdit.LeadingPosition)
        self.words_only = Check('只练单词')
        self.words_only.setToolTip('只看已到期的单词和表达，按日语词面回忆意思')
        self.words_only.toggled.connect(self.filter_rows)
        self.difficult_only = Check('只看常忘词')
        self.difficult_only.setToolTip('同一原形最近 5 次评分中至少 2 次低分，且最近 2 次仍有低分')
        self.difficult_only.toggled.connect(self.filter_rows)
        self.back_to_book = button('返回生词本',lambda:self.choose_mode(1),'ghost')
        self.back_to_book.setToolTip('返回后不能再撤销本次评分')
        self.listen_retry = button('听懂再练', lambda: self.host.open_listening(True))
        self.listen_retry.setToolTip('集中回听各期最近听懂低分和手动标难的句子')
        self.playlist_button = button('原声列表', self.open_playlist)
        self.playlist_button.setToolTip('加入当前收藏或筛选结果，按节目连续回听')
        row(v,self.heading,self.search,self.words_only,self.difficult_only,self.back_to_book,
            self.listen_retry,self.playlist_button).setStretch(1,1)
        self.list = QListWidget()
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setTextElideMode(Qt.ElideRight)
        self.list.itemDoubleClicked.connect(lambda _:self.replay(self.mode==3))
        v.addWidget(self.list,1)
        self.empty = label('','muted')
        self.empty.setWordWrap(True)
        self.empty.setAlignment(Qt.AlignCenter)
        v.addWidget(self.empty,1)

    def details(self, layout):
        self.details_box, v = panel(16,9)
        layout.addWidget(self.details_box, 5)
        self.state = label('','tag')
        self.next_due = flexible(label('','muted'))
        self.next_due.setAlignment(Qt.AlignRight|Qt.AlignVCenter)
        row(v,self.state,self.next_due).setStretch(1,1)
        self.hard_button = button('标为难句',lambda:self.edit_sentence(True),'ghost')
        self.memo_button = button('我的笔记',lambda:self.edit_sentence(False),'ghost')
        row(v,self.hard_button,self.memo_button,None)
        self.occurrence = Choice()
        self.occurrence.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.occurrence.setMinimumContentsLength(8)
        self.occurrence.setToolTip('切换同一词条下的收藏例句，每句独立复习')
        self.occurrence.setAccessibleName('选择同词例句')
        self.random_example = button('随机换例',self.choose_random,'ghost')
        self.random_example.setToolTip('换到另一个匹配的收藏例句，不改变复习进度')
        row(v,self.occurrence,self.random_example).setStretch(0,1)
        self.answer = ReadingBrowser()
        self.answer.setStyleSheet('QTextBrowser{background:white;border:none;padding:0}')
        self.answer.setOpenLinks(False)
        self.answer.anchorClicked.connect(self.open_line)
        v.addWidget(self.answer,1)
        self.reveal = button('',self.show_answer)
        self.reveal.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Expanding)
        self.reveal.setStyleSheet('''
            QPushButton {background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #fbfaff,stop:1 #f2f4ff);
                         color:#59558c;border:1px solid #e4e4f8;border-radius:14px;font-size:15px;padding:8px}
            QPushButton:hover, QPushButton:focus {background:#f0efff;color:#5046b8;border-color:#a79ded}
            QPushButton:pressed {background:#f0efff}
        ''')
        prompt = QVBoxLayout(self.reveal)
        prompt.setSpacing(10)
        prompt.addStretch()
        self.reveal_title = label('','head')
        keycap = label('Enter  ↵','keycap')
        for hint in (label('✦','spark'), self.reveal_title, keycap):
            hint.setAttribute(Qt.WA_TransparentForMouseEvents)
            prompt.addWidget(hint,0,Qt.AlignCenter)
        prompt.addStretch()
        v.addWidget(self.reveal,1)
        self.examples = button('查真实例句',self.find_examples,'ghost')
        self.practice_button = button('练这一句',self.practice_current,'go')
        self.practice_button.setToolTip('单独复练这张收藏卡，评分会更新这张卡的原有排期')
        self.enqueue = button('加入今日复习',self.add_today,'ghost')
        self.delete = button('移除',self.remove,'ghost')
        row(v,self.practice_button,self.examples,self.enqueue,None,self.delete,gap=3)
        self.assess = label('本句记得怎么样？','head')
        v.addWidget(self.assess)
        self.grades = [None]*len(review.GRADES)
        grid = QHBoxLayout()
        grid.setSpacing(5)
        v.addLayout(grid)
        colors = (('#ffeaeb','#ab384a'), ('#fff1d8','#966319'),
                  ('#eaeaff','#4941bc'), ('#def5ed','#137354'))
        for number,i in enumerate(self.RATING_KEYS.values(),1):
            bg,color = colors[i]
            column = QVBoxLayout()
            grid.addLayout(column,1)
            b = button(f'{number}  {review.GRADES[i]}',lambda _,j=i:self.grade(j))
            b.setToolTip(f'按 {number} 评分，支持主键盘和数字小键盘')
            b.setStyleSheet(f'QPushButton:enabled{{background:{bg};color:{color};padding:8px 3px;font-weight:600}}'
                            f'QPushButton:hover{{border:1px solid {color}}} QPushButton:disabled{{padding:8px 3px}}')
            delay = label('','hint')
            delay.setAlignment(Qt.AlignCenter)
            column.addWidget(b)
            column.addWidget(delay)
            self.grades[i] = (b,delay)

    def enter(self, review_card=None):
        self.focus_group = None
        self.difficult_practice = None
        # Opening a single statistic should not prepare or modify a study round.
        self.mode = review.STUDY if review_card is None else 0
        self.search.clear()
        if self.db is None:
            self.db = self.host.connect_cards()
        self.sound.setVolume(self.host.vol.value()/100)
        self.sound.setMuted(self.host.audio.isMuted())
        # One program may have several audio variants. Count identical learned lines once.
        active = self.host.lesson_dir
        learned = 0
        seen = False
        self.titles = {}
        self.lessons = {}

        @lru_cache(maxsize=3)
        def transcript(lesson):
            return lines(self.lessons[lesson])

        self.transcript = transcript
        for group in self.host.shelf.entries:
            marks = set()
            for entry in group.get('variants',[group]):
                self.titles[entry['folder'].name] = group['title']
                self.lessons[entry['folder'].name] = entry
                if entry['folder']==active:
                    seen = True
                    marks.update(self.host.saved_marks)
                else:
                    marks.update(entry.get('learned',[]))
            learned += len(marks)
        if active and not seen:
            learned += len(self.host.saved_marks)
            self.titles[active.name] = self.host.program_name.text()
        if active:
            self.lessons[active.name] = dict(self.host.info,folder=active)
        self.learned.setText(f'已学台词  {learned} 句')
        self.refresh(self.selected_id if review_card is None else review_card)
        self.timer.start()
        self.setFocus()

    def leave(self, *, switching=False):
        self.timer.stop()
        self.stop()
        dialog = self.host.playlist_dialog
        if dialog is not None:
            if not switching:
                dialog.reset()
            elif not dialog.background:
                dialog.reject()
        self.clear_undo()
        if self.db is not None:
            self.db.close()
            self.db = None
        self.card = None
        # A restored backup may replace the collection before the next enter().
        self.round_state = None

    def refresh(self, preferred=None):
        self.rows = review.entries(self.db)
        self.groups = review.groups(self.rows)
        self.difficult_words = difficult.select(self.db,self.rows)
        self.difficult_only.setText(f'只看常忘词 {len(self.difficult_words)}')
        self.by_id = {r['id']:r for r in self.rows}
        now = int(time.time())
        self.due_count = sum(r['due']<=now for r in self.rows)
        self.words_only.setText(f"只练单词 {sum(bool(r['word']) and r['due']<=now for r in self.rows)}")
        self.future = min((r['due'] for r in self.rows if r['due']>now),default=None)
        self.hard_ids = review.hard_cards(self.db)
        counts = (len(self.rows),len(self.groups),sum(not r['word'] for r in self.rows),
                  self.due_count,sum(bool(r['due']) and not r['days'] for r in self.rows),
                  sum(r['days']>=8 for r in self.rows),self.due_count,len(self.hard_ids))
        for (_,count),n in zip(self.filters,counts):
            count.setText(str(n))
        self.today = date.today()
        week,streak,total = review.stats(self.db,self.today)
        self.summary.setText(f'今日评分  {week[-1]} 次')
        summary = f'连续评分 {streak} 天 · 累计 {total} 次'
        self.days.setToolTip(summary)
        self.days.setAccessibleName(summary)
        self.days.setText(summary if self.days.fontMetrics().horizontalAdvance(summary)<=164
                          else f'连评 {streak} 天 · 共 {total} 次')
        self.week.setText(f'近 7 天评分  ·  {sum(week)} 次')
        self.chart.values = week
        self.chart.update()
        self.filter_rows(preferred=preferred)
        if self.undo_receipt and not review.can_undo(self.db,self.undo_receipt):
            self.clear_undo()

    def check_due(self):
        if self.db is None or self.host.archiving:
            return
        if self.today!=date.today() or (self.future and self.future<=time.time()):
            if (self.player.isPlaying() or self.pending is not None or QApplication.activeModalWidget()
                    or self.player.playbackState()==QMediaPlayer.PausedState and not self.finished_clip):
                return
            try:
                current,question = self.selected_id,self.question
                revealed = self.answer.isVisible()
                self.refresh(current)
                if (revealed and current is not None and self.selected_id==current
                        and self.question==question and self.reveal.isVisible()):
                    self.show_answer()
            except (sqlite3.Error,ValueError):
                if self.mode==review.STUDY:
                    self.round_error()
                self.host.status.setText('复习记录暂不可用，请重新进入收藏页')

    def practice_current(self):
        if self.mode!=1 or self.db is None or not self.card or difficult.key(self.card) not in self.difficult_words:
            return
        self.practice_group('常忘词复练',{self.selected_id},difficult_id=self.selected_id)
        self.setFocus()
        self.host.status.setText('回车揭晓，按 1–4 为这张原卡评分')

    def practice_group(self, title, ids, *, difficult_id=None):
        self.clear_undo()
        self.difficult_practice = difficult_id
        self.focus_group = (title,ids)
        self.mode = 0
        if self.search.text():
            self.search.clear()  # textChanged rebuilds the list in the new scope.
        else:
            self.filter_rows()

    def choose_mode(self, mode):
        preferred = self.difficult_practice if mode==1 else None
        self.difficult_practice = None
        if self.mode!=mode or self.focus_group:
            self.clear_undo()
        self.focus_group = None
        if mode==review.STUDY and self.mode==mode:
            self.filters[mode][0].setChecked(True)
            return
        self.mode = mode
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self.filter_rows(preferred=preferred)
        if mode==review.STUDY:
            self.setFocus()
            self.host.status.setText(self.study_shortcuts())
        elif mode==review.HARD:
            self.host.status.setText('手动标难会一直保留，最近低分整句在记住后自动移出。可从首页自测。')
        elif mode==1:
            self.host.status.setText('生词本  ·  直接查看释义和例句，切换到「学习」进行自测')
        else:
            self.host.status.setText('双击回听  ·  空格播放或暂停  ·  1–4 评分')

    def study_shortcuts(self):
        if self.round_state is None or not self.ids:
            return self.study_hint.text()
        if self.question and self.question.kind==review.LISTENING:
            return '空格播放或暂停存档  ·  回车揭晓  ·  1–4 评分'
        if self.question_type.currentIndex():
            return '回车揭晓  ·  揭晓后可按 1–4 评分，有原声时按空格回听'
        return '回车揭晓  ·  1–4 评分  ·  空格播放或暂停'

    def change_question_type(self, index):
        if self.mode!=review.STUDY or self.db is None or self.round_state is None:
            return
        # Redraw only the current card. Changing direction never reorders the queue.
        self.stop()
        try:
            if self.card is None:
                self.round_state = rounds.remember(self.db,self.round_state,index,undo=self.undo_receipt)
            self.display()
        except (sqlite3.Error,ValueError):
            self.round_error()
            return
        self.setFocus()
        self.host.status.setText(self.study_shortcuts())

    def open_round_settings(self):
        state = self.round_state
        if self.mode!=review.STUDY or self.db is None or state is None:
            return
        self.stop()
        dialog = QDialog(self)
        dialog.setWindowTitle('分轮设置')
        layout = QVBoxLayout(dialog)
        form = QFormLayout()
        layout.addLayout(form)
        daily = Percent()
        daily.setObjectName('daily_new')
        daily.setRange(0,999)
        daily.setSpecialValueText('暂停新词')
        daily.setValue(state.daily)
        size = Percent()
        size.setObjectName('round_size')
        size.setRange(1,999)
        size.setValue(state.size)
        form.addRow('每日新词',daily)
        form.addRow('每轮题数',size)
        layout.addWidget(label(f'今日已学 {state.learned} 个新词，同一原形只占一个名额。','muted'))
        layout.addWidget(label('每日新词设为 0 可暂停新词。本轮已评进度保留。','muted'))
        buttons = QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText('确定')
        buttons.button(QDialogButtonBox.Cancel).setText('取消')
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec()==QDialog.Accepted and state is self.round_state:
            self.change_round(daily=daily.value(),size=size.value())
        dialog.deleteLater()
        self.setFocus()

    def change_round(self, **changes):
        if self.mode!=review.STUDY or self.db is None or self.round_state is None:
            return
        if not changes.get('next_round') and all(k not in changes or getattr(self.round_state,k)==changes[k]
                                                for k in ('daily','size')):
            return
        self.clear_undo()
        self.study_card(int(time.time()),expected=self.round_state,**changes)
        if self.round_state is not None:
            self.setFocus()
            self.host.status.setText(self.study_shortcuts() if changes.get('next_round') else '设置已生效，保留本轮已评进度')

    def round_error(self):
        # No stale answer or enabled grade buttons after a concurrent edit or I/O error.
        self.stop()
        self.clear_undo()
        self.round_state = self.card = self.selected_id = self.mixed_choice = None
        self.ids = []
        self.completed = 0
        self.progress.reset()
        self.progress_text.clear()
        self.round_counts.clear()
        self.question_type.setEnabled(False)
        self.round_settings.setEnabled(False)
        self.next_round.hide()
        self.display()
        self.host.status.setText(self.study_hint.text())

    def study_card(self, now, **changes):
        try:
            state = rounds.prepare(self.db,now,undo=self.undo_receipt,**changes)
        except (sqlite3.Error,ValueError):
            self.round_error()
            return
        self.question_type.setEnabled(True)
        self.round_settings.setEnabled(True)
        # The first grade makes the direction resumable. Within this window the
        # current selection survives a trip to another page, even before grading.
        if self.round_state is None and state.completed:
            with QSignalBlocker(self.question_type):
                self.question_type.setCurrentIndex(state.kind)
            self.mixed_choice = (state.ids[0],state.mixed) if state.mixed and state.ids else None
        self.round_state = state
        self.ids = list(state.ids)
        self.completed = state.completed
        self.progress_text.setText(f'本轮已学 {self.completed}   ·   剩余 {len(self.ids)}')
        self.progress.setRange(0,max(1,self.completed+len(self.ids)))
        self.progress.setValue(self.completed)
        self.round_counts.setText(f'新学 {state.new}   ·   到期 {state.due}   ·   短时重练 {state.retry}')
        self.round_counts.setToolTip(f'每轮 {state.size} 题   ·   今日新词 {state.learned}/{state.daily} 个')
        self.next_round.setVisible(state.full and state.waiting>0)
        if self.ids:
            self.load_card(self.ids[0])
        else:
            self.stop()
            self.mixed_choice = None
            self.selected_id = self.card = None
            self.display()

    def study_question(self, r):
        selected = self.question_type.currentIndex()
        tokenizer = self.tokenizer or self.host.tokenizer
        if selected!=review.MIXED:
            return review.question(r,selected,tokenizer)
        # A due-time refresh can redraw even a revealed question. Keep its direction
        # while the same card and fields are still available, without retaining audio.
        if self.mixed_choice and self.mixed_choice[0]==r['id']:
            previous = review.question(r,self.mixed_choice[1],tokenizer)
            if previous.kind:
                return previous
        candidates = review.available_kinds(r,tokenizer)
        if not candidates:
            self.mixed_choice = None
            return review.Question(0,'','没有适用的专项题型')
        self.mixed_choice = (r['id'],choice(candidates))
        return review.question(r,self.mixed_choice[1],tokenizer)

    def study_prompt(self, r):
        state = self.round_state
        if state is None:
            kind,title = '学习','轮次暂不可用'
            hint = '请重新进入收藏页，若仍无法读取，可在「我的」中恢复备份'
        elif not r:
            kind = '学习完成' if self.completed else '学习'
            title = '本轮已完成' if self.completed else '暂无到期卡片'
            if state.full and state.waiting:
                hint = f'还有 {state.waiting} 题可练，点击「下一轮」继续'
            elif state.blocked:
                title = '今日新词额度已用完' if state.daily else '已暂停新词'
                hint = f'暂缓 {state.blocked} 个新词，可在「分轮设置」调整'
            else:
                hint = '在精听室收藏单词或句子后，就可以开始学习'
            if state.future and not state.waiting:
                when = '下次复习  '+review.when(state.future,time.time())
                if state.short:
                    when += '（短时重练）'
                hint = hint+'  ·  '+when if state.blocked else when
        else:
            category = {'new':'新学','due':'到期','retry':'短时重练'}[state.current]
            kind = ('单词' if r['word'] else '句子') + '  ·  ' + category
            self.question = self.study_question(r)
            selected = self.question_type.currentIndex()
            mixed = self.question.kind if selected==review.MIXED else 0
            self.round_state = rounds.remember(self.db,state,selected,mixed,undo=self.undo_receipt)
            if self.question.kind:
                title,hint = self.question.prompt,self.question.hint
            elif self.question_type.currentIndex():
                # Text exercises hide the recording until reveal, even on fallback.
                title = r['word'] or r['line'] or '暂无可用文字'
                hint = self.question.hint+'  ·  本卡用默认练习'
            elif r['word']:
                title,hint = r['word'],'先回想这个词的读音和意思'
            elif self.has_audio:
                title,hint = '听一句原声','按空格听存档，试着回忆原句和意思'
            else:
                title,hint = r['line'],'试着回忆这句话的意思'
        self.kind.setText(kind)
        self.study_hint.setText(hint)
        size = 32 if len(title)<12 else 21
        self.prompt.setHtml(f'<p align="center" style="margin-top:8px;font-size:{size}px;'
                            f'font-weight:600;color:#282547">{escape(title)}</p>')
        self.prompt.verticalScrollBar().setValue(0)

    def can_queue(self):
        return self.mode in (0,2,review.HARD) and not self.focus_group

    def open_playlist(self):
        from playlist_ui import PlaylistDialog
        w = self.host
        if (not self.can_queue() or self.db is None or w.current_page()!='review'
                or w.retired or w.archiving or w.listening_dialog is not None):
            return
        self.stop()
        if w.playlist_dialog is None:
            w.playlist_dialog = PlaylistDialog(w)
            w.playlist_bar.bind(w.playlist_dialog)
            w.audio.volumeChanged.connect(w.playlist_dialog.clip.sound.setVolume)
            w.audio.mutedChanged.connect(w.playlist_dialog.clip.sound.setMuted)
            player = w.playlist_dialog.player
            player.playbackStateChanged.connect(w.today.play_state)
            player.mediaStatusChanged.connect(w.today.play_state)
        w.playlist_dialog.present(tuple(self.ids), self.selected_id)

    def filter_rows(self, *_, preferred=None):
        if self.db is None:
            return
        self.difficult_only.setVisible(self.mode==1)
        self.listen_retry.setVisible(self.mode==review.HARD)
        self.playlist_button.setVisible(self.can_queue())
        self.back_to_book.setVisible(self.difficult_practice is not None)
        self.search.setVisible(self.difficult_practice is None)
        only_difficult = self.mode==1 and self.difficult_only.isChecked()
        self.words_only.setVisible(self.mode==3)
        only_words = self.mode==3 and self.words_only.isChecked()
        for i,(btn,count) in enumerate(self.filters):
            btn.setChecked(i==self.mode and not self.focus_group)
        self.stop()
        self.list.blockSignals(True)
        self.list.clear()
        self.scenes = {}
        studying = self.mode==review.STUDY
        self.catalog.setVisible(not studying)
        self.study_box.setVisible(studying)
        if studying:
            self.list.blockSignals(False)
            self.study_card(int(time.time()))
            return
        self.ids = []
        index = 0
        preferred_row = self.by_id.get(preferred)
        now = int(time.time())
        rows = self.rows if not self.focus_group else [r for r in self.rows if r["id"] in self.focus_group[1]]
        if self.mode==review.HARD:
            rows = [r for r in rows if r['id'] in self.hard_ids]
        # Apply search before grouping so the count, dropdown and random choice agree.
        query = self.search.text()
        if self.mode in (0,1) and not self.focus_group:
            if query:
                rows = list(review.matches(rows,0,query,now))
            if only_difficult:
                matches = review.groups(r for r in rows if difficult.key(r) in self.difficult_words)
                self.scenes = {key:matches[key] for key in self.difficult_words if key in matches}
            else:
                self.scenes = review.groups(rows) if query else self.groups
            if self.mode==1:
                rows = (self.book_choice(key,group,preferred_row) for key,group in self.scenes.items())
        else:
            rows = review.matches(rows,self.mode,query,now,only_words)
        for i,r in enumerate(rows):
            if r['id']==preferred:
                index = i
            self.ids.append(r['id'])
            self.list.addItem('')
            if self.mode==1:
                self.book_item(i,r)
                continue
            if only_words:
                text = f"{i+1:02d}    {r['word']}"
            elif self.mode==3 or self.focus_group:
                text = f'听力练习  {i+1:02d}' if r['lesson']!='manual' else f'文字练习  {i+1:02d}'
            else:
                text = '词   '+r['word'] if r['word'] else '句   '+r['line']
                if r['word'] and r['lesson']!='manual':
                    text += '    ·    '+r['line']
            item = self.list.item(i)
            item.setText(text.replace('\n',' '))
            if self.mode!=3 and not self.focus_group:
                state = learning_state(r['days'],r['due'])
                item.setIcon(self.badges[state])
            item.setToolTip(text)
        self.list.blockSignals(False)
        title = self.focus_group[0] if self.focus_group else review.FILTERS[self.mode]
        self.heading.setText(f'{title}  {len(self.ids)}')
        self.list.setVisible(bool(self.ids))
        self.empty.setVisible(not self.ids)
        if self.ids:
            self.list.setCurrentRow(index)
        else:
            text = '没有匹配的收藏' if self.search.text().strip() else '暂时没有这一类卡片'
            if self.difficult_practice is not None:
                text = '本句复练已结束。'
                text += f'还有 {len(self.difficult_words)} 个常忘词。' if self.difficult_words else '暂无常忘词。'
                if self.undo_receipt:
                    text += '可撤销评分后重练，或返回生词本。'
            elif self.focus_group and not self.focus_group[1]:
                text = '本轮已完成，回首页查看今日小结'
            elif self.mode==review.HARD and not self.search.text().strip():
                text = '可在精听室选中单句或选段，点「标难」加入。\n自评低分句请点「听懂再练」。'
            elif not self.rows:
                text = '在精听室收藏单词或句子，回到这里复习。'
            elif only_difficult:
                text = '没有匹配的常忘词' if query.strip() else '暂无常忘词。'+self.difficult_only.toolTip()+'时会列在这里。'
            elif self.mode==3 and not self.search.text().strip():
                text = '当前没有到期单词' if only_words else '已完成当前复习'
                future = min((r['due'] for r in self.rows if r['due']>now
                              and (not only_words or r['word'])),default=None)
                if future:
                    text += '\n下次复习  '+review.when(future,now)
            self.empty.setText(text)
            self.selected_id = self.card = None
            self.display()

    def book_choice(self, key, group, preferred):
        if preferred in group:
            return preferred
        info = self.difficult_words.get(key)
        if info:
            for card in info.low_cards:
                if self.by_id.get(card) in group:
                    return self.by_id[card]
        return group[0]

    def book_item(self, index, r):
        count = len(self.scenes[review.key(r)])
        text = f"{r['base'] or r['word']}    ·    {count} 句"
        info = self.difficult_words.get(difficult.key(r))
        if info:
            text += f'    ·    低分 {info.lows}/{info.attempts}'
        if r['meaning']:
            text += '    ·    '+r['meaning']
        item = self.list.item(index)
        item.setText(text.replace('\n',' '))
        item.setToolTip(text)
        item.setIcon(self.badges[learning_state(r['days'],r['due'])])

    def program(self, r):
        if r['lesson']=='manual':
            return '手动讲解'
        return self.titles.get(r['lesson']) or Path(r['source'] or '').stem or '音频课程 '+r['lesson'][:8]

    def select(self, index):
        if index<0 or self.db is None:
            return
        self.load_card(self.ids[index])

    def load_card(self, card_id):
        self.stop()
        try:
            self.card = self.db.execute('SELECT * FROM cards WHERE id=?',(card_id,)).fetchone()
            if self.mode==review.STUDY and self.card is None:
                raise ValueError('当前题已移除')
            if self.mode==1 and self.card:
                index = self.list.currentRow()
                if self.ids[index]!=card_id:
                    self.ids[index] = card_id
                    self.book_item(index,self.card)
            self.selected_id = card_id
            self.display()
        except (OSError,sqlite3.Error,ValueError):
            if self.mode==review.STUDY:
                self.round_error()
                return
            self.host.status.setText('无法读取这张卡片，请重新进入收藏页')

    def choose_example(self, index):
        if index<0 or self.db is None or not self.card or self.focus_group:
            return
        other = self.occurrence.itemData(index)
        if not any(r['id']==other for r in self.scenes.get(review.key(self.card),())):
            return
        if self.mode==1:
            self.load_card(other)
        elif self.mode==0 and other in self.ids:
            self.list.setCurrentRow(self.ids.index(other))

    def choose_random(self):
        if self.mode!=1 or self.db is None or not self.card:
            return
        candidates = [i for i in range(self.occurrence.count()) if self.occurrence.itemData(i)!=self.selected_id]
        if candidates:
            self.occurrence.setCurrentIndex(choice(candidates))

    def display(self):
        r = self.card
        self.has_audio = bool(r and review.has_audio(r))
        studying = self.mode==review.STUDY
        self.details_box.setVisible(not studying or bool(r))
        self.question = None
        if studying:
            self.study_prompt(r)
        blind = bool(r and self.mode!=1 and (r['word'] or self.focus_group
                     or self.mode in (3,review.STUDY) or r['id']==self.undone_card))
        self.hard_button.hide()
        self.memo_button.hide()
        self.practice_button.hide()
        self.answer.clear()
        self.answer.setVisible(not blind)
        for action in (self.examples,self.enqueue,self.delete):
            action.setVisible(not blind and not studying)
        self.target = None
        self.random_example.hide()
        self.occurrence.hide()
        self.occurrence.blockSignals(True)
        self.occurrence.clear()
        self.occurrence.blockSignals(False)
        self.reveal.setVisible(blind)
        self.examples.setEnabled(False)
        self.delete.setEnabled(bool(r) and not blind)
        self.enqueue.setEnabled(False)
        self.assess.hide()
        self.enqueue.setText('加入学习')
        for btn,delay in self.grades:
            btn.setEnabled(False)
            btn.hide()
            delay.hide()
            delay.setText('')
        self.display_media(r,hidden=studying and self.question_type.currentIndex()!=0)
        if not r:
            self.state.setStyleSheet('')
            self.state.setText('学习卡片')
            self.next_due.clear()
            if not studying:
                self.answer.setPlainText('选中左侧的收藏，查看原句、释义和复习记录。')
            return
        state = learning_state(r['days'],r['due'])
        self.state.setText(state)
        self.state.setStyleSheet(f'background:{STATES[state]};color:#343451;padding:5px 10px;border-radius:6px')
        self.next_due.setText(review.when(r['due'],time.time()))
        if blind:
            target = '意思' if r['word'] else '原句和意思'
            if self.question and self.question.kind:
                target = ('','中文意思','日语答案','读音','整句中文','所填词形')[self.question.kind]
            elif studying and self.question_type.currentIndex():
                target = '参考答案'
            self.reveal_title.setText(f'点击空白处查看{target}')
            self.reveal.setAccessibleName(f'点击空白处或按回车查看{target}')
        else:
            self.show_answer()

    def display_media(self, r, *, hidden=False):
        studying = self.mode==review.STUDY
        self.source.clear()
        self.source.setToolTip('')
        self.cover_title.setToolTip('')
        self.source.setVisible(not hidden and (not studying or bool(r)))
        listening = self.question and self.question.kind==review.LISTENING
        archive = self.has_audio and (not hidden or listening)
        original = bool(r and not hidden and (self.has_audio or r['source']))
        for btn,playable in ((self.original,original),(self.audio,archive),
                             (self.toggle,original or archive),(self.stop_button,original or archive)):
            btn.setVisible(not studying or playable)
            btn.setEnabled(playable)
        if not r:
            self.cover_title.setText('学习' if studying else '收藏回听')
            self.cover_hint.setText('絵星☆放送部')
            return
        if hidden:
            self.stage.setCurrentIndex(0)
            self.cover_title.setText(review.QUESTION_TYPES[self.question.kind])
            hint = '揭晓后可回听原声' if self.has_audio else '按回车查看答案'
            self.cover_hint.setText('空格  ·  播放或暂停存档' if listening else hint)
            return
        at = int(r['a'])
        source = self.program(r)
        if original:
            source = f'{at//60:02d}:{at%60:02d}   ·   '+source
        self.source.setText(source)
        self.source.setToolTip(source)
        listening_quiz = self.mode==3 and not self.words_only.isChecked() and original
        title = '听力练习' if listening_quiz else r['word'] or '收藏回听'
        if studying:
            title = '原声回听' if original else '文字卡片'
        self.cover_title.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        self.cover_title.setText(title)
        self.cover_title.setToolTip(title)
        self.cover_hint.setText('空格  ·  播放或暂停' if original else '此条没有关联音频')

    def show_answer(self):
        r = self.card
        if not r or self.db is None:
            return
        if r['id']==self.undone_card:
            self.undone_card = None
        if self.reveal.hasFocus():
            self.setFocus()
        self.reveal.hide()
        self.answer.show()
        for action in (self.examples,self.enqueue,self.delete):
            action.setVisible(self.mode!=review.STUDY)
        if self.mode==review.STUDY:
            if self.question_type.currentIndex():
                self.display_media(r)
            mixed = self.question_type.currentIndex()==review.MIXED
            prefix = review.QUESTION_TYPES[self.question.kind]+'  ·  ' if mixed else ''
            self.study_hint.setText(prefix+'对照答案，按 1–4 评价回忆情况')
        self.delete.setEnabled(self.mode!=review.STUDY)
        kind = self.question.kind if self.question else 0
        assessment = '这个词记得怎么样？' if r['word'] else '本句记得怎么样？'
        self.assess.setText('这句听懂了吗？' if kind==review.LISTENING else assessment)
        self.assess.setVisible(self.mode!=1)
        self.examples.setEnabled(self.mode!=review.STUDY)
        self.enqueue.setEnabled(self.mode!=review.STUDY and r['due']>time.time())
        self.enqueue.setText('加入学习' if self.enqueue.isEnabled() else '已在学习队列')
        self.enqueue.setToolTip('提前加入「学习」和「今日复习」，保留原间隔')
        for grade,(b,delay) in enumerate(self.grades):
            if self.mode==1:
                continue
            b.show()
            delay.show()
            b.setEnabled(True)
            delay.setText(review.delay_text(*review.schedule(r['days'],grade)))
        group = self.scenes.get(review.key(r),[])
        if len(group)>1:
            self.occurrence.blockSignals(True)
            self.occurrence.clear()
            for i,example in enumerate(group,1):
                title = self.program(example)
                self.occurrence.addItem(f"例句 {i}/{len(group)}   ·   {title}   {example['line']}",example['id'])
            self.occurrence.setCurrentIndex(self.occurrence.findData(r['id']))
            self.occurrence.blockSignals(False)
            self.occurrence.show()
            self.random_example.setVisible(self.mode==1)
        def heading(title):
            return paragraph(title,IRIS,13,True)
        body = ''
        if kind==1:
            body += heading('中文释义' if r['word'] else '中文译文')
            body += paragraph(r['meaning'] if r['word'] else r['zh'],size=23,bold=True)
        elif kind==2:
            body += heading('日语词形' if r['word'] else '日语原句')
        elif kind==3:
            body += heading('读音')+paragraph(r['kana'],size=23,bold=True)
        elif kind==review.LISTENING:
            body += heading('整句中文')+paragraph(review.listening_answer(r),size=23,bold=True)
        elif kind==review.CLOZE:
            body += heading('所填词形')
        detail,pairs = self.inflection(r['base']) if r['word'] and r['base'] else ('',[])
        if r['word']:
            if self.mode==1:
                body += heading('原形' if r['base'] else '收藏词条')
                body += paragraph(r['base'] or r['word'],size=23,bold=True)
                body += paragraph('收藏词形  ·  '+r['word'],size=17,bold=True)
            else:
                body += paragraph(r['word'],size=17 if kind in (1,3,review.LISTENING) else 23,bold=True)
            details = (r['pos'],) if kind==3 else (r['kana'],r['pos'])
            body += paragraph('    '.join(x for x in details if x),'#6b718f',13)
            meaning = r['meaning']
            if not meaning:
                word = tuple(r[k] or '' for k in ('word','kana','base','pos','meaning'))
                hits,_ = self.host.definitions(word,word[2] or word[0])
                meaning = ('词典参考  ·  '+hits[0][2].splitlines()[0] if hits and hits[0][2]
                           else '暂无中文释义，可结合例句回忆。')
            if kind!=1:
                body += paragraph(meaning)
            if self.mode==1:
                tokenizer = self.tokenizer or self.host.tokenizer
                problem = self.difficult_words.get(difficult.key(r))
                if problem:
                    self.practice_button.show()
                    notes = difficult.detail(r,self.rows,tokenizer)
                    body += heading(f'常忘词  ·  最近 {problem.attempts} 次，低分 {problem.lows} 次')
                    body += paragraph('最近 2 次仍有「忘记了」或「有点难」','#6b718f',13)
                    body += heading('句中搭配')+paragraph(notes.phrase or '暂无可靠搭配')
                    body += heading('记忆提示')+paragraph(notes.hint)
                    body += heading('易混对照')+paragraph(notes.reason)
                    other = notes.other
                    if other is not None:
                        body += paragraph('  ·  '.join(other[k] for k in ('word','kana','meaning') if other[k]))
                        source = self.program(other)
                        if other['lesson']!='manual':
                            at = int(other['a'])
                            source += f'  ·  {at//60:02d}:{at%60:02d}'
                        line = other['line'] or ''
                        if line.strip():
                            start = max(0,min(line.find(other['word'])-24,len(line)-72))
                            excerpt = ('…' if start else '')+line[start:start+72]
                            if start+72<len(line):
                                excerpt += '…'
                            body += paragraph('对照原句  ·  '+source,'#6b718f',13)+paragraph(excerpt)
                        else:
                            body += paragraph(source,'#6b718f',13)
                else:
                    phrase = review.collocation(r,tokenizer)
                    if phrase:
                        body += heading('句中搭配')+paragraph(phrase)
                body += heading('收藏原句  ·  '+self.source.text())
            else:
                body += heading('收藏原句')
        body += paragraph(r['line'],size=17,bold=True)
        if kind!=review.LISTENING and (kind!=1 or r['word']):
            body += paragraph(r['zh'],'#555b80')
        note = '' if r['note']=='等待讲解…' else r['note']
        anchor,memo,hard = sentences.details(self.db,r['id'])
        if not r['word']:
            self.hard_button.setText('取消手动标难' if hard else '标为难句')
            self.hard_button.show()
            self.memo_button.show()
            if memo:
                body += heading('我的笔记')+paragraph(memo)
        if anchor and r['lesson'] in self.lessons:
            self.target = (self.lessons[r['lesson']],None)
            body += '<p><a href="range">到精听室定位整句 →</a></p>'
        elif r['lesson'] in self.lessons:
            try:
                track = self.transcript(r['lesson'])
                for i,(a,_,jp,_,saved) in enumerate(track):
                    if abs(a-r['a'])<.05 and jp==r['line']:
                        self.target = (self.lessons[r['lesson']],i)
                        note = note or saved
                        body += '<p><a style="color:#5752c6" href="lesson">到精听室查看原句 →</a></p>'
                        break
            except (OSError,ValueError,KeyError,TypeError):
                pass
        if note:
            body += heading('句子讲解')+paragraph(note)
        if r['word'] and r['base']:
            if self.mode!=1:
                body += heading('原形  ·  '+r['base'])
            if pairs:
                if self.mode==1:
                    body += heading('活用参考')
                body += paragraph(detail,'#717692',13)
                body += '<table width="100%" cellpadding="3" cellspacing="1">'
                for name,text in pairs:
                    body += ('<tr><td bgcolor="#f0effd"><span style="color:#655eb3;font-size:13px">'
                             +escape(name)+'</span></td><td bgcolor="#f7f7fe">'+escape(text)+'</td></tr>')
                body += '</table>'
        body += heading('复习记录')
        log = review.history(self.db,r['id'])
        if log:
            for at,grade,days in log:
                stamp = datetime.fromtimestamp(at).strftime('%m/%d %H:%M')
                body += paragraph(f'{stamp}    {review.GRADES[grade]}    ·    '+review.delay_text(days,review.HARD_RETRY if grade==1 else review.RETRY),
                                  '#666c8c',13)
        else:
            body += paragraph(f"原复习间隔 {r['days']} 天" if r['days'] else '尚无评分记录','#717692',13)
        self.answer.setHtml(body)
        self.answer.verticalScrollBar().setValue(0)

    def edit_sentence(self, toggle):
        if not self.card or self.card['word'] or self.reveal.isVisible():
            return
        card = self.selected_id
        try:
            memo = None
            if not toggle:
                memo,ok = QInputDialog.getMultiLineText(self,'整句笔记','保存在本机',sentences.details(self.db,card)[1])
                if not ok or card!=self.selected_id:
                    return
            with self.db:
                sentences.change(self.db,card,toggle=toggle,memo=memo)
            self.refresh(card)
            if self.selected_id==card and self.reveal.isVisible():
                self.show_answer()
            self.host.status.setText('已保存。最近一次低分的整句也会出现在难句本。')
        except (sqlite3.Error,ValueError):
            self.host.status.setText('难句保存失败，请检查收藏库')

    def open_line(self, url):
        if url.toString()=='range' and self.target is not None:
            entry,card = self.target[0],self.selected_id
            self.stop()
            self.host.open_entry(entry)
            if self.host.current_page()=='studio' and self.host.lesson_dir==entry['folder']:
                self.host.sentences.restore(card)
            return
        if url.toString()=='lesson' and self.target is not None:
            self.stop()
            self.host.open_entry(*self.target)

    def inflection(self, base):
        try:
            from sudachipy import Dictionary
            from sudachipy.errors import SudachiError
        except ImportError:
            return '',[]
        try:
            if self.tokenizer is None:
                self.tokenizer = self.host.tokenizer or Dictionary().tokenizer()
            for part in self.tokenizer.tokenize(base):
                if part.dictionary_form()==base:
                    return forms(base,part.part_of_speech())
        except (ImportError,OSError,RuntimeError,ValueError,SudachiError):
            pass
        return '',[]

    def find_examples(self):
        if self.host.downloading or self.host.analyzing:
            self.host.status.setText('请在下载或分析结束后查真实例句')
            return
        if self.card:
            r = self.card
            self.host.shelf.find_examples(r['base'] or r['word'] or r['line'])

    def clear_undo(self):
        self.undo_receipt = self.undo_filters = self.undone_card = None
        self.undo_button.setEnabled(False)
        self.undo_button.hide()

    def undo_grade(self):
        receipt = self.undo_receipt
        if (receipt is None or self.db is None or self.host.archiving or self.host.current_page()!='review'
                or QApplication.activeModalWidget() or QApplication.activePopupWidget()):
            return
        filters = self.undo_filters
        self.clear_undo()
        try:
            review.undo_grade(self.db,receipt)
        except (sqlite3.Error,ValueError):
            self.host.status.setText('无法撤销评分，请重新进入收藏页核对进度')
            return
        self.stop()
        for button,_ in self.grades:
            button.setEnabled(False)
        state = receipt.round_state
        if state is not None:
            with QSignalBlocker(self.question_type):
                self.question_type.setCurrentIndex(state.kind)
            self.mixed_choice = (receipt.card,state.mixed) if state.mixed else None
        else:
            # Restore the original search and self-test scope, even if grading
            # removed its last card. Re-answering a sentence also requires reveal.
            with QSignalBlocker(self.search),QSignalBlocker(self.words_only):
                self.search.setText(filters[0])
                self.words_only.setChecked(filters[1])
            if self.focus_group:
                self.focus_group[1].add(receipt.card)
            self.undone_card = receipt.card
        try:
            self.host.refresh_vocabulary()
            self.refresh(receipt.card)
            self.setFocus()
            if self.selected_id==receipt.card:
                self.host.status.setText('已撤销上次评分，揭晓后可重新评分')
            else:
                self.host.status.setText('已撤销上次评分，当前队列已更新')
        except (sqlite3.Error,ValueError):
            if state is not None:
                self.round_error()
            self.host.status.setText('已撤销评分，刷新失败，请重新进入收藏页')

    def grade(self, grade):
        if self.mode==1 or not self.card or self.db is None or not self.grades[grade][0].isEnabled():
            return
        studying = self.mode==review.STUDY
        following = None if studying else self.ids[(self.list.currentRow()+1)%len(self.ids)]
        try:
            delay,receipt = review.grade_with_undo(self.db,self.selected_id,grade,int(time.time()),
                                                   round_state=self.round_state if studying else None)
        except (sqlite3.Error,ValueError):
            self.clear_undo()
            if studying:
                self.round_error()
            self.host.status.setText('复习进度保存失败，请重新进入收藏页')
            return
        try:
            self.undo_receipt = receipt
            self.undo_filters = (self.search.text(),self.words_only.isChecked()) if not studying else None
            self.undo_button.setEnabled(True)
            self.undo_button.show()
            for button,_ in self.grades:
                button.setEnabled(False)
            self.mixed_choice = None
            self.host.today.activity.tick(reading=True)
            if self.focus_group:
                self.focus_group[1].discard(self.selected_id)
            self.host.refresh_vocabulary()
            self.refresh(following)
            if studying:
                self.setFocus()
            elif self.ids:
                self.list.setFocus()
            self.host.status.setText(f'{review.GRADES[grade]}    ·    下次复习间隔  {delay}')
        except (sqlite3.Error, ValueError):
            if studying:
                self.round_error()
            self.host.status.setText('评分已保存，刷新失败，请重新进入收藏页')

    def add_today(self):
        if not self.card or self.db is None:
            return
        try:
            with self.db:
                self.db.execute('UPDATE cards SET due=? WHERE id=?',(int(time.time()),self.selected_id))
            self.refresh(self.selected_id)
            self.host.status.setText('已加入学习队列，原复习间隔保留')
        except sqlite3.Error:
            self.host.status.setText('加入学习队列失败，请检查收藏库')

    def remove(self):
        card_id = self.selected_id
        if self.card is None or self.db is None:
            return
        if QMessageBox.question(self,'移除收藏','只移除当前例句及其存档音频？同词的其他例句会保留。',
                                QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:
            return
        try:
            review.remove_card(self.db,card_id)
            self.host.refresh_vocabulary()
            self.refresh()
        except (sqlite3.Error,ValueError):
            self.host.status.setText('移除失败，请检查收藏库')

    def toggle_clip(self):
        if not self.toggle.isEnabled():
            return
        if self.pending is not None:
            self.pause_pending = not self.pause_pending
        elif self.player.isPlaying():
            self.player.pause()
        elif self.finished_clip or self.player.mediaStatus()==QMediaPlayer.EndOfMedia:
            self.replay(self.archived)
        elif self.player.source().isEmpty():
            self.replay(self.mode in (3,review.STUDY) and self.audio.isEnabled())
        else:
            self.player.play()

    def play_state(self,*_):
        self.toggle.setText('暂停' if self.player.isPlaying() else '继续' if
                            self.player.playbackState()==QMediaPlayer.PausedState and not self.finished_clip
                            else '播放')

    def video_changed(self, video):
        # A queued notification from an earlier source must not uncover video.
        visible = (video and self.player.hasVideo() and not self.archived
                   and self.original.isEnabled() and self.player.source().isLocalFile())
        self.stage.setCurrentIndex(int(visible))

    def clip_error(self, *_):
        if not self.card or self.player.source().isEmpty() or self.player.error()==QMediaPlayer.NoError:
            return
        retry = self.audio.isEnabled() and not self.archived
        self.stop()
        self.host.status.setText('播放失败，可试试「听存档」' if retry else '播放失败，请检查音频或改用文字题')

    def stop(self,*_):
        self.end = self.pending = None
        self.player.stop()
        self.player.setSource(QUrl())
        self.buffer.close()
        self.buffer.setData(b'')
        self.stage.setCurrentIndex(0)
        self.pause_pending = self.finished_clip = False
        self.play_state()

    def replay(self, archive=False):
        button = self.audio if archive else self.original
        if not self.card or not button.isEnabled():
            return
        self.stop()
        r = self.card
        # A listening prompt can access only the stored clip, never the original path.
        path = None if archive or not r['source'] else Path(r['source'])
        self.archived = path is None or not path.is_file()
        if self.archived:
            if not self.audio.isEnabled():
                self.host.status.setText('未找到原片，也没有可用的存档音频')
                return
            self.pending = 0
            self.buffer.setData(r['sound'])
            self.buffer.open(QIODevice.ReadOnly)
            if not archive:
                self.host.status.setText('无本地原片，正在播放收藏时保存的音频')
            self.player.setSourceDevice(self.buffer,QUrl('review.wav'))
        else:
            self.pending = max(0,int(r['a']*1000)-220)
            self.end = int(r['b']*1000)+200
            self.player.setSource(QUrl.fromLocalFile(str(path.resolve())))

    def ready(self,status):
        button = self.audio if self.archived else self.original
        if (self.pending is not None and status==QMediaPlayer.LoadedMedia
                and self.player.mediaStatus()==status and button.isEnabled()):
            start,self.pending = self.pending,None
            self.player.setPosition(start)
            if not self.pause_pending:
                self.player.play()

    def check_end(self,ms):
        if self.end is not None and ms>=self.end:
            self.end = None
            self.finished_clip = True
            self.player.pause()
