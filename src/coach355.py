"""Explicit, serial explanation batches and per-line history."""
from collections import deque
from html import escape
from urllib.parse import urlsplit

from PySide6.QtCore import Qt, QSignalBlocker
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QProgressBar,
                               QMessageBox, QTextBrowser, QSizePolicy, QTabWidget, QListWidget, QListWidgetItem)
from design import Choice, Percent, panel, row, label, button
from notes355 import DEPTHS, versions, plan, usage_label


class NoteDesk(QDialog):
    def __init__(self,w):
        super().__init__(w)
        self.w = w
        self.setAttribute(Qt.WA_DontShowOnScreen, w.testAttribute(Qt.WA_DontShowOnScreen))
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
        self.stop = button('停止后续请求',self.cancel)
        self.stop.setToolTip('只停止尚未发出的批量请求，保留当前请求的结果。')
        self.cancel_all = button('取消当前及后续', self.cancel_current)
        self.cancel_all.setToolTip('停止逐句和批量讲解，丢弃还未采用的回答。已发请求仍可能计费。')
        row(v,label('批量讲解','head'),None,self.stop,self.cancel_all,label('讲解深度','muted'),self.depth)
        row(v,label('第'),self.first,label('至'),self.last,label('句'),None,self.run)
        self.preview_text = label('','muted')
        self.preview_text.setWordWrap(True)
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
        self.tabs = QTabWidget()
        root.addWidget(self.tabs, 1)
        box,v = panel(12,7)
        self.tabs.addTab(box,'本期任务')
        self.jobs = QListWidget()
        self.jobs.setAccessibleName('本期每句的最近一次讲解任务，空格勾选可重试的失败句')
        self.jobs.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.jobs.setTextElideMode(Qt.ElideRight)
        self.jobs.setUniformItemSizes(True)
        self.jobs.setStyleSheet('QListWidget::indicator:unchecked {border:1px solid #8188a5;border-radius:2px}')
        self.jobs.itemChanged.connect(self.update_retry)
        self.task_hint = label('', 'muted')
        self.task_hint.setWordWrap(True)
        self.retry = button('重试勾选的失败句',lambda:self.begin(True))
        self.retry.setAutoDefault(False)
        row(v,self.task_hint,self.retry).setStretch(0,1)
        v.addWidget(self.jobs,1)
        box,v = panel(12,7)
        self.tabs.addTab(box,'讲解历史')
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
        row(root,label('关闭面板后任务继续。已发请求无法撤回，取消或重试仍可能计费。','hint'),
            None,button('返回精听室',self.accept))
        self.reset()
        for field in (w.model,w.url,w.key):
            field.textChanged.connect(self.cancel)

    def reset(self):
        self.ticket = None
        self.running = False
        self.retry_tickets = {}
        self.unsent = {}
        self.cancel_requested = None
        self.confirming = False
        self.jobs.clear()
        self.queue = deque()
        self.pending = None
        self.feature = '批量'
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
        self.tabs.setCurrentIndex(int(not self.jobs.count() and bool(self.history)))
        self.exec()

    def checked(self):
        return {item.data(Qt.UserRole): item.data(Qt.UserRole+1)
                for item in (self.jobs.item(i) for i in range(self.jobs.count()))
                if item.checkState() == Qt.Checked}

    def retry_valid(self, selected):
        return selected and all(self.w.can_retry(i) and self.w.note_jobs[i].ticket == ticket
                                for i,ticket in selected.items())

    def update_retry(self):
        count = len(self.checked())
        self.retry.setEnabled(bool(count and not self.ticket and not self.running))
        if count:
            text = f'已勾选 {count} 句。超时后重试可能重复计费。'
        elif self.jobs.count():
            text = '每句仅显示最近一次任务。勾选失败句后可重试。'
        else:
            text = '本期暂无任务。单句、自动逐句和批量讲解的状态会显示在这里。'
        self.task_hint.setText(text)

    def show_jobs(self):
        w = self.w
        selected = self.checked()
        rows = {i: (job.state, job.feature, job.line, job.error) for i,job in w.note_jobs.items()}
        for i,line in self.unsent.items():
            rows.setdefault(i, ('已取消', '批量', line, '未发送'))
        for i,line in self.queue:
            feature = w.note_jobs[i].feature if i in self.retry_tickets and i in w.note_jobs else self.feature
            rows[i] = ('等待中', feature, line, '')
        self.running = any(state in ('等待中','请求中') for state, *_ in rows.values())
        self.cancel_all.setVisible(self.running)
        current = self.jobs.currentRow()
        scroll = self.jobs.verticalScrollBar().value()
        with QSignalBlocker(self.jobs):
            self.jobs.clear()
            for i,(state,feature,line,error) in sorted(rows.items()):
                retryable = state == '失败' and w.can_retry(i)
                if state == '失败' and not retryable:
                    error = '内容已变化，请重新核对。'
                text = '　'.join(x for x in (f'第 {i+1} 句', state, feature, error, ' '.join(line.split())) if x)
                item = QListWidgetItem(text)
                item.setData(Qt.UserRole,i)
                item.setToolTip('<span>' + escape(text) + '</span>')
                if retryable:
                    ticket = w.note_jobs[i].ticket
                    item.setData(Qt.UserRole+1, ticket)
                    item.setCheckState(Qt.Checked if selected.get(i) == ticket else Qt.Unchecked)
                else:
                    item.setFlags(item.flags() & ~Qt.ItemIsUserCheckable)
                self.jobs.addItem(item)
            self.jobs.setCurrentRow(current)
            self.jobs.verticalScrollBar().setValue(scroll)
        self.update_retry()

    def batch_plan(self):
        w = self.w
        jobs, saved, flagged = plan(w, range(self.first.value()-1, self.last.value()))
        # Starting a new range must not silently resend a failed request.
        fresh = [(i,line) for i,line in jobs if not (
                 (old := w.note_jobs.get(i)) and old.state == '失败' and old.line == line)]
        return fresh, saved, flagged, len(jobs) - len(fresh)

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
            jobs,saved,flagged,failed = self.batch_plan()
            msg = f'预计请求 {len(jobs)} 次    ·    跳过已讲解 {saved} 句    ·    待核对或空白 {flagged} 句'
            if failed:
                msg += f'    ·    失败 {failed} 句需在「本期任务」勾选'
            self.run.setEnabled(bool(jobs) and not self.ticket and not self.running)
        self.preview_text.setText(msg)

    def begin(self,retry=False):
        w = self.w
        if (self.ticket or self.confirming or (not retry and (not w.lesson_dir or not w.cues))
                or w.streaming or w.analyzing or w.retired or w.account_page.frozen or not w.available()):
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
        selected = self.checked() if retry else {}
        if retry:
            if not self.retry_valid(selected):
                self.show_jobs()
                self.detail.setText('请勾选仍可重试的失败句。原文或讲解变动后需重新核对。')
                return
            jobs = [(i,w.rows[i][1]) for i in selected]
        else:
            jobs = self.batch_plan()[0]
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
        action = f'第 {self.first.value()} 至 {self.last.value()} 句'
        notice = '已保存和待核对的台词将跳过。'
        if retry:
            numbers = '、'.join(str(i+1) for i in list(selected)[:12])
            action = '仅重试勾选的失败句（' + numbers + ('…' if len(selected)>12 else '') + '）'
            notice = '原请求可能已处理。重试会重复发送，可能重复计费。成功后旧讲解仍留在历史中。'
        question = (f'{action}，以「{self.depth.currentText()}」模式向 {host} 的 {cfg[1]} 发送 {len(jobs)} 次请求？\n\n'
                    '每次发送目标日文、前后各三句、中文参考、相关词条和已有通读摘要。'
                    '不发送音视频。云端可能按次计费。' + notice)
        def context():
            return (w.study_home, w.lesson_dir, w.course, w.lines.currentRow(), w.edit.text(),
                    self.depth.currentIndex(), self.first.value(), self.last.value())
        origin = context()
        self.confirming = True
        try:
            confirmed = QMessageBox.question(self,'确认重试' if retry else '确认批量讲解',
                                              question,QMessageBox.Yes|QMessageBox.No,QMessageBox.No)
        finally:
            self.confirming = False
        if confirmed != QMessageBox.Yes:
            return
        if (origin != context()
                or w.retired or w.account_page.frozen or w.reader.cfg() != cfg or not w.available()
                or (retry and (self.checked() != selected or not self.retry_valid(selected)))
                or (not retry and self.batch_plan()[0] != jobs)):
            self.show_jobs()
            self.detail.setText('课程、讲解或配置有变化，请重新核对后再确认。')
            return
        self.send_jobs(jobs, selected)

    def send_jobs(self, jobs, selected, feature='批量'):
        from resume_ai465 import begin
        self.pending = begin(self.w, feature, (i for i,_ in jobs))
        self.feature = feature
        self.tabs.setCurrentIndex(0)
        self.retry_tickets = selected
        self.cancel_requested = None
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
            self.active_index = i
            if self.retry_tickets:
                if w.can_retry(i) and w.note_jobs[i].ticket == self.retry_tickets[i]:
                    self.ticket = w.ask(i,False,retry=True,pending=self.pending)
            elif i in w.cues and w.rows[i][1]==line and not w.note_for(i) and not w.cues[i][-1]:
                self.ticket = w.ask(i,False,feature=self.feature,pending=self.pending)
            if not self.ticket:
                if self.pending:
                    self.pending.finish(i)
                self.reason = '台词或讲解已变更，请重新核对'
        if self.reason:
            self.drop_queue()
        self.refresh()
        w.status.setText(self.result.text())

    def cancel(self,*_):
        if self.ticket:
            self.reason = '已停止后续请求'
            self.drop_queue()
            self.show_jobs()
            self.stop.setEnabled(False)
            self.detail.setText('等待当前请求结束，此后不再发送。')

    def drop_queue(self):
        if self.pending:
            for i,_ in self.queue:
                self.pending.finish(i)
        self.unsent.update(self.queue)
        self.queue.clear()

    def cancel_current(self):
        if not self.running:
            return
        self.cancel_requested = self.ticket
        self.w.cancel_notes()
        if self.ticket:
            self.reason = '已取消当前及后续讲解'
        self.refresh()

    def record_result(self,i,ticket,ok,tokens,valid):
        if self.ticket!=ticket:
            if self.isVisible():
                self.refresh()
            return
        if not valid and ticket == self.cancel_requested:
            self.reason = '已取消当前及后续讲解'
        elif not valid:
            self.reason = '原文已修改，已丢弃过期结果并停止后续请求'
        elif ok:
            self.counts.append(tokens)
            if self.w.book_dirty:
                self.reason = '本地保存失败，已暂停发送，请检查目录权限'
        else:
            self.failed.append((i,ticket[2]))
            if self.feature == '自动逐句':
                self.reason = '自动讲解失败，已停止后续请求'
        self.advance()

    def refresh(self):
        busy = bool(self.ticket)
        self.show_jobs()
        for widget in (self.first,self.last,self.depth,self.w.depth):
            widget.setEnabled(not busy)
        self.stop.setVisible(busy)
        self.stop.setEnabled(busy and not self.reason)
        if busy:
            self.run.setEnabled(False)
            self.preview_text.setText(f'本批已确认 {self.total} 次请求    ·    尚有 {len(self.queue)} 句等待发送')
        else:
            self.preview()
        done = len(self.counts)+len(self.failed)
        self.bar.setRange(0,max(1,self.total))
        self.bar.setValue(done)
        if self.total:
            if busy and self.ticket == self.cancel_requested:
                title = '已取消，等待当前请求结束'
            elif busy:
                title = f'正在讲解第 {self.active_index+1} 句'
            else:
                title = '已停止' if self.reason else '批量讲解完成'
            self.result.setText(f'{title}    {done} / {self.total}    ·    成功 {len(self.counts)}    ·    失败 {len(self.failed)}')
            errors = '、'.join(str(i+1) for i,_ in self.failed[:12])
            if len(self.failed)>12:
                errors += '…'
            self.detail.setText('  ·  '.join(x for x in (self.reason,usage_label(self.counts),
                                '失败句号 '+errors if errors else '') if x))
        else:
            self.result.setText('选择台词范围，确认后开始')
            self.detail.setText('使用节目中的原始序号。每句完成后自动保存，已有版本可在「讲解历史」对比。')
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
        self.show_jobs()
        self.load_history()
        self.tip.setText('已切换讲解，未发起请求。' if not w.book_dirty else '本地写入失败，将重试保存。')
