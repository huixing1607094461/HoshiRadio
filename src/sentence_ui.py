"""Sentence selection, bookmarks and transcript filters in the listening studio."""
from contextlib import closing
import sqlite3
import time
import wave

from PySide6.QtCore import Qt, QItemSelection, QItemSelectionModel
from PySide6.QtWidgets import QMenu, QMessageBox, QInputDialog

from design import Choice, button, row
from examples352 import highlights, read_db
from passage import identity
from practice import tokenize
from review354 import hard_cards
import sentences as model


class SentenceTools:
    def __init__(self,w,layout):
        self.w = w
        self.job = None
        self.saved = {}
        self.locations = {}
        self.words = set()
        self.filter = Choice()
        self.filter.addItems(['全部台词','已学','未学','收藏','已有讲解','含生词','难句'])
        self.filter.currentIndexChanged.connect(lambda:w.filter(w.review.isChecked()))
        self.filter.setToolTip('含生词显示命中生词本中尚未掌握词条的台词。')
        self.smart = button('智能整句',self.suggest,'go')
        self.smart.setToolTip('根据停顿和日语衔接选中整句。按 Shift + ↑ / ↓ 调整范围。')
        self.star = button('收藏',lambda:self.save('save'),'ghost','save')
        self.star.setToolTip('收藏当前单句或整段，保留原声、译文和讲解 (A)')
        self.hard = button('标难',lambda:self.save('hard'))
        self.hard.setToolTip('标记或取消手动难句 (D)，标记后可在首页巩固')
        self.listing = button('已存 0',lambda:self.list_saved(),'ghost')
        self.more = button('更多',self.menu,'ghost')
        row(layout,self.filter,self.smart,self.star,self.hard,self.listing,None,self.more,gap=3)
        w.lines.restore_range = self.click_range
        w.lines.itemSelectionChanged.connect(self.selection_changed)

    def reset(self):
        self.job = None
        self.filter.blockSignals(True)
        self.filter.setCurrentIndex(0)
        self.filter.blockSignals(False)
        self.w.lines.brackets = {}
        self.locations.clear()
        self.saved.clear()
        self.words.clear()

    def selected(self):
        return tuple(sorted(i.row() for i in self.w.lines.selectedIndexes()))

    def valid(self):
        w = self.w
        rows = self.selected()
        if (not rows or w.lines.currentRow() not in rows or not w.lesson_dir
                or w.analyzing or w.processing or w.streaming or w.downloading):
            w.status.setText('请先打开已完成分析的课程，选中一行或连续多行。')
            return ()
        problem = w.passage.problem(rows)
        i = w.lines.currentRow()
        if not problem and i in w.cues and w.edit.text().strip()!=w.rows[i][1]:
            problem = '请先保存日文校正，再操作整句。'
        if problem:
            w.status.setText(problem)
            return ()
        return rows

    def select(self,rows):
        w = self.w
        if not rows or any(i not in w.cues or w.lines.item(i).isHidden() for i in rows):
            w.status.setText('范围内有隐藏的台词，请先取消筛选。')
            return False
        w.silence()
        w.lines.setCurrentRow(rows[0])
        first,last = (w.lines.model().index(i,0) for i in (rows[0],rows[-1]))
        w.lines.selectionModel().select(QItemSelection(first,last),QItemSelectionModel.ClearAndSelect)
        w.lines.scrollToItem(w.lines.item(rows[0]))
        w.lines.setFocus()
        w.today.read()
        return True

    def extend(self,direction):
        w = self.w
        rows = self.valid()
        if not rows:
            return
        at = w.lines.currentRow()
        anchor = rows[-1] if at==rows[0] else rows[0]
        dest = at+direction
        if dest not in w.cues:
            return
        if self.select(tuple(range(min(dest,anchor),max(dest,anchor)+1))):
            w.lines.setCurrentRow(dest,QItemSelectionModel.NoUpdate)

    def suggest(self):
        if not self.valid():
            return
        w = self.w
        at = w.lines.currentRow()
        start = max(0,at-4)
        lines = [(*w.bounds(i),w.rows[i][1]) for i in range(start,min(len(w.cues),at+5))]
        rows = tuple(start+i for i in model.suggest(lines,at-start))
        if self.select(rows):
            w.status.setText(f'本机建议第 {rows[0]+1}–{rows[-1]+1} 行。可拖选调整，再点收藏或标难。')

    def ask(self):
        w = self.w
        if self.job or not self.valid() or not w.available():
            return
        at = w.lines.currentRow()
        rows = tuple(range(max(0,at-4),min(len(w.cues),at+5)))
        key = identity(w,rows)
        cfg = w.reader.cfg()
        course = w.course
        if QMessageBox.question(w,'AI 辅助整句',
                f'仅发送第 {rows[0]+1}–{rows[-1]+1} 行日文和目标行号给当前讲解服务。'
                '云端可能计费。发送一次请求？',QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:
            return
        if course!=w.course or at!=w.lines.currentRow() or key!=identity(w,rows):
            return
        data = {'目标行':at+1,'台词':[[i+1,w.rows[i][1]] for i in rows]}
        self.job = model.BoundaryRequest(course,at,rows,key,data,cfg)
        w.tasks.put(self.job)
        w.status.setText('正在请求整句范围，切换选区将忽略结果。')

    def finish(self,job,rows):
        w = self.w
        if self.job is not job:
            return
        self.job = None
        if (job.course!=w.course or w.current_page()!='studio' or w.lines.currentRow()!=job.at
                or identity(w,job.rows)!=job.key or not self.valid()):
            return
        if not rows:
            w.status.setText('AI 未返回有效范围，已保留原选区。')
        elif self.select(rows):
            w.status.setText('已选中 AI 建议的范围，可手调后收藏。')

    def selection_changed(self):
        self.job = None
        rows = self.selected()
        manual = any(rows and loc==rows and self.saved[k]['manual'] for k,loc in self.locations.items())
        self.hard.setText('取消标难' if manual else '标难')

    def reload(self):
        w = self.w
        self.saved.clear()
        self.locations.clear()
        self.words.clear()
        w.lines.brackets = {}
        if w.lesson_dir and w.db_path.is_file():
            try:
                with read_db(w.db_path) as db:
                    self.index(db)
            except (sqlite3.Error,OSError,ValueError,TypeError):
                w.status.setText('整句记录无法读取，请检查收藏库。')
        missing = sum(not loc for loc in self.locations.values())
        self.listing.setText(f'待定位 {missing}' if missing else f'已存 {len(self.saved)}')
        self.listing.setToolTip('本期已收藏的整句。改稿或拆合后无法匹配时，可选中当前范围重新定位。')
        self.selection_changed()
        w.lines.viewport().update()
        if self.filter.currentIndex() in (3,6):
            for i in w.cues:
                hidden = w.review.isChecked() and not w.cues[i][-1] or not self.matches(i)
                w.lines.item(i).setHidden(hidden)
            if w.lines.currentRow()>=0 and w.lines.currentItem().isHidden():
                w.lines.setCurrentRow(next((i for i in w.cues if not w.lines.item(i).isHidden()),-1))

    def index(self,db):
        w = self.w
        pos = {w.key_at(i):i for i in w.cues}
        text = {i:w.rows[i][1] for i in w.cues}
        legacy = {(round(w.bounds(i)[0],3),text[i]):i for i in w.cues}
        hard_ids = hard_cards(db)
        for card,a,line,word in db.execute('SELECT id,a,line,word FROM cards WHERE lesson=? ORDER BY a',
                                           (w.lesson_dir.name,)):
            single = legacy.get((round(a,3),line))
            if word:
                if single is not None:
                    self.words.add(single)
                continue
            anchor,memo,manual = model.details(db,card)
            loc = model.locate(anchor,pos,text) if anchor else (() if single is None else (single,))
            hard = card in hard_ids
            self.saved[card] = dict(line=line,memo=memo,manual=manual,hard=hard)
            self.locations[card] = loc
            for i in loc:
                w.lines.brackets.setdefault(i,[]).append((card,i==loc[0],i==loc[-1],hard))

    def save(self,action):
        w = self.w
        rows = self.valid()
        if not rows:
            return False
        selected = next((k for k,loc in self.locations.items() if loc==rows),None)
        memo = None
        if action=='memo':
            memo,ok = QInputDialog.getMultiLineText(w,'整句笔记','和整句一起保存在本机',
                                                   self.saved.get(selected,{}).get('memo',''))
            if not ok or rows!=self.valid():
                return False
        key = identity(w,rows)
        first = rows[0]
        line = '\n'.join(w.rows[i][1] for i in rows)
        a,b = w.bounds(first)[0],w.bounds(rows[-1])[1]
        record = w.book.get(w.key_at(first),{})
        zh = record.get('passages',{}).get(key) or '\n'.join(w.zh[i] for i in rows if w.zh[i])
        note = (w.note_for(first) if len(rows)==1 else
                record.get('passage_notes',{}).get(key,{}).get(w.passage.depth.currentText(),''))
        try:
            with closing(w.connect_cards()) as db:
                if selected is not None and action!='save':
                    with db:
                        if action=='today':
                            db.execute("UPDATE cards SET due=min(due,?) WHERE id=?",(int(time.time()),selected))
                        else:
                            model.change(db,selected,memo=memo,toggle=action=='hard')
                    hard = model.details(db,selected)[2]
                else:
                    audio = model.clip(w.wav,a,b)
                    _,hard = model.save(db,w.lesson_dir.name,w.card_source,a,b,line,zh,note,audio,key,action,memo)
            self.reload()
            w.status.setText({'today':'已加入今日复习，保留原间隔','memo':'已保存整句和笔记',
                'hard':'已标难，可在首页巩固' if hard else '已取消手动标难，低分整句仍保留在难句本。'
                }.get(action,'整句已收藏，可点左侧连线还原。'))
            return True
        except (sqlite3.Error,ValueError,OSError,wave.Error,EOFError):
            w.status.setText('整句保存失败，请检查音频、字幕偏移和目录权限。')
            return False

    def restore(self,card):
        w = self.w
        loc = self.locations.get(card)
        if not loc:
            w.status.setText('原文已变化，旧收藏仍在。请选中正确范围，再点「待定位」重新关联。')
            return
        i = w.lines.currentRow()
        if i in w.cues and w.edit.text().strip()!=w.rows[i][1]:
            w.status.setText('请先保存日文校正。')
            return
        self.filter.setCurrentIndex(0)
        w.review.setChecked(False)
        if self.select(loc):
            follow = w.follow.isChecked()
            w.follow.setChecked(False)
            w.seek(round(w.bounds(loc[0])[0]*1000))
            w.follow.setChecked(follow)
            w.status.setText('已还原选段。按 R 回听，更多菜单可循环。')

    def relink(self,card):
        w = self.w
        rows = self.valid()
        if not rows:
            return
        if QMessageBox.question(w,'重新定位',
                f'将旧收藏关联到第 {rows[0]+1}–{rows[-1]+1} 行？保留原文、译文、笔记、存档音频和排期。',
                QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:
            return
        try:
            with closing(w.connect_cards()) as db,db:
                model.change(db,card,anchor=identity(w,rows))
            self.reload()
            self.restore(card)
        except (sqlite3.Error,ValueError):
            w.status.setText('重新定位失败，旧收藏已保留。')

    def click_range(self,ids):
        if len(ids)==1:
            self.restore(ids[0])
        else:
            self.list_saved(ids)

    def list_saved(self,ids=None):
        menu = QMenu(self.w)
        for card in ids or self.saved:
            data,loc = self.saved[card],self.locations[card]
            prefix = f'{loc[0]+1}–{loc[-1]+1}' if loc else '重新定位'
            text = data['line'].replace('\n',' ').replace('&','&&')[:40]
            fn = self.restore if loc else self.relink
            item = menu.addAction(('◆ ' if data['hard'] else '')+prefix+'   '+text)
            item.triggered.connect(lambda _,k=card,f=fn:f(k))
        if not self.saved:
            menu.addAction('本期暂无收藏，按 A 保存当前选段').setEnabled(False)
        menu.exec(self.listing.mapToGlobal(self.listing.rect().bottomLeft()))

    def menu(self):
        w = self.w
        menu = QMenu(w)
        for title,func in [('回听   R',lambda:w.play()),('循环选段',lambda:w.play(True)),
                           ('停止回听',w.silence),('整句笔记…',lambda:self.save('memo')),
                           ('加入今日复习',lambda:self.save('today')),('AI 辅助整句…',self.ask),
                           ('打开难句本',self.open_book)]:
            menu.addAction(title,func)
        menu.exec(self.more.mapToGlobal(self.more.rect().bottomLeft()))

    def open_book(self):
        import review354
        self.w.switch('review')
        if self.w.current_page()=='review':
            self.w.collection.choose_mode(review354.HARD)

    def matches(self,i):
        w,mode = self.w,self.filter.currentIndex()
        if not mode:
            return True
        if i not in w.cues:
            return False
        if mode in (1,2):
            return (w.key_at(i) in w.saved_marks)==(mode==1)
        if mode==3:
            return i in self.words or i in w.lines.brackets
        if mode==4:
            return bool(w.note_for(i) or i in self.explained)
        if mode==5:
            if not w.tokenizer or not self.vocab:
                return False
            keys = []
            words = tokenize(w.tokenizer,w.rows[i][1],w.gloss,keys,[])
            return bool(highlights(words,keys,self.vocab))
        return any(item[3] for item in w.lines.brackets.get(i,()))

    def prepare_filter(self):
        w = self.w
        if self.filter.currentIndex()==4:
            self.explained = set()
            pos = {w.key_at(i):i for i in w.cues}
            text = {i:w.rows[i][1] for i in w.cues}
            for record in w.book.values():
                for key,notes in record.get('passage_notes',{}).items():
                    if any(notes.values()):
                        try:
                            self.explained.update(model.locate(key,pos,text))
                        except ValueError:
                            continue
        if self.filter.currentIndex()==5:
            self.vocab = {k:v for k,v in w.saved_words.items() if v!='已掌握'}
