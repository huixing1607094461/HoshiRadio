"""Optional save-to-disk workflow. Only the UI thread changes playback and study state."""
import threading,queue
from bili_session import BiliAccount
from pathlib import Path
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QPushButton,QLabel,
                               QLineEdit,QInputDialog,QMessageBox)
from design import Choice, label
from downloads455 import directory, open_local, video_name
from media_title import candidate
from recording import HOME,run,public_url
from download import parse_link,BILI,list_qualities,TIERS
from tasks353 import TaskCenter, Transfer
from resume353 import Control
from urllib.parse import urlsplit

VIDEO,AUDIO,SAVE=range(3)

class SaveDialog(QDialog):
    def __init__(self,parent,path,url=""):
        super().__init__(parent)
        self.setWindowTitle('下载视频到本地')
        self.setMinimumWidth(590)
        box=QVBoxLayout(self);box.setSpacing(12);box.setContentsMargins(20,18,20,18)
        box.addWidget(label('保存完整视频  ·  MP4','title'))
        box.addWidget(label('本库下载目录  ·  完成后可在「我的」查看'))
        line=QHBoxLayout();box.addLayout(line)
        self.path=QLineEdit(str(path));self.path.setReadOnly(True)
        self.path.setToolTip(str(path));line.addWidget(self.path,1)
        change=QPushButton('更改文件名…');change.clicked.connect(self.choose);line.addWidget(change)
        self.setup_quality(box,path,url)
        self.mode=Choice()
        self.mode.addItems(['下载后进行视频精学','下载后仅分析音频','仅下载，稍后学习'])
        box.addWidget(self.mode)
        self.hint=label('', 'muted');self.hint.setWordWrap(True);self.hint.setMinimumHeight(48)
        box.addWidget(self.hint)
        tip='请仅保存有权下载的内容。'
        if self.is_bili:
            tip+=('使用絵星☆放送部的独立登录会话。' if parent.profile() else '当前为游客。需要高清时，请先在主窗口点「B 站登录」。')
        box.addWidget(QLabel(tip))
        bottom=QHBoxLayout();box.addLayout(bottom);bottom.addStretch()
        cancel=QPushButton('取消');cancel.clicked.connect(self.reject);bottom.addWidget(cancel)
        self.go=QPushButton('开始下载');self.go.setObjectName('go');self.go.clicked.connect(self.accept)
        self.go.setDefault(True);bottom.addWidget(self.go)
        self.mode.currentIndexChanged.connect(self.refresh)
        if parent.audio_only.isChecked():self.mode.setCurrentIndex(AUDIO)
        if self.is_bili:self.suggest_name()
        else:self.refresh()
    def setup_quality(self,box,path,url):
        self.link=url
        self.base_path=Path(path)
        self.custom_path=False
        self.platform_name=''
        self.checking=False;self.dismiss=False
        self.quality=Choice()
        self.quality.addItem('可用最高（自动）',0)
        self.is_bili=urlsplit(url).hostname in BILI
        if not self.is_bili:return
        bar=QHBoxLayout();box.addLayout(bar);bar.addWidget(QLabel('视频画质'))
        for q in (80,112,116,120,125,126,127,74,64,32,16,6):
            self.quality.addItem(TIERS[q]+'  ·  按指定档位下载',q)
        self.quality.setCurrentIndex(max(0,self.quality.findData(self.parent().preferred_quality)))
        bar.addWidget(self.quality,1)
        self.detect=QPushButton('读取画质')
        self.detect.clicked.connect(self.scan);bar.addWidget(self.detect)
        self.info=label('下载时自动使用视频标题。点「读取画质」预览文件名和档位，手动指定的名称优先。','muted')
        self.info.setWordWrap(True)
        box.addWidget(self.info)
        self.timer=QTimer(self);self.timer.timeout.connect(self.poll)
        self.quality.currentIndexChanged.connect(self.suggest_name)
    def suggest_name(self,*_):
        if not self.is_bili:return
        if not self.custom_path:
            q=self.quality.currentData() or 0
            tag=TIERS.get(q,'Q'+str(q)).replace(' ','') if q else '最高'
            p=self.base_path.with_name(self.base_path.stem+'-'+tag+'.mp4')
            n=2
            while p.exists():
                p=self.base_path.with_name(self.base_path.stem+'-'+tag+'-'+str(n)+'.mp4')
                n+=1
            if self.platform_name:p=candidate(self.base_path.parent,self.platform_name)
            self.path.setText(str(p));self.path.setToolTip(str(p))
        self.refresh()
    def scan(self):
        if self.checking:return
        self.checking=True;self.dismiss=False
        self.cancel_scan=threading.Event();self.results=queue.Queue()
        for ctl in (self.quality,self.detect,self.go):ctl.setEnabled(False)
        self.info.setText('正在读取本片实际可用的音视频轨道…')
        self.timer.start(100)
        threading.Thread(target=list_qualities,args=(self.link,self.parent().profile(),self.cancel_scan,self.results),daemon=True).start()
    def poll(self):
        try:choices,error,self.platform_name=self.results.get_nowait()
        except queue.Empty:return
        self.timer.stop();self.checking=False
        if self.dismiss:super().reject();return
        for ctl in (self.quality,self.detect,self.go):ctl.setEnabled(True)
        if error:self.info.setText(error);return
        previous=self.quality.currentData()
        self.quality.blockSignals(True);self.quality.clear()
        self.quality.addItem('可用最高（当前 '+choices[0][1]+'）',0)
        for key,label,size in choices:self.quality.addItem(label+'  ·  '+size,key)
        idx=self.quality.findData(previous)
        if idx<0:
            self.quality.insertItem(0,'所选画质不可用，请重新选择',None)
            idx=0
        self.quality.setCurrentIndex(idx);self.quality.blockSignals(False)
        self.info.setText('本次可用  ·  '+'、'.join(n for _,n,_ in choices)+'。画质受片源和账号权限影响。')
        self.suggest_name()
    def reject(self):
        if self.checking:
            self.dismiss=True;self.cancel_scan.set()
            self.info.setText('正在关闭读取窗口，请稍候…');return
        super().reject()


    def refresh(self,*_):
        desc=['完成后打开本地视频并识别日语。按主窗口设置处理中文字幕和人声。',
              '保留带画面的 MP4。只处理音轨，跳过画面 OCR，进入音频精听。',
              '仅保存带声音的 MP4，不启动识别，也不替换当前课程。'][self.mode.currentIndex()]
        self.hint.setText(desc)
        self.go.setEnabled(not self.checking and self.quality.currentData() is not None)
        self.go.setText('开始下载')
        if Path(self.path.text()).exists():
            self.go.setEnabled(False)
            self.hint.setText('同名文件已存在。请点「更改文件名」另存，或从主窗口打开已有文件。')
    def choose(self):
        name,ok=QInputDialog.getText(self,'更改文件名','文件名（自动添加 .mp4）',text=Path(self.path.text()).stem)
        if not ok:return
        try:path=self.base_path.with_name(video_name(name))
        except ValueError:
            self.hint.setText('请输入有效的文件名，不要包含目录。原文件名已保留。')
            return
        self.custom_path=True
        self.path.setText(str(path));self.path.setToolTip(str(path));self.refresh()

