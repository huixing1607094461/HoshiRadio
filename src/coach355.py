"""Explicit, serial explanation batches and per-line history."""
from collections import deque
from urllib.parse import urlsplit

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QProgressBar,
                               QMessageBox, QTextBrowser, QSizePolicy)
from design import Choice, Percent, panel, row, label, button
from notes355 import DEPTHS, versions, plan, usage_label


class NoteDesk(QDialog):
    def __init__(self,w):
        super().__init__(w)
        self.w = w
        self.setWindowTitle('讲解管理')
        self.resize(760,610)
        root = QVBoxLayout(self)
        root.setContentsMargins(20,18,20,18)
        root.setSpacing(12)
        self.usage = label('','muted')
        row(root,label('讲解管理','title'),None,self.usage)
        box,v = panel(16,9)
        root.addWidget(box)
        self.first,self.last = Percent(),Percent()
        for field in (self.first,self.last):
            field.setMinimum(1)
            field.setMinimumWidth(84)
            field.valueChanged.connect(self.preview)
        self.depth = Choice()
        self.depth.addItems(DEPTHS)
        self.depth.setCurrentIndex(w.depth.currentIndex())
        self.depth.currentIndexChanged.connect(w.depth.setCurrentIndex)
        w.depth.currentIndexChanged.connect(self.depth.setCurrentIndex)
        self.run = button('开始批量讲解',lambda:self.begin(),'go')
        self.retry = button('重试失败句',lambda:self.begin(True))
        self.stop = button('停止后续请求',self.cancel)
        row(v,label('批量讲解','head'),None,label('讲解深度','muted'),self.depth)
        row(v,label('第'),self.first,label('至'),self.last,label('句'),None,self.retry,self.stop,self.run)
        self.preview_text = label('','muted')
        v.addWidget(self.preview_text)
        self.bar = QProgressBar()
        self.bar.setFixedHeight(6)
        self.bar.setTextVisible(False)
        v.addWidget(self.bar)
        self.result = label('','head')
        self.result.setWordWrap(True)
        v.addWidget(self.result)
        self.detail = label('','hint')
        self.detail.setWordWrap(True)
        v.addWidget(self.detail)
        box,v = panel(16,9)
        root.addWidget(box,1)
        self.heading = label('','head')
        self.pick = Choice()
        self.pick.setMinimumContentsLength(12)
        self.pick.setSizeAdjustPolicy(Choice.AdjustToMinimumContentsLengthWithIcon)
        self.pick.currentIndexChanged.connect(self.compare)
        self.restore = button('使用此版',self.use_version)
        row(v,self.heading,self.pick,self.restore).setStretch(1,1)
        cols = QHBoxLayout()
        cols.setSpacing(12)
        v.addLayout(cols,1)
        self.current,self.past = QTextBrowser(),QTextBrowser()
        for title,view in (('当前讲解',self.current),('历史讲解',self.past)):
            col = QVBoxLayout()
            cols.addLayout(col,1)
            col.addWidget(label(title,'muted'))
            view.setMinimumHeight(105)
            view.setStyleSheet('QTextBrowser{padding:9px;background:#f6f6fc;border:none;border-radius:9px;font-size:15px}')
            col.addWidget(view,1)
        self.tip = label('','muted')
        self.tip.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        v.addWidget(self.tip)
        row(root,label('云端请求可能计费。关闭面板后任务会继续，已发出的请求无法撤回。','hint'),
            None,button('返回精听室',self.accept))
        self.reset()
        for field in (w.model,w.url,w.key):
            field.textChanged.connect(self.cancel)

    def reset(self):
        self.ticket = None
        self.queue = deque()
        self.failed = []
        self.counts = []
        self.total = 0
        self.reason = ''
        self.target = -1
        self.default_range = True
        self.history = []
        self.w.depth.setEnabled(True)

    def show_desk(self):
        w = self.w
        self.target = w.lines.currentRow()
        count = max(1,len(w.cues))
        for field in (self.first,self.last):
            field.blockSignals(True)
            field.setRange(1,count)
        if self.default_range:
            start = max(1,min(self.target+1,count))
            self.first.setValue(start)
            self.last.setValue(min(start+9,count))
            self.default_range = not bool(w.cues)
        for field in (self.first,self.last):
            field.blockSignals(False)
        self.refresh()
        if self.ticket:
            self.load_history()
        self.exec()

    def preview(self):
        w = self.w
        ready = bool(w.lesson_dir and w.cues and not w.streaming)
        a,b = self.first.value(),self.last.value()
        self.run.setEnabled(False)
        if not ready or b>len(w.cues):
            msg = '请先打开已完成分析的本地节目。'
        elif a>b:
            msg = '结束句不能早于开始句。'
        else:
            jobs,saved,flagged = plan(w,range(a-1,b))
            msg = f'预计请求 {len(jobs)} 次    ·    跳过已讲解 {saved} 句    ·    待核对或空白 {flagged} 句'
            self.run.setEnabled(bool(jobs) and not self.ticket)
        self.preview_text.setText(msg)

    def begin(self,retry=False):
        w = self.w
        if self.ticket or not w.lesson_dir or not w.cues or w.streaming or w.analyzing or not w.available():
            self.detail.setText('请先打开本地节目并等待分析、通读或其他请求结束。')
            return
        current = w.lines.currentRow()
        if current in w.cues and w.edit.text().strip()!=w.rows[current][1]:
            self.detail.setText('请先保存日文校正或还原编辑，再开始批量讲解。')
            return
        if w.book_dirty:
            w.save_book()
            if w.book_dirty:
                self.detail.setText('请检查课程目录权限，保存完成后重试。')
                return
        if retry:
            indices = [i for i,line in self.failed if i in w.cues and w.rows[i][1]==line]
        else:
            indices = range(self.first.value()-1,self.last.value())
        jobs,_,_ = plan(w,indices)
        if not jobs:
            self.detail.setText('没有可请求的台词。已保存、原文变更的失败句不会重试。')
            return
        cfg = w.reader.cfg()
        try:
            url = urlsplit(cfg[0])
            host = url.hostname
        except ValueError:
            host = None
        if (not host or not cfg[1] or url.username or
                not (url.scheme=='https' or url.scheme=='http' and host in ('localhost','127.0.0.1','::1'))
                or host=='api.deepseek.com' and not cfg[2]):
            self.detail.setText('请在「讲解设置」中检查接口、模型和密钥。')
            return
        action = '仅重试失败句' if retry else f'第 {self.first.value()} 至 {self.last.value()} 句'
        question = (f'{action}，以「{self.depth.currentText()}」模式向 {host} 的 {cfg[1]} 发送 {len(jobs)} 次请求？\n\n'
                    '每次发送目标日文、前后各三句、中文参考、相关词条和已有通读摘要。'
                    '不发送音视频。云端可能按次计费。已保存和待核对的台词将跳过。')
        if QMessageBox.question(self,'确认批量讲解',question,QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:
            return
        self.queue = deque(jobs)
        self.total = len(jobs)
        self.counts = []
        self.failed = []
        self.reason = ''
        self.advance()

    def advance(self):
        w = self.w
        self.ticket = None
        if self.queue and not self.reason:
            i,line = self.queue.popleft()
            if i not in w.cues or w.rows[i][1]!=line or w.note_for(i) or w.cues[i][-1]:
                self.reason = '台词已变更，请重新选择范围'
            else:
                self.active_index = i
                self.ticket = w.ask(i,False,feature='批量')
        self.refresh()
        w.status.setText(self.result.text())

    def cancel(self,*_):
        if self.ticket:
            self.reason = '已停止后续请求'
            self.stop.setEnabled(False)
            self.detail.setText('等待当前请求结束，此后不再发送。')

    def record_result(self,i,ticket,ok,tokens,valid):
        if self.ticket!=ticket:
            if self.isVisible():
                self.refresh()
            return
        if not valid:
            self.reason = '原文已修改，已丢弃过期结果并停止后续请求'
        elif ok:
            self.counts.append(tokens)
            if self.w.book_dirty:
                self.reason = '本地保存失败，已暂停发送，请检查目录权限'
        else:
            self.failed.append((i,ticket[2]))
        self.advance()

    def refresh(self):
        busy = bool(self.ticket)
        for widget in (self.first,self.last,self.depth,self.w.depth):
            widget.setEnabled(not busy)
        self.stop.setVisible(busy)
        self.stop.setEnabled(busy and not self.reason)
        self.retry.setVisible(bool(self.failed) and not busy)
        if busy:
            self.run.setEnabled(False)
            self.preview_text.setText(f'本批已确认 {self.total} 次请求    ·    尚有 {len(self.queue)} 句等待发送')
        else:
            self.preview()
        done = len(self.counts)+len(self.failed)
        self.bar.setRange(0,max(1,self.total))
        self.bar.setValue(done)
        if self.total:
            title = f'正在讲解第 {self.active_index+1} 句' if busy else ('已停止' if self.reason else '批量讲解完成')
            self.result.setText(f'{title}    {done} / {self.total}    ·    成功 {len(self.counts)}    ·    失败 {len(self.failed)}')
            errors = '、'.join(str(i+1) for i,_ in self.failed[:12])
            if len(self.failed)>12:
                errors += '…'
            self.detail.setText('  ·  '.join(x for x in (self.reason,usage_label(self.counts),
                                '失败句号 '+errors if errors else '') if x))
        else:
            self.result.setText('选择台词范围，确认后开始')
            self.detail.setText('使用节目中的原始序号。每句完成后自动保存，已有结果可在下方对比。')
        if not busy or (self.isVisible() and self.active_index==self.target):
            self.load_history()
        else:
            self.restore.setEnabled(False)

    def load_history(self):
        w,i = self.w,self.target
        usage = [v.get('tokens') for record in w.book.values() for v in record.get('versions355',[])]
        self.usage.setText('本期已保存讲解  ·  '+usage_label(usage))
        self.usage.setToolTip('仅统计成功保存的逐句讲解。旧版、校对、通读和未返回用量的请求不计入总数。')
        self.heading.setText(f'第 {i+1} 句' if i in w.cues else '讲解历史')
        record = w.book.get(w.key_at(i),{}) if i in w.cues else {}
        self.history = list(reversed(versions(record)))
        self.pick.blockSignals(True)
        self.pick.clear()
        selected = None
        for n,v in enumerate(self.history):
            same = v['line']==w.rows[i][1]
            active = same and v['text']==w.note_for(i)
            tag = '原文已修改' if not same else '当前' if active else '历史'
            self.pick.addItem(f"{tag}  ·  {v['depth']}  {v['at']}")
            if selected is None and not active:
                selected = n
        self.pick.setCurrentIndex(selected or 0)
        self.pick.blockSignals(False)
        self.compare()

    def compare(self,*_):
        w,i = self.w,self.target
        line = w.rows[i][1] if i in w.cues else ''
        note = w.note_for(i) if line else ''
        self.current.setPlainText(line+'\n\n'+(note or '暂无已保存讲解'))
        self.restore.setEnabled(False)
        if self.pick.currentIndex()<0:
            self.past.setPlainText('此处会保留每次成功生成的讲解。')
            self.tip.setText('选中课程台词后打开此面板，可对比和恢复讲解。')
            return
        v = self.history[self.pick.currentIndex()]
        self.past.setPlainText(v['line']+'\n\n'+v['text'])
        same = v['line']==line
        can_use = same and v['text']!=note and not self.ticket and not w.tasks.unfinished_tasks
        self.restore.setEnabled(can_use)
        msg = '可切换同一句的历史讲解，保留所有版本。' if same else '原文已修改。此版仅供对照，改回原句后可以使用。'
        self.tip.setText(msg+'    '+usage_label([v.get('tokens')]))

    def use_version(self):
        w,i = self.w,self.target
        if self.pick.currentIndex()<0 or self.ticket or not w.available() or i not in w.cues:
            return
        v = self.history[self.pick.currentIndex()]
        if v['line']!=w.rows[i][1] or not w.lesson_dir:
            return
        record = w.book[w.key_at(i)]
        record.setdefault('notes',{})[v['line']] = v['text']
        w.rows[i][2] = v['text']
        if i==w.lines.currentRow():
            w.note_visibility(w.edit.text())
            w.line_labels(i)
        w.save_book()
        self.load_history()
        self.tip.setText('已切换讲解，未发起请求。' if not w.book_dirty else '本地写入失败，将重试保存。')
