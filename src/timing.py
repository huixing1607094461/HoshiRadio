"""Playback timing is kept separate from original timestamps and correction keys."""
from design import Offset, Check
from PySide6.QtWidgets import QCheckBox,QDoubleSpinBox,QLabel,QHBoxLayout,QPushButton
from PySide6.QtCore import QUrl
from PySide6.QtMultimedia import QMediaPlayer
import bisect

def display(ms):
    ms=max(0,round(ms))
    return f'{ms//60000:02d}:{ms//1000%60:02d}.{ms//100%10}'

class Timing:
    def init_timing(self,col,btn):
        self.ab_a=self.ab_b=None
        self.paused_at=None;self.last_pos=None
        self.offset=Offset()
        self.offset.setRange(-60,60);self.offset.setDecimals(1);self.offset.setSingleStep(.1)
        self.offset.setSuffix(' 秒');self.offset.setKeyboardTracking(False)
        self.offset.setToolTip('整期字幕偏移。正数推迟，负数提前。同步影响回听、收藏及 SRT。')
        self.offset.valueChanged.connect(self.shift_changed)
        self.offset.setEnabled(False)
        self.pause_each=Check('逐句停');self.pause_each.toggled.connect(self.reset_step)
        self.set_a=btn('设 A',lambda:self.mark_ab(True))
        self.set_b=btn('设 B',lambda:self.mark_ab(False))
        self.ab_toggle=QPushButton('A–B');self.ab_toggle.setCheckable(True)
        self.ab_toggle.toggled.connect(self.toggle_ab)
        self.ab_toggle.setStyleSheet('QPushButton:checked{background:#126d66;color:white}')
        self.ab_toggle.setEnabled(False)
        bar=QHBoxLayout()
        for w in [self.pause_each,self.set_a,self.set_b,self.ab_toggle,btn('清除',self.clear_ab),QLabel('字幕±'),self.offset]:bar.addWidget(w)
        col.addLayout(bar)
        self.player.mediaStatusChanged.connect(self.playback_end)
    def reset_step(self,*_):
        self.paused_at=None;self.last_pos=self.player.position()
    def playback_end(self,status):
        if status==QMediaPlayer.EndOfMedia and self.segment and self.segment[2]:
            self.player.setPosition(self.segment[0])
            self.player.play()
        elif status==QMediaPlayer.EndOfMedia and self.ab_toggle.isChecked():
            self.player.setPosition(self.ab_a);self.player.play()
    def mark_ab(self,first):
        if self.player.source().isEmpty() or (not self.start.isEnabled() and not self.streaming) or not self.cues:self.status.setText('先导入录播，再在播放位置设定 A 和 B');return
        ms=self.player.position()
        if not first and (self.ab_a is None or ms<self.ab_a+200):
            self.status.setText('请先设 A，再在至少 0.2 秒后设 B');return
        self.ab_toggle.setChecked(False)
        if first:
            self.ab_a=ms;self.ab_b=None
            self.set_a.setText('A '+display(ms));self.set_b.setText('设 B')
            self.ab_toggle.setEnabled(False)
            self.status.setText('已标记起点，请继续播放或拖动到终点并点「设 B」')
        else:
            self.ab_b=ms;self.set_b.setText('B '+display(ms))
            self.ab_toggle.setEnabled(True);self.ab_toggle.setChecked(True)
    def clear_ab(self,*_):
        self.ab_toggle.setChecked(False);self.ab_toggle.setEnabled(False)
        self.ab_a=self.ab_b=None
        self.set_a.setText('设 A');self.set_b.setText('设 B')
    def toggle_ab(self,on):
        self.segment=None;self.reset_step()
        if on and self.ab_b is not None:
            self.player.setPosition(self.ab_a);self.player.play()
            self.status.setText('区间循环中 · 再点 A–B 退出循环')
        else:self.status.setText('已退出区间循环')
    def restore_timing(self):
        self.clear_ab();self.reset_step()
        try:value=float(self.wav.with_name('offset32.txt').read_text('ascii'))
        except (ValueError,OSError):value=0
        self.offset.blockSignals(True);self.offset.setValue(value);self.offset.blockSignals(False)
        self.offset.setEnabled(True)
        if not self.active:
            self.player.setSource(QUrl.fromLocalFile(str(self.wav.resolve())))
            self.stack.widget(0).setText('音频精听')
    def bounds(self,i):
        a,b=self.cues[i][:2];shift=self.offset.value()
        start=max(0,a+shift)
        return start,max(start+.1,b+shift)
    def shift_changed(self,value):
        if not self.wav:return
        self.silence();self.reset_step()
        try:
            path=self.wav.with_name('offset32.txt');tmp=path.with_suffix('.tmp')
            tmp.write_text(str(value),encoding='ascii');tmp.replace(path)
            self.status.setText(f'本期字幕偏移 {value:+.1f} 秒 · 设为 0 恢复原始时间')
        except OSError as e:self.status.setText('时间偏移仅本次生效 '+str(e))
        self.refresh_times()
    def refresh_times(self, first=0):
        def stamp(t):return f"{int(t)//3600:02d}:{int(t)//60%60:02d}:{int(t)%60:02d}"
        for i in range(first,len(self.cues)):
            self.rows[i][0]=stamp(self.bounds(i)[0])
            self.lines.item(i).setText(('⚑ ' if self.cues[i][-1] else '')+self.rows[i][0]+'   '+self.rows[i][1])
        self.ends=sorted((round(self.bounds(i)[1]*1000),i) for i in self.cues if self.cues[i][1]+self.offset.value()>0)
    def timing_tick(self,pos):
        prev=self.last_pos;self.last_pos=pos
        if self.ab_toggle.isChecked():
            if pos>=self.ab_b:
                self.player.setPosition(self.ab_a);return True
            return False
        if not self.pause_each.isChecked() or not self.player.isPlaying() or self.track.isSliderDown():return False
        if prev is None or pos<=prev:return False
        idx=bisect.bisect_right(self.ends,(prev,len(self.cues)))
        if idx>=len(self.ends) or self.ends[idx][0]>pos:return False
        end,i=self.ends[idx]
        self.player.pause();self.paused_at=i
        if not self.review.isChecked() and not self.sentences.filter.currentIndex() and not self.edit.hasFocus() and not self.ocrline.hasFocus():
            self.syncing=True;self.lines.setCurrentRow(i);self.syncing=False
        self.status.setText('已在句尾暂停 · 点播放继续，或点重听')
        return True
