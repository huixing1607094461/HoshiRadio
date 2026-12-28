"""Today's dashboard and activity sources for the desktop window."""
from datetime import date, timedelta
import sqlite3
import time

from PySide6.QtCore import Qt, QEvent, QTimer, QObject
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QScrollArea,
    QProgressBar, QDialog, QFormLayout, QSizePolicy, QMessageBox)
from PySide6.QtMultimedia import QMediaPlayer

from design import label, button, panel, row, Percent
from shelf import stamp
from twilight import Landscape
from today import Activity, cards, DEFAULTS, streak
from stats_ui import StudyStats

METRICS = ('有效时长','新学单词','复习卡片','精听句子','巩固难句')
UNITS = ('分钟','词','张','句','句')
COLORS = ('#6259ce','#31867c','#5285d3','#c46a90','#cb8135')


def duration(seconds):
    n = int(seconds)
    if n < 60:
        return f'{n} 秒'
    if n < 3600:
        return f'{n//60} 分钟'
    return f'{n//3600} 小时 {n//60%60} 分'


class ReadingEvents(QObject):
    def eventFilter(self,obj,event):
        if event.type() in (QEvent.MouseButtonPress,QEvent.Wheel,QEvent.KeyPress):
            self.parent().read()
        return False


class Today(QScrollArea):
    def __init__(self, host, home):
        super().__init__()
        self.host = host
        self.activity = Activity(home)
        self.restored = False
        self.goals = DEFAULTS
        self.entries = []
        self.players = (host.player,host.shelf.sample,host.collection.player)
        for player in self.players:
            player.playbackStateChanged.connect(self.play_state)
            player.mediaStatusChanged.connect(self.play_state)
        self.reading_events = ReadingEvents(self)
        self.readers = (host.shelf.text,host.lines,host.edit,host.notes,host.ocrline,host.passage.source,host.passage.output,host.passage.notes,
                        host.collection.answer,host.collection.prompt)
        for widget in self.readers:
            self.watch(widget)
        host.explain.clicked.connect(self.read)
        host.passage.action.clicked.connect(self.read)
        host.passage.explain.clicked.connect(self.read)
        host.collection.reveal.clicked.connect(self.read)
        self.setWidgetResizable(True)
        view = QWidget()
        self.setWidget(view)
        layout = QVBoxLayout(view)
        layout.setContentsMargins(16,10,16,12)
        layout.setSpacing(12)
        hero = Landscape(wide=True)
        hero.setFixedHeight(180)
        layout.addWidget(hero)
        box = QVBoxLayout(hero)
        box.setContentsMargins(30,20,24,20)
        self.kicker = label('','heroLabel')
        self.title = label('','heroTitle')
        self.title.setTextFormat(Qt.PlainText)
        self.title.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        self.caption = label('','white')
        for item in (self.kicker,self.title,self.caption):
            box.addWidget(item)
        box.addStretch()
        self.resume = button('',lambda:self.open_recent(),'hero','play')
        row(box,self.resume,button('导入节目',host.import_now,'hero','plus'),None)

        goals,body = panel(16,8)
        layout.addWidget(goals)
        self.settings = button('调整目标',self.configure,'ghost','settings')
        self.stats_dialog = None
        self.stats_btn = button('学习统计',self.open_stats,'ghost')
        row(body,label('今日进度','head'),None,self.stats_btn,self.settings)
        metrics = QHBoxLayout()
        metrics.setSpacing(24)
        body.addLayout(metrics)
        self.metrics = []
        for name,color in zip(METRICS,COLORS):
            col = QVBoxLayout()
            col.setSpacing(6)
            metrics.addLayout(col,1)
            col.addWidget(label(name,'muted'))
            value = label('','head')
            col.addWidget(value)
            bar = QProgressBar()
            bar.setTextVisible(False)
            bar.setAccessibleName(name)
            bar.setFixedHeight(7)
            bar.setStyleSheet('QProgressBar{background:#eeeff7;border:none;border-radius:3px}'
                              'QProgressBar::chunk{border-radius:3px;background:'+color+'}')
            col.addWidget(bar)
            value.setToolTip(('播放或回听时计时，精读、查词和评分闲置 5 分钟暂停',
                              '首次评分的单词，按原形去重','今天评过分的卡片，同一卡只计一次',
                              '今天标为已学的台词，同一句只计一次','评分手动标难或最近低分的整句，同一卡每天计一次')[len(self.metrics)])
            self.metrics.append((value,bar))

        grid = QGridLayout()
        grid.setSpacing(14)
        layout.addLayout(grid)
        plan,left = panel(16,8)
        grid.addWidget(plan,0,0)
        row(left,label('开始练习','head'),None,button('今日小结',self.report,'ghost','notes'))
        self.actions = []
        for key,name in [('due','到期复习'),('forgotten','遗忘项'),('hard','难句巩固')]:
            action = button(name,lambda _,k=key,n=name:self.practice(k,n))
            if key=='hard':
                action.setToolTip('合并手动标难和最近低分的整句。可在「收藏与复习 → 难句本」管理。')
            self.actions.append((key,name,action))
            left.addWidget(action)
        left.addStretch()
        recent,right = panel(16,8)
        grid.addWidget(recent,0,1)
        row(right,label('最近节目','head'),None,button('全部节目',lambda:host.switch('library'),'ghost'))
        self.recent = []
        for i in range(3):
            b = button('',lambda _,j=i:self.open_recent(j),'ghost','play')
            b.setStyleSheet('text-align:left')
            b.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
            right.addWidget(b)
            self.recent.append(b)
        self.empty = label('导入后，就能从这里回到上次听的位置。','muted')
        right.addWidget(self.empty)
        right.addStretch()
        grid.setColumnStretch(0,2)
        grid.setColumnStretch(1,3)
        history,week = panel(16,8)
        layout.addWidget(history)
        self.totals = label('','muted')
        row(week,label('近七天','head'),None,self.totals)
        self.days = [label('','tag') for _ in range(7)]
        for day in self.days:
            day.setAlignment(Qt.AlignCenter)
        row(week,*self.days)
        layout.addStretch()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.check_day)
        self.timer.start(1000)

    def watch(self,widget):
        widget.installEventFilter(self.reading_events)
        if hasattr(widget,'viewport'):
            widget.viewport().installEventFilter(self.reading_events)

    def read(self):
        self.activity.tick(reading=True)

    def play_state(self,*_):
        dialog = getattr(self.host, 'dictation_dialog', None)
        players = self.players if dialog is None else (*self.players, dialog.session.player)
        listening = getattr(self.host, 'listening_dialog', None)
        if listening is not None:
            players = (*players, listening.player)
        playlist = getattr(self.host, 'playlist_dialog', None)
        if playlist is not None:
            players = (*players, playlist.player)
        self.activity.tick(playing=any(p.isPlaying() and p.mediaStatus() not in
            (QMediaPlayer.StalledMedia,QMediaPlayer.InvalidMedia,QMediaPlayer.EndOfMedia)
            for p in players))

    def save(self,goals=None):
        if self.host.archiving or self.restored:
            return False
        try:
            self.activity.flush(goals)
            return True
        except (sqlite3.Error,OSError,ValueError):
            self.host.status.setText('学习统计未保存，请检查目录权限和磁盘空间')
            return False

    def check_day(self):
        if self.isVisible() and not self.host.archiving and (
                self.day!=date.today() or self.next_due and self.next_due<=time.time()):
            self.refresh()

    def refresh(self):
        self.day = date.today()
        self.next_due = None
        self.kicker.setText(self.day.strftime('✦    今日学习     %m 月 %d 日'))
        # A program card can prefer a video even though the latest session was audio.
        self.entries = [max(e.get('variants',[e]),key=lambda v:(bool(v.get('updated_by_user')),v['updated']))
                        for e in self.host.shelf.entries]
        self.entries.sort(key=lambda e:(bool(e.get('updated_by_user')),e['updated']),reverse=True)
        self.empty.setVisible(not self.entries)
        self.fit_titles()
        if self.entries:
            e = self.entries[0]
            self.caption.setText(f"{stamp(e.get('position',0))}  /  {stamp(e['length'])}     ·     "
                                 f"第 {e.get('row',0)+1} / {e['count']} 句")
            self.resume.setText('继续学习' if e.get('updated_by_user') else '开始精听')
        else:
            self.caption.setText('从本地音视频开始，或在节目库粘贴链接。')
            self.resume.setText('选择本地文件')
        if not self.host.shelf.skipped:
            self.host.status.setText('播放、回听按实际时间计算。精读、查词和评分闲置 5 分钟后暂停计时。')
        try:
            days,marks,self.goals = self.activity.summary(self.day)
            info = cards(self.host.db_path,time.time())
        except (OSError,sqlite3.Error,TypeError,ValueError,OverflowError):
            self.host.status.setText('学习统计或收藏暂时无法读取，可继续导入或精听。原记录已保留。')
            self.info = None
            self.settings.setEnabled(False)
            for _,_,action in self.actions:
                action.setEnabled(False)
            for value,bar in self.metrics:
                value.setText('—')
                bar.setValue(0)
            self.totals.clear()
            for item in self.days:
                item.clear()
            return
        self.info = info
        self.settings.setEnabled(True)
        self.next_due = info['next_due']
        for key,name,b in self.actions:
            count = info[key] if key=='due' else len(info[key])
            b.setText(f'{name}    {count} 张')
            b.setEnabled(bool(count))
        self.elapsed = stamp(days.get(self.day,0)*1000)
        self.values = (days.get(self.day,0)//60,info['new'],info['reviewed'],marks,info['practiced'])
        for i,((value,bar),n,goal,unit) in enumerate(zip(self.metrics,self.values,self.goals,UNITS)):
            value.setText(f'{int(n)} / {goal} {unit}' if goal else f'{int(n)} {unit}')
            if i==0:
                value.setToolTip('今日有效时长  '+self.elapsed)
            bar.setVisible(bool(goal))
            bar.setValue(min(100,int(n*100/goal)) if goal else 0)
        count = streak(self.day,set(days)|info['dates'])
        self.totals.setText(f"连续 {count} 天     ·     累计 {duration(sum(days.values()))}     ·     "
                            f"已掌握 {info['mastered']} 词")
        for i,item in enumerate(self.days):
            d = self.day-timedelta(days=6-i)
            item.setText(('今天' if i==6 else d.strftime('%m/%d'))+'\n'+
                         (duration(days[d]) if d in days else '—'))

    def fit_titles(self):
        text = self.entries[0]['title'] if self.entries else '从喜欢的节目，听懂第一句。'
        self.title.setToolTip(text)
        self.title.setText(self.title.fontMetrics().elidedText(text,Qt.ElideRight,max(360,self.width()//2)))
        for i,b in enumerate(self.recent):
            b.setVisible(i<len(self.entries))
            if i<len(self.entries):
                e = self.entries[i]
                b.setToolTip(e['title'])
                name = b.fontMetrics().elidedText(e['title'],Qt.ElideRight,max(220,self.width()//2-155))
                b.setText(stamp(e.get('position',0))+'     '+name.replace('&','&&'))

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,'recent'):
            self.fit_titles()

    def open_recent(self,index=0):
        if self.entries:
            self.host.open_entry(self.entries[index])
        elif self.host.available():
            self.host.browse()

    def practice(self,key,name):
        self.host.switch('review')
        if key!='due' and self.host.current_page()=='review':
            self.host.collection.practice_group(name,set(self.info[key]))

    def open_stats(self):
        w = self.host
        if w.retired or w.archiving or w.account_page.frozen or w.current_page()!='home':
            return
        if self.stats_dialog is not None:
            self.stats_dialog.raise_()
            return
        self.save()
        self.stats_dialog = dialog = StudyStats(w)
        def finished():
            self.stats_dialog = None
            dialog.deleteLater()
        dialog.finished.connect(finished)
        dialog.open()

    def close_stats(self):
        if self.stats_dialog is not None:
            self.stats_dialog.reject()

    def report(self):
        self.refresh()
        if self.info is None:
            return
        text = [f'{name}    {int(n)} {unit}' for name,n,unit in zip(METRICS,self.values,UNITS)]
        text[0] = '有效时长    '+self.elapsed
        text.append(f"共评分 {self.info['attempts']} 次（含重复评分），复习卡片当天去重。")
        QMessageBox.information(self,'今日小结','\n'.join(text))

    def configure(self):
        dialog = QDialog(self)
        dialog.setWindowTitle('每日目标')
        form = QFormLayout(dialog)
        form.addRow(label('设为 0 可关闭该项目标，仍保留学习记录。','muted'))
        inputs = []
        for name,unit,n in zip(METRICS,UNITS,self.goals):
            spin = Percent()
            spin.setRange(0,9999)
            spin.setSuffix(' '+unit)
            spin.setValue(n)
            inputs.append(spin)
            form.addRow(name,spin)
        form.addRow(button('取消',dialog.reject),button('保存',dialog.accept,'go'))
        if dialog.exec() and self.save([spin.value() for spin in inputs]):
            self.refresh()
