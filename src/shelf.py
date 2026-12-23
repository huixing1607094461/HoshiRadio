"""Library and searchable concordance for cached programs."""
import threading
from pathlib import Path

from design import Choice, Check
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QImage
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QScrollArea,
    QLineEdit, QListWidget, QProgressBar,
    QMenu, QInputDialog, QFileDialog, QMessageBox, QSizePolicy)

from media_title import local_title, platform_title, reference
from courses import scan, update_info, examples, programs
from design import button, label, panel, row
from twilight import Landscape, icon, IRIS


def stamp(ms):
    n=int(ms/1000)
    return (f'{n//3600}:' if n>=3600 else '')+f'{n//60%60:02d}:{n%60:02d}'


class Library(QWidget):
    resolved = Signal(object, str)
    images = Signal(int, object, QImage)
    results = Signal(int, object, str)

    def __init__(self, host, home):
        super().__init__()
        self.host, self.home = host, home
        self.skipped=0
        self.entries=[]
        self.serial=self.run_id=0
        self.covers={}
        self.stopped=threading.Event()
        self.result_set=[]
        self.images.connect(self.thumbnail)
        self.resolved.connect(self.rename_legacy)
        self.fetching=False
        self.results.connect(self.show_results)
        self.columns=0
        self.resize_delay=QTimer(self)
        self.resize_delay.setSingleShot(True)
        self.resize_delay.timeout.connect(self.arrange)
        body=QVBoxLayout(self)
        body.setContentsMargins(0,0,0,0)
        scroll=QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body.addWidget(scroll)
        view=QWidget()
        scroll.setWidget(view)
        v=QVBoxLayout(view)
        v.setContentsMargins(16,10,16,12)
        v.setSpacing(20)
        self.hero=Landscape(wide=True)
        self.hero.setFixedHeight(243)
        hero=QVBoxLayout(self.hero)
        hero.setContentsMargins(36,27,20,26)
        self.kicker=label('','heroLabel')
        self.hero_title=label('','heroTitle')
        self.caption=label('','white')
        for widget in [self.kicker,self.hero_title,self.caption]:
            hero.addWidget(widget)
        hero.addStretch()
        self.resume=button('继续学习', self.continue_top,'hero','play')
        row(hero,self.resume,None)
        v.addWidget(self.hero)
        self.count=label('','tag')
        self.query=QLineEdit()
        self.query.setPlaceholderText('搜索节目或分类')
        self.query.addAction(icon('search','#7c80a1'), QLineEdit.LeadingPosition)
        self.query.setClearButtonEnabled(True)
        self.query.setMaximumWidth(252)
        self.filter=Choice()
        self.filter.addItems(['全部节目','已置顶','学习中','未开始','已学完'])
        self.filter.setMinimumWidth(112)
        self.tags=Choice()
        self.tags.setMaximumWidth(180)
        self.tags.setMinimumWidth(96)
        self.fetch_names=button('补全原标题',self.resolve_titles,'ghost')
        self.fetch_names.setToolTip('为仍显示视频编号的旧节目查询原平台标题，不移动文件')
        row(v,label('我的节目','title'),self.count,self.fetch_names,None,self.query,self.tags,self.filter,gap=12)
        self.cards=QGridLayout()
        self.cards.setSpacing(16)
        v.addLayout(self.cards)
        self.empty=label('','muted')
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setMinimumHeight(64)
        v.addWidget(self.empty)
        v.addStretch()
        self.query.textChanged.connect(self.populate)
        self.filter.currentIndexChanged.connect(self.populate)
        self.tags.currentIndexChanged.connect(self.populate)
        self.build_search()

    def resizeEvent(self,event):
        self.resize_delay.start(90)

    def arrange(self):
        if self.columns!=self.ncols():
            self.populate()
        self.banner()

    def ncols(self):
        return max(2,min(5,(self.width()-26)//285))

    def refresh(self):
        entries, skipped=scan(self.home)
        self.entries=programs(entries)
        self.tags.blockSignals(True)
        old=self.tags.currentText()
        self.tags.clear()
        self.tags.addItems(['全部分类']+sorted({e['tag'] for e in self.entries if e.get('tag')}))
        self.tags.setCurrentText(old)
        self.tags.blockSignals(False)
        self.fetch_names.setVisible(any(self.legacy(e) for e in self.entries))
        self.skipped=skipped
        if skipped:
            self.host.status.setText(f'{skipped} 份缓存不完整，已保留原文件')
        self.banner()
        self.populate()

    def banner(self):
        if self.entries:
            e=self.entries[0]
            pos=e.get('position',0)
            self.kicker.setText('✦    继续上次的精听' if e.get('updated_by_user') else '✦    最近导入')
            title=e['title']
            self.caption.setText(f"{stamp(pos)}  /  {stamp(e['length'])}     ·     第 {e.get('row',0)+1} / {e['count']} 句")
            self.resume.setText('  继续学习' if e.get('updated_by_user') else '  开始精听')
        else:
            self.kicker.setText('✦    HOSHI  RADIO     /     3.5')
            title='从喜欢的节目，听懂第一句。'
            self.caption.setText('拖入视频或音频，也可以粘贴 B 站链接。')
            self.resume.setText('  导入第一个节目')
        self.hero_title.setText(self.hero_title.fontMetrics().elidedText(title,Qt.ElideRight,max(300,int(self.width()*.49)-45)))
        self.hero_title.setToolTip(title)

    def continue_top(self):
        if self.entries:
            self.host.open_entry(self.entries[0])
        else:
            self.host.import_now()

    def populate(self,*_):
        self.serial+=1
        self.views={}
        while self.cards.count():
            item=self.cards.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()
        for i in range(5):
            self.cards.setColumnStretch(i,0)
        self.columns=self.ncols()
        for i in range(self.columns):
            self.cards.setColumnStretch(i,1)
        entries=[]
        query=self.query.text().strip().casefold()
        for e in sorted(self.entries,key=lambda x:not x.get('pin')):
            if query not in (e['title']+' '+e.get('tag','')).casefold():
                continue
            if self.tags.currentIndex()>0 and e.get('tag')!=self.tags.currentText():
                continue
            done=len(e.get('learned',[]))
            if not (True,e.get('pin'),e.get('updated_by_user') and done<e['count'],
                    not e.get('updated_by_user'),done>=e['count'])[self.filter.currentIndex()]:
                continue
            entries.append(e)
        self.count.setText(str(len(entries)))
        self.empty.setVisible(not entries)
        self.empty.setText('还没有课程，导入后会自动加入这里。' if not self.entries else '没有符合条件的节目')
        jobs=[]
        for j,e in enumerate(entries):
            tile,box=panel(12,9)
            cover=Landscape(int(e['folder'].name[:4],16)%15)
            cover.setFixedHeight(132)
            cover.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
            cover.setCursor(Qt.PointingHandCursor)
            cover.mouseReleaseEvent=lambda event,entry=e:self.host.open_entry(entry) if event.button()==Qt.LeftButton else None
            face=QVBoxLayout(cover)
            face.setContentsMargins(10,10,10,10)
            tag=e.get('tag') or ('视频' if e.get('source') and not e.get('audio') else '音频')
            row(face,label(('★  ' if e.get('pin') else '') + tag,'badge'),None)
            face.addStretch()
            row(face,None,label(stamp(e['length']),'badge'))
            box.addWidget(cover)
            name=button('',lambda _,entry=e:self.host.open_entry(entry),'ghost')
            name.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
            name.setStyleSheet('QPushButton {text-align:left;font-size:16px;font-weight:700;color:#242445;padding:3px 0}')
            name.setToolTip(e['title'])
            def fit(event,b=name,title=e['title']):
                b.setText(b.fontMetrics().elidedText(title,Qt.ElideRight,max(40,b.width()-6)))
            name.resizeEvent=fit
            more=button('',None,'ghost','menu')
            more.setToolTip('管理节目')
            more.clicked.connect(lambda _,item=e,b=more:self.manage(item,b))
            row(box,name,more,gap=3).setStretch(0,1)
            learned=len(e.get('learned',[]))
            pos=min(e.get('position',0),e['length'])
            row(box,label(f"已学 {learned} / {e['count']} 句",'muted'),None,
                label(f'播放 {int(pos*100/max(1,e["length"]))}%','muted'))
            bar=QProgressBar()
            bar.setRange(0,max(1,e['length']))
            bar.setValue(int(pos))
            bar.setFixedHeight(4)
            bar.setTextVisible(False)
            box.addWidget(bar)
            self.cards.addWidget(tile,j//self.columns,j%self.columns)
            path=e.get('source','')
            if path and not e.get('audio') and not path.startswith(('\\\\','//')):
                self.views.setdefault(path,[]).append(cover)
                if path in self.covers:
                    self.thumbnail(self.serial,path,self.covers[path])
                else:
                    jobs.append(path)
        if jobs:
            threading.Thread(target=self.frames,args=(self.serial,jobs),daemon=True).start()

    def frames(self,serial,jobs):
        import av
        for path in jobs:
            if self.serial!=serial:
                return
            try:
                if not Path(path).is_file():
                    continue
                with av.open(path,options={'protocol_whitelist':'file'}) as media:
                    if not media.streams.video:
                        continue
                    if media.duration:
                        media.seek(int(media.duration*.27))
                    frame=next(media.decode(video=0)).reformat(width=540,height=304,format='rgb24')
                    buf=frame.planes[0]
                    raw=bytes(buf)
                    img=QImage(raw,540,304,buf.line_size,QImage.Format_RGB888).copy()
                self.images.emit(serial,path,img)
            except Exception:
                continue

    def thumbnail(self,serial,path,img):
        if self.serial!=serial:
            return
        if len(self.covers)>=64 and path not in self.covers:
            self.covers.pop(next(iter(self.covers)))
        self.covers[path]=img
        for cover in self.views.get(path,[]):
            cover.photo=img
            cover.pix=None
            cover.update()

    @staticmethod
    def legacy(e):
        return not e.get('renamed') and reference(e['title'])

    def resolve_titles(self):
        pending=[e for e in self.entries if self.legacy(e)]
        if not pending or self.fetching or not self.host.available():
            return
        if QMessageBox.question(self,'补全原标题',f'为 {len(pending)} 期节目读取标题？如本地无标题，仅向对应平台查询公开编号，不发送字幕、路径或账号资料。原文件不改名。')!=QMessageBox.Yes:
            return
        self.fetching=True
        self.fetch_names.setEnabled(False)
        self.host.status.setText('正在补全节目名称…')
        def lookup():
            seen={}
            for entry in pending:
                source=entry.get('source','')
                ref=self.legacy(entry)
                if not ref:continue
                title=local_title(source) if source and Path(source).is_file() else ''
                if not title:
                    if ref not in seen:seen[ref]=platform_title(ref)
                    title=seen[ref]
                if title:self.resolved.emit(entry,title)
            self.resolved.emit(None,'')
        threading.Thread(target=lookup,daemon=True).start()

    def rename_legacy(self,entry,title):
        if entry is None:
            self.fetching=False
            self.fetch_names.setEnabled(True)
            self.refresh()
            self.host.status.setText('已更新能读取到的标题，未匹配的节目保留原名。')
            return
        try:
            from courses import read
            current=read(entry['folder']/'course35.json',{})
            if current.get('renamed') or current.get('title',entry['title'])!=entry['title']:
                return
            update_info(entry['folder'],dict(title=title,from_platform=True))
            if self.host.lesson_dir==entry['folder']:
                self.host.info['title']=title
                self.host.program_name.setText(title)
                self.host.program_name.setToolTip(title)
        except (OSError,ValueError):
            self.host.status.setText('节目资料未能保存，原文件保留。')

    def manage(self,e,b):
        menu=QMenu(self)
        rename=menu.addAction('修改名称')
        pin=menu.addAction('取消置顶' if e.get('pin') else '置顶节目')
        tag=menu.addAction('设置分类')
        link=menu.addAction('重新关联原片')
        records={}
        if e.get('variants'):
            menu.addSeparator()
            versions=menu.addMenu('学习记录  ·  '+str(len(e['variants']))+' 份')
            for index,entry in enumerate(e['variants'],1):
                kind='视频' if entry.get('source') and not entry.get('audio') else '音频'
                if entry.get('clean'):
                    kind+=' · 分离人声'
                pos=stamp(entry.get('position',0))
                progress=len(entry.get('learned',[]))
                action=versions.addAction(f"{index}   {kind}    {pos}    已学 {progress} / {entry['count']} 句")
                action.setToolTip(entry['title'])
                records[action]=entry
        act=menu.exec(b.mapToGlobal(b.rect().bottomLeft()))
        if act in records:
            self.host.open_entry(records[act])
            return
        changes={}
        if act in (rename,tag):
            key='title' if act==rename else 'tag'
            value,ok=QInputDialog.getText(self,act.text(),'节目名称' if key=='title' else '分类名称，留空可清除',text=e.get(key,''))
            if not ok or (not value.strip() and key=='title'):
                return
            changes[key]=value.strip()[:100 if key=='title' else 12]
            if key=='title':changes['renamed']=True
        elif act==pin:
            changes['pin']=not e.get('pin')
        elif act==link:
            path=QFileDialog.getOpenFileName(self,'请选择时间轴一致的原片','','媒体文件 (*.mp4 *.mkv *.mov *.webm *.avi *.mp3 *.wav *.m4a *.flac)')[0]
            if not path:
                return
            changes.update(source=path,audio=False)
        else:
            return
        try:
            update_info(e['folder'],changes)
            if act==link and self.host.db_path.exists():
                with self.host.connect_cards() as db:
                    db.execute('UPDATE cards SET source=? WHERE lesson=?',(path,e['folder'].name))
                db.close()
            self.refresh()
        except Exception:
            QMessageBox.warning(self,'节目库','保存失败，请检查文件是否被占用。')


    def build_search(self):
        self.search_page,v=panel(26,14)
        v.addWidget(label('全节目台词搜索','title'))
        self.text=QLineEdit()
        self.text.addAction(icon('search',IRIS),QLineEdit.LeadingPosition)
        self.text.setPlaceholderText('输入日语、中文或原形，例如 食べる')
        self.text.returnPressed.connect(self.search)
        self.forms=Check('包含原形匹配')
        self.forms.setChecked(True)
        row(v,self.text,self.forms,button('搜索例句',self.search,'go'))
        self.message=label('搜索本机课程，双击例句回听原声。','muted')
        v.addWidget(self.message)
        self.hits=QListWidget()
        self.hits.itemDoubleClicked.connect(lambda _:self.play_match())
        v.addWidget(self.hits,1)
        row(v,button('停止搜索',self.stopped_search),None,button('回听选中句',self.play_match,'go','play'))

    def stopped_search(self):
        self.stopped.set()

    def search(self):
        phrase=self.text.text().strip()
        if not phrase:
            return
        self.stopped_search()
        self.run_id+=1
        self.stopped=threading.Event()
        self.result_set=[]
        self.hits.clear()
        self.message.setText('正在搜索本地课程…')
        args=(self.run_id,phrase,self.forms.isChecked(),self.stopped)
        threading.Thread(target=self.lookup,args=args,daemon=True).start()

    def lookup(self,seq,phrase,forms,stop):
        chunk=[]
        try:
            entries,_=scan(self.home)
            for match in examples(entries,phrase,forms,stop):
                chunk.append(match)
                if len(chunk)==12:
                    self.results.emit(seq,chunk,'')
                    chunk=[]
            msg='已停止' if stop.is_set() else '搜索完成'
        except Exception:
            msg='部分内容无法搜索，请检查缓存或关闭原形匹配后重试'
        self.results.emit(seq,chunk,msg)

    def show_results(self,seq,chunk,msg):
        if seq!=self.run_id:
            return
        self.result_set.extend(chunk)
        for e,i,a,text,zh in chunk:
            self.hits.addItem(f"{stamp(a*1000)}    {text}"+ ('     /    '+zh if zh else '')+
                              f"\n{e['title']}    ·    第 {i+1} 句")
        if self.hits.currentRow()<0 and self.result_set:
            self.hits.setCurrentRow(0)
        self.message.setText(f"{msg or '正在查找'}   ·   {len(self.result_set)} 条   ·   最多显示 300 条，双击回听原声")

    def play_match(self):
        n=self.hits.currentRow()
        if 0<=n<len(self.result_set):
            e,i,*_=self.result_set[n]
            self.host.open_entry(e,i)