class VideoImport(TaskCenter,BiliAccount):
    def init_download(self,btn):
        self.init_account(btn)
        self.downloading=False;self.close_after=False
        self.init_tasks(self.study_home)
        self.save_video=btn('下载视频…',self.choose_download)
        self.save_video.setToolTip('粘贴 B 站链接或 MP4 直链，选择文件名与处理方式')
        self.open_download=btn('下载目录',self.open_location)
        self.local_btn=btn('选本地文件',self.browse)
        self.example_btn=btn('准备莲 #28',self.example)
        self.source.textChanged.connect(self.link_label)
    def link_label(self,text):
        try:url,_=parse_link(text)
        except ValueError:self.start.setText('导入节目');return
        self.start.setText('直接听音轨' if urlsplit(url).hostname in BILI else '下载并导入')
    def open_location(self):
        if not open_local(self.study_home):self.status.setText('无法打开本库下载目录，请检查权限。')
    def available(self):
        if self.reader.job:
            self.status.setText('请先等待通读完成，或在精听室取消通读');return False
        if not self.start.isEnabled() or self.tasks.unfinished_tasks or not self.events.empty():
            self.status.setText('请先等当前下载、分析或讲解完成');return False
        return True
    def allow_switch(self):
        if self.lesson_dir:
            self.checkpoint()
            i=self.lines.currentRow()
            if not self.book_dirty and (i<0 or self.edit.text()==self.rows[i][1]) and len(self.rows)==len(self.cues):
                return True
        return not self.rows or QMessageBox.question(self,'更换录播','存在未保存的文字或手动笔记，继续切换？',QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes
    def choose_download(self):
        if self.checking_account:
            self.status.setText('正在验证 B 站登录，请稍后再试');return
        if not self.available():return
        try:url,name=parse_link(self.source.text())
        except ValueError as exc:
            self.status.setText(str(exc));self.source.setFocus();return
        try:root=directory(self.study_home,create=True)
        except (OSError,ValueError):self.status.setText('本库下载目录不可用，请检查权限。');return
        dialog=SaveDialog(self,root/name,url)
        if dialog.exec()!=QDialog.Accepted:return
        dest=Path(dialog.path.text())
        mode=dialog.mode.currentIndex()
        quality=dialog.quality.currentData()
        if dest.parent!=root or dest.exists():
            self.status.setText('同名文件已存在或目录已变化，请另取文件名。');return
        self.remember_download(quality if dialog.is_bili else self.preferred_quality)
        if mode!=SAVE and not self.allow_switch():return
        self.download_mode=mode
        self.options=self.analysis_options()
        job=Transfer(url,dest,quality,mode,not dialog.custom_path)
        self.transfers.append(job)
        self.start_transfer(job)
    def busy(self,on):
        if on:self.stop=Control()
        for control in (self.lines,self.start,self.source,self.save_video,self.local_btn,
                        self.example_btn,self.login_btn,self.device,self.force,self.audio_only):
            control.setEnabled(not on)
        self.vocal.setEnabled(not on and self.vocal_available)
        self.account_controls()
        self.pending.setVisible(not on)
        self.redo.setEnabled(not on and self.force.isChecked())
        self.ocr.setEnabled(not on and not self.audio_only.isChecked())
        self.end.setEnabled(on)
        self.end.setVisible(on and not self.logging_in)
        self.end.setText('停止识别')
    def download_result(self,kind,value):
        cancelled=self.stop.is_set()
        batch=bool(self.transfer and self.transfer.batch)
        self.end_transfer(kind,value)
        self.downloading=False
        self.stack.setCurrentWidget(self.previous_page)
        self.busy(False)
        if self.close_after:
            QTimer.singleShot(0,self.close);return
        if kind=='download_error':
            self.status.setText('下载已暂停，点「任务」继续' if getattr(self.stop,'keep',False) else value+'  ·  可在「任务」重试')
            return
        if not batch:self.source.setText(str(value))
        if cancelled or self.download_mode==SAVE:
            self.status.setText('已保存到 '+str(value)+'  ·  可点「下载目录」查看');return
        self.launch_analysis(str(value),self.download_mode,self.options)
    def analysis_options(self):
        return (['cuda','cpu'][self.device.currentIndex()],self.force.isChecked(),
                self.vocal_available and self.vocal.isChecked(),[.70,.50,0,None][self.ocr.currentIndex()])
    def begin(self):
        s=self.source.text().strip().strip('"')
        if not self.available():return
        if 'http://' in s.lower() or 'https://' in s.lower():
            try:url,_=parse_link(s)
            except ValueError as exc:self.status.setText(str(exc));return
            if urlsplit(url).hostname not in BILI:self.choose_download();return
            s=public_url(url)
        elif not s or not Path(s).is_file():
            self.status.setText('请输入 B 站视频页链接或选本地文件');return
        elif self.drop_captions([s]):return
        if not self.allow_switch():return
        self.launch_analysis(s,AUDIO if self.audio_only.isChecked() else VIDEO,self.analysis_options())
    def launch_analysis(self,s,mode,options,subtitles=None,*,recovery=None):
        import analysis465
        action, data = recovery or ('', None)
        precise = data['precise'] if data else self.precise.isChecked()
        redo = data['redo'] if data else self.redo.currentIndex()
        task = analysis465.register(self.study_home,s,options,mode==AUDIO,precise,redo,subtitles,recovery)
        if action and not task:
            self.status.setText('未能登记恢复任务，请检查本库写入权限。')
            return False
        self.silence()
        self.checkpoint()
        self.processing=True
        self.imported_title=''
        self.resume_at=None
        self.options=options
        self.last_precision=precise
        self.switch('studio')
        self.focus_mode.setChecked(False)
        self.audio_only.setChecked(mode==AUDIO)
        self.open_video('' if mode==AUDIO or s.startswith(('http://','https://')) else s)
        self.busy(True)
        self.analyzing=True
        self.streaming=False
        self.live_source='' if s.startswith(('https://','http://')) else s
        self.live_video=self.live_source if mode==VIDEO else ''
        self.pause_job.setEnabled(True)
        self.pause_job.setText('暂停分析')
        self.task_progress('准备分析',0,0,0)
        self.task_bar.show()
        self.status.setText('正在读取音轨，跳过画面 OCR…' if mode==AUDIO else '正在导入录播…')
        if not task:
            self.status.setText('本次未登记重启恢复，原有学习资料不受影响。')
        emit = analysis465.observer(self.study_home, task, self.emit)
        params = {'home': self.study_home, 'recovery': action}
        if action and task and 'relocated' in task[1]:
            params['recovery_lesson'] = task[1]['lesson']
        threading.Thread(target=run,args=(s,self.stop,emit,*options,mode==AUDIO,precise,subtitles,redo),
                         kwargs=params,daemon=True).start()
        return True
