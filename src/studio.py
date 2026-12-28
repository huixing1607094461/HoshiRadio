from design import Choice
from PySide6.QtWidgets import *
from PySide6.QtCore import Qt,QUrl,QTimer
from PySide6.QtGui import QDesktopServices
from PySide6.QtMultimedia import QMediaPlayer,QAudioOutput
from practice import Screen
from playback_ui import DownloadPanel, SeekBar
from study import Terms,norm
import bisect,re
from pathlib import Path

def clock(ms):
    t=int(ms/1000)
    return f'{t//60:02d}:{t%60:02d}'
from design import panel, label, row
from timing import Timing
class Studio(Timing):
    def init_studio(self,split,btn):
        self.setAcceptDrops(True)
        self.zh=[];self.active='';self.clean=False;self.segment=None;self.syncing=False;self.starts=[]
        self.terms=Terms(self.study_home)
        self.group.addItems(['全部']+sorted({r[0] for r in self.terms.rows}))
        self.group.currentTextChanged.connect(lambda:self.help_line(self.lines.currentRow()))
        self.left_column=QSplitter(Qt.Vertical)
        self.middle_column=QSplitter(Qt.Vertical)
        split.addWidget(self.left_column)
        split.addWidget(self.middle_column)
        self.screen_frame,col=panel(10,4)
        # The splitter keeps its slot when the player moves to a fullscreen surface.
        slot=QWidget()
        self.screen_slot=QVBoxLayout(slot)
        self.screen_slot.setContentsMargins(0,0,0,0)
        self.screen_slot.addWidget(self.screen_frame)
        self.middle_column.addWidget(slot)
        self.player_layout=col
        self.video=Screen();self.video.setMinimumSize(270,140)
        self.video.setStyleSheet('background:#111a29')
        self.video.setAcceptDrops(False)
        self.player=QMediaPlayer(self);self.audio=QAudioOutput(self)
        self.player.setAudioOutput(self.audio);self.player.setVideoOutput(self.video.item)
        self.stack=QStackedWidget()
        from twilight import Landscape
        empty=Landscape(wide=True)
        empty.setText('拖入视频开始精听')
        empty.setAlignment(Qt.AlignVCenter|Qt.AlignLeft);empty.setStyleSheet('padding-left:30px;color:white;font-size:21px;font-weight:700;background:transparent')
        self.stack.addWidget(empty);self.stack.addWidget(self.video)
        self.download_panel = DownloadPanel()
        self.stack.addWidget(self.download_panel)
        col.addWidget(self.stack,1)
        self.subtitle_mode=Choice()
        self.subtitle_mode.addItems(['双语字幕','日语字幕','中文字幕','隐藏字幕','日语＋假名'])
        self.subtitle_mode.currentIndexChanged.connect(self.captions)
        self.caption_source=''
        self.jp_caption=label('')
        self.jp_caption.setTextFormat(Qt.RichText)
        self.jp_caption.setTextInteractionFlags(Qt.LinksAccessibleByMouse)
        self.jp_caption.linkActivated.connect(self.caption_lookup)
        self.zh_caption=label('')
        self.zh_caption.setTextFormat(Qt.PlainText)
        for widget,style in [(self.jp_caption,'font:600 17px "Yu Gothic UI";color:#272845'),(self.zh_caption,'font-size:14px;color:#676b92')]:
            widget.setAlignment(Qt.AlignCenter)
            widget.setWordWrap(True)
            widget.setMaximumHeight(54)
            widget.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
            widget.setStyleSheet(style)
            widget.hide()
            col.addWidget(widget)
        self.track=SeekBar();self.track.setRange(0,0)
        self.track.attach_preview(self.stack,self.describe_position)
        self.subtitle_mode.currentIndexChanged.connect(self.track.dismiss)
        self.player.sourceChanged.connect(self.track.dismiss)
        self.timecode=label('00:00 / 00:00','timecode')
        seek=QHBoxLayout();seek.addWidget(self.track,1);seek.addWidget(self.timecode);col.addLayout(seek)
        self.pause=btn('',self.toggle_video,'go','play')
        self.speed=Choice();self.speed.addItems(['0.6×','0.8×','1.0×','1.2×','1.5×']);self.speed.setCurrentIndex(2)
        self.speed.currentTextChanged.connect(lambda s:self.player.setPlaybackRate(float(s[:-1])))
        self.vol=QSlider(Qt.Horizontal);self.vol.setRange(0,100);self.vol.setValue(70);self.vol.setMaximumWidth(90)
        self.vol.setSingleStep(5)
        self.vol.valueChanged.connect(lambda v:self.audio.setVolume(v/100));self.audio.setVolume(.7)
        self.pause.setToolTip('空格 播放 / 暂停  ·  ← → 切句  ·  ↑ ↓ 音量')
        self.volume_text = QLabel('音量 70%')
        self.vol.valueChanged.connect(lambda n:self.volume_text.setText(f'音量 {n}%'))
        self.init_timing(btn)
        self.offset.valueChanged.connect(self.track.dismiss)
        from sentence_ui import SentenceTools
        self.sentences=SentenceTools(self)
        self.player.durationChanged.connect(lambda d:self.track.setRange(0,d))
        self.player.positionChanged.connect(self.advance)
        self.player.playbackStateChanged.connect(self.playback_button)
        self.player.errorOccurred.connect(lambda *args:self.status.setText('播放器 · '+self.player.errorString()))
        self.track.sliderMoved.connect(self.seek)
        self.track.sliderReleased.connect(lambda:self.seek(self.track.value()))
        self.track.actionTriggered.connect(lambda a:self.seek(self.track.sliderPosition()) if not self.track.isSliderDown() else None)
        self.lines.itemClicked.connect(self.pick)
        self.source.setAcceptDrops(False)
        self.lines.setAcceptDrops(False)

    def playback_button(self, state):
        from twilight import icon
        playing = state == QMediaPlayer.PlayingState
        self.pause.setAccessibleName('暂停' if playing else '播放')
        self.pause.setIcon(icon('pause' if playing else 'play','white'))

    def describe_position(self, ms):
        stamp=clock(ms)
        mode=self.subtitle_mode.currentIndex()
        if self.hidden_answers or self.blind.isChecked() or mode==3 or self.downloading or self.processing:
            return stamp
        i=bisect.bisect_right(self.starts,ms/1000-self.offset.value())-1
        if i not in self.cues or i>=len(self.rows) or ms/1000>=self.bounds(i)[1]:
            return stamp
        text=(self.zh[i] if i<len(self.zh) else '') if mode==2 else self.rows[i][1]
        return f'{stamp}   ·   {text}' if text else stamp

    def dragEnterEvent(self,e):
        if e.mimeData().hasUrls() and e.mimeData().urls()[0].isLocalFile():e.acceptProposedAction()
    def dropEvent(self,e):
        urls=e.mimeData().urls()
        if not urls or not urls[0].isLocalFile():return
        if not self.start.isEnabled():self.status.setText('请先结束当前分析');return
        if self.drop_captions([u.toLocalFile() for u in urls if u.isLocalFile()]):
            e.acceptProposedAction()
            return
        self.source.setText(urls[0].toLocalFile());e.acceptProposedAction();self.begin()
    def open_video(self,path):
        self.dismiss_hints()
        self.captions()
        self.clear_ab();self.last_pos=None;self.segment=None;self.player.stop()
        self.stack.widget(0).setText('拖入视频开始精听')
        self.stack.setCurrentIndex(int(bool(path)))
        self.player.setSource(QUrl.fromLocalFile(str(Path(path).resolve())) if path else QUrl())
        self.player.setPlaybackRate(float(self.speed.currentText()[:-1]))
    def seek(self,ms):
        self.segment=None
        self.resume_at=None
        self.ab_toggle.setChecked(False);self.last_pos=max(0,ms)
        self.player.setPosition(max(0,ms))
    def toggle_video(self):
        if self.downloading:return
        if self.player.source().isEmpty():self.status.setText('请先拖入本地视频');return
        if self.player.isPlaying():self.player.pause()
        else:self.reset_step();self.player.play()
    def pick(self,item):
        i=self.lines.row(item)
        if i in self.cues and self.wav and (self.streaming or self.start.isEnabled()):self.seek(int(self.bounds(i)[0]*1000))
    def advance(self,pos):
        if self.retired:return
        if not self.track.isSliderDown():self.track.setValue(pos)
        self.timecode.setText(clock(pos)+' / '+clock(self.player.duration()))
        if self.segment:
            start,end,loop=self.segment
            if pos>=end:
                if loop:self.player.setPosition(start)
                else:self.player.pause();self.segment=None
            return
        if not self.starts or (not self.start.isEnabled() and not self.streaming) or self.processing:return
        if self.timing_tick(pos):return
        if not self.follow.isChecked() or self.review.isChecked() or self.sentences.filter.currentIndex():return
        i=bisect.bisect_right(self.starts,pos/1000-self.offset.value())-1
        if i>=0 and i!=self.lines.currentRow() and not self.edit.hasFocus() and not self.ocrline.hasFocus():
            self.syncing=True
            self.lines.setCurrentRow(i)
            self.syncing=False
    def help_line(self,i):
        if not hasattr(self,'ocrline'):return
        self.ocrline.setText(self.zh[i] if 0<=i<len(self.zh) else '')
        hits=self.matches(i)
        self.termslabel.setText('  ·  '.join(f'{x[2]} {x[3]}' for x in hits[:3]) or '暂无词库匹配')
        self.termslabel.setToolTip(self.termslabel.text())
    def matches(self,i):
        if i not in self.cues:return []
        return self.terms.match(self.rows[i][1],self.zh[i] if i<len(self.zh) else '',self.group.currentText())
    def context(self,i):
        return {**self.reader.context(i),'中文字幕OCR':self.ocrline.text() if i==self.lines.currentRow() else (self.zh[i] if 0<=i<len(self.zh) else ''),'可能相关的词条':[r[:4] for r in self.matches(i)]}
    def dictionary(self):
        d=QDialog(self);d.resize(850,560);d.setWindowTitle('企划词库')
        layout=QVBoxLayout(d);q=QLineEdit();q.setPlaceholderText('输入中文译名、日文、罗马音、昵称、声优或歌名…')
        g=Choice();g.addItems([self.group.itemText(i) for i in range(self.group.count())]);g.setCurrentText(self.group.currentText())
        bar=QHBoxLayout();bar.addWidget(g);bar.addWidget(q,1);layout.addLayout(bar)
        self.today.watch(q)
        table=QTableWidget(0,5);table.setHorizontalHeaderLabels(['企划','类型','日文','读音 / 罗马音','别名 / 检索词'])
        self.today.watch(table)
        table.horizontalHeader().setStretchLastSection(True);table.setColumnWidth(2,210);table.setColumnWidth(3,180)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers);layout.addWidget(table)
        info=QLabel();layout.addWidget(info)
        def fill(*_):
            t=norm(q.text());rows=[r for r in self.terms.rows if (g.currentText()=='全部' or r[0]==g.currentText()) and t in norm(' '.join(r))]
            table.setUpdatesEnabled(False);table.setRowCount(0);table.setRowCount(len(rows))
            for i,row in enumerate(rows):
                for j,v in enumerate(row):table.setItem(i,j,QTableWidgetItem(v))
            table.setUpdatesEnabled(True);info.setText(f'显示 {len(rows)} / {len(self.terms.rows)} 条  ·  别名含疑似误听，仅供核对。自定义文件修改后重新打开词库。')
        custom=QPushButton('编辑自定义词库');custom.clicked.connect(self.edit_vocabulary)
        layout.addWidget(custom);self.terms=Terms(self.study_home);q.textChanged.connect(fill);g.currentTextChanged.connect(fill);fill();d.exec()
        self.help_line(self.lines.currentRow())
    def edit_vocabulary(self):
        path=self.study_home/'自定义词库.tsv'
        if not path.exists():
            try:
                with path.open('x', encoding='utf-8-sig') as output:
                    output.write('# 日文\t读音\t中文释义\n')
            except OSError:
                self.status.setText('无法创建自定义词库，请检查学习库目录权限。')
                return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
