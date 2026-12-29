"""Library and searchable concordance for cached programs."""
import threading
from pathlib import Path

from design import Choice, Check
from PySide6.QtCore import Qt, QTimer, Signal, QEvent
from PySide6.QtGui import QImage
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QScrollArea,
    QLineEdit, QProgressBar,
    QMenu, QInputDialog, QFileDialog, QMessageBox, QSizePolicy)

from media_title import local_title, platform_title, reference
from courses import update_info
from example_ui import ExampleRoom
from design import button, label, panel, row
from twilight import Landscape, icon, IRIS
from interaction import ProgramCover, ResumeLine


def stamp(ms):
    n=int(ms/1000)
    return (f'{n//3600}:' if n>=3600 else '')+f'{n//60%60:02d}:{n%60:02d}'


class Library(ExampleRoom, QWidget):
    decoded = Signal()
    resolved = Signal(object, str)
    images = Signal(int, object, QImage)
    results = Signal(int, object, str)
    indexed = Signal(int, object, int, int, object)

    def __init__(self, host, home):
        super().__init__()
        self.host, self.home = host, home
        self.skipped=0
        self.entries=[]
        self.serial=self.run_id=0
        self.covers={}
        self.decoded.connect(self.next_frames)
        self.pending_frames = self.window_rows = None
        self.decoding = False
        self.filtered = []
        self.tiles = {}
        self.stride = 260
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
        self.scroll=scroll=QScrollArea()
        self.repaint_delay = QTimer(self)
        self.repaint_delay.setSingleShot(True)
        self.repaint_delay.timeout.connect(self.draw_cards)
        scroll.verticalScrollBar().valueChanged.connect(lambda: self.repaint_delay.start(0))
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body.addWidget(scroll)
        view=QWidget()
        scroll.setWidget(view)
        v=QVBoxLayout(view)
        v.setContentsMargins(16,10,16,12)
        v.setSpacing(16)
        self.hero=Landscape(wide=True)
        self.hero.setFixedHeight(212)
        hero=QVBoxLayout(self.hero)
        hero.setContentsMargins(30,20,20,20)
        hero.setSpacing(6)
        self.kicker=label('','heroLabel')
        self.hero_title=label('','heroTitle')
        self.caption=label('','white')
        for widget in [self.kicker,self.hero_title,self.caption]:
            hero.addWidget(widget)
        self.progress=ResumeLine()
        hero.addWidget(self.progress)
        hero.addStretch()
        self.resume=button('继续学习', self.continue_top,'hero','play')
        row(hero,self.resume,None)
        v.addWidget(self.hero)
        self.count=label('','tag')
        self.count.setFixedHeight(24)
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
        self.board = QWidget()
        self.cards=QGridLayout(self.board)
        self.cards.setSpacing(16)
        v.addWidget(self.board)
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
        self.hero.setFixedHeight(max(182,min(224,self.height()//3)))
        if self.columns!=self.ncols():
            bar = self.scroll.verticalScrollBar()
            offset = bar.value() - self.board.y()
            # Reflow around the focused button, or the first visible program
            # when the user is scrolling without a keyboard selection.
            focus = self.host.focusWidget()
            anchor = focus.property('entryIndex') if focus else None
            if anchor not in self.tiles:
                anchor = max(0, offset // self.stride) * self.columns
            old = self.columns
            self.grid_shape()
            if old and bar.value() and offset >= 0 and anchor < len(self.filtered):
                # QScrollArea updates its range on the content widget's resize.
                # When narrowing the window the old maximum can clamp the new
                # offset before the last row has entered the wider scroll range.
                view = self.scroll.widget()
                view.layout().activate()
                if view.height() < view.minimumSizeHint().height():
                    view.resize(view.width(), view.minimumSizeHint().height())
                bar.setValue(self.board.y() + offset + (anchor // self.columns - anchor // old) * self.stride)
        self.banner()
        self.repaint_delay.start()

    def ncols(self):
        return max(2,min(5,(self.width()-26)//285))

    def refresh(self):
        entries, skipped=self.search_index.scan()
        self.entries=self.search_index.programs(entries)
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
        self.progress.setVisible(bool(self.entries))
        if self.entries:
            e=self.entries[0]
            pos=max(0,min(e.get('position',0),e['length']))
            self.progress.ratio=pos/max(1,e['length'])
            self.progress.update()
            self.kicker.setText('✦    继续上次的精听' if e.get('updated_by_user') else '✦    最近导入')
            title=e['title']
            self.caption.setText(f"{stamp(pos)}  /  {stamp(e['length'])}     ·     第 {e.get('row',0)+1} / {e['count']} 句     ·     已学 {len(e.get('learned',[]))} 句")
            self.resume.setText('  继续学习' if e.get('updated_by_user') else '  开始精听')
        else:
            self.kicker.setText('✦    HOSHI  RADIO')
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

    def showEvent(self, event):
        super().showEvent(event)
        self.arrange()
        self.draw_cards()

    def hideEvent(self, event):
        self.serial += 1
        self.pending_frames = None
        self.resize_delay.stop()
        self.repaint_delay.stop()
        self.window_rows = None
        super().hideEvent(event)

    def grid_shape(self):
        self.window_rows = None
        self.columns=self.ncols()
        for i in range(5):
            self.cards.setColumnStretch(i, int(i < self.columns))
        self.rows = (len(self.filtered) + self.columns - 1) // self.columns
        self.board.setVisible(bool(self.filtered))
        self.board.setFixedHeight(max(0, self.rows * self.stride - self.cards.spacing()))

    def populate(self,*_):
        self.serial += 1
        self.pending_frames = None
        self.views = {}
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
        self.filtered = entries
        self.drop_cards(0, 0)
        self.grid_shape()
        if self.sender() in (self.query, self.tags, self.filter):
            self.scroll.verticalScrollBar().setValue(0)
        if self.isVisible():
            self.repaint_delay.start()

    def drop_cards(self, start, end):
        # Keep overlapping widgets alive so scrolling does not steal keyboard focus.
        for i in list(self.tiles):
            if start <= i < end:
                continue
            tile = self.tiles.pop(i)
            if any(b.hasFocus() for b in tile.buttons):
                self.scroll.setFocus(Qt.OtherFocusReason)
            self.cards.removeWidget(tile)
            tile.hide()
            tile.deleteLater()

    def draw_cards(self):
        if not self.isVisible() or not self.filtered or self.host.retired:
            return
        # Margins represent the off-screen rows. The full scroll range is available
        # immediately, including Home/End and dragging directly to the last row.
        offset = self.scroll.verticalScrollBar().value() - self.board.y()
        first = min(self.rows - 1, max(0, offset // self.stride - 1))
        last = min(self.rows, max(first + 1, (offset + self.scroll.viewport().height()) // self.stride + 2))
        if self.window_rows == (first, last):
            return
        self.window_rows = first, last
        self.serial += 1
        self.views = {}
        self.pending_frames = None
        start = first * self.columns
        end = min(len(self.filtered), last * self.columns)
        self.drop_cards(start, end)
        self.cards.setContentsMargins(0, first * self.stride, 0, (self.rows - last) * self.stride)
        previous = self.filter
        jobs = set()
        for i in range(start, end):
            entry = self.filtered[i]
            tile = self.tiles.get(i)
            if tile is None:
                self.tiles[i] = tile = self.make_card(i, entry)
            else:
                self.cards.removeWidget(tile)
            self.cards.addWidget(tile, i // self.columns - first, i % self.columns)
            tile.show()
            for action in tile.buttons:
                QWidget.setTabOrder(previous, action)
                previous = action
            path = entry.get('source', '')
            if path and not entry.get('audio') and not path.startswith(('\\\\','//')):
                self.views.setdefault(path, []).append(tile.cover)
                if getattr(tile.cover, 'photo', None) is None:
                    if path in self.covers:
                        self.thumbnail(self.serial, path, self.covers[path])
                    else:
                        jobs.add(path)
        if jobs:
            self.pending_frames = self.serial, tuple(jobs)
            if not self.decoding:
                self.next_frames()

    def make_card(self, i, e):
        tile,box=panel(10,7,'program')
        pos=max(0,min(e.get('position',0),e['length']))
        name=button('',lambda _,entry=e:self.host.open_entry(entry),'ghost')
        name.setAccessibleName('打开节目 '+e['title'])
        cover=ProgramCover(int(e['folder'].name[:4],16)%15,name,stamp(pos) if pos else '')
        cover.setFixedHeight(132)
        cover.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
        face=QVBoxLayout(cover)
        face.setContentsMargins(10,10,10,10)
        tag=e.get('tag') or ('视频' if e.get('source') and not e.get('audio') else '音频')
        row(face,label(('★  ' if e.get('pin') else '') + tag,'badge'),None)
        face.addStretch()
        row(face,None,label(stamp(e['length']),'badge'))
        box.addWidget(cover)
        name.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
        name.setStyleSheet('QPushButton {text-align:left;font-size:16px;font-weight:700;color:#242445;padding:3px 0}')
        name.setToolTip(e['title'])
        def fit(event,b=name,title=e['title']):
            b.setText(b.fontMetrics().elidedText(title,Qt.ElideRight,max(40,b.width()-6)))
        name.resizeEvent=fit
        more=button('',None,'ghost','menu')
        more.setAccessibleName('管理节目 '+e['title'])
        more.setToolTip('管理节目')
        more.clicked.connect(lambda _,item=e,b=more:self.manage(item,b))
        row(box,name,more,gap=3).setStretch(0,1)
        learned=len(e.get('learned',[]))
        row(box,label(f"已学 {learned} / {e['count']} 句",'muted'),None,
            label(f'播放 {int(pos*100/max(1,e["length"]))}%','muted'))
        bar=QProgressBar()
        bar.setRange(0,max(1,e['length']))
        bar.setValue(int(pos))
        bar.setFixedHeight(4)
        bar.setTextVisible(False)
        box.addWidget(bar)
        tile.cover, tile.buttons = cover, (name, more)
        for action in tile.buttons:
            action.setProperty('entryIndex', i)
            action.installEventFilter(self)
        return tile

    def eventFilter(self, obj, event):
        if event.type() == QEvent.KeyPress and event.modifiers() == Qt.NoModifier:
            i = obj.property('entryIndex')
            if i in self.tiles and obj in self.tiles[i].buttons:
                page = self.columns * max(1, self.scroll.viewport().height() // self.stride)
                end = len(self.filtered) - 1
                target = {Qt.Key_Up: i - self.columns, Qt.Key_Down: i + self.columns,
                          Qt.Key_Left: i - 1, Qt.Key_Right: i + 1,
                          Qt.Key_Home: 0, Qt.Key_End: end,
                          Qt.Key_PageUp: i - page, Qt.Key_PageDown: i + page}.get(event.key())
                if target is not None:
                    self.focus_card(max(0, min(end, target)), int(obj == self.tiles[i].buttons[1]))
                    return True
                if event.key() in (Qt.Key_Enter, Qt.Key_Return):
                    if not event.isAutoRepeat():
                        obj.click()
                    return True
        return super().eventFilter(obj, event)

    def focus_card(self, i, action):
        top = self.board.y() + i // self.columns * self.stride
        bar = self.scroll.verticalScrollBar()
        bottom = top + self.stride - self.scroll.viewport().height()
        bar.setValue(max(bottom, min(top, bar.value())))
        self.draw_cards()
        self.tiles[i].buttons[action].setFocus(Qt.OtherFocusReason)

    def next_frames(self):
        pending, self.pending_frames = self.pending_frames, None
        self.decoding = bool(pending) and self.isVisible() and not self.host.retired
        if self.decoding:
            def render():
                try:
                    self.frames(*pending)
                finally:
                    if not self.host.retired:
                        self.decoded.emit()
            threading.Thread(target=render, daemon=True).start()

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
