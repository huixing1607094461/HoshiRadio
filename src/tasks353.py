"""Live download queue and explicitly confirmed recovery of previous sessions."""
from dataclasses import dataclass
from pathlib import Path
import threading

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QApplication, QDialog, QVBoxLayout, QPlainTextEdit, QListWidget,
                               QLabel, QProgressBar, QWidget, QHBoxLayout, QSizePolicy)
from courses import read, write
from design import Choice, button, label, row
from download import parse_link, worker, TIERS
from downloads455 import DOWNLOADS, directory, video_name
from media_title import candidate
import taskstore465
import resume_download465


@dataclass
class Transfer:
    url: str
    dest: Path
    quality: int
    mode: int = 2
    auto_name: bool = True
    state: str = '等待'
    message: str = ''
    batch: bool = False
    stage: str = ''


class TaskDialog(QDialog):
    def __init__(self, host):
        super().__init__(host)
        self.setAttribute(Qt.WA_DontShowOnScreen, host.testAttribute(Qt.WA_DontShowOnScreen))
        self.host = host
        self.setWindowTitle('下载与分析任务')
        self.resize(690, 560)
        v = QVBoxLayout(self)
        v.setContentsMargins(22, 18, 22, 20)
        v.setSpacing(10)
        self.recovery_btn = button('中断恢复', self.recover)
        row(v, label('下载队列', 'title'), label('逐个保存 MP4', 'tag'), None, self.recovery_btn,
            button('打开目录', host.open_location, 'ghost'))
        self.links = QPlainTextEdit()
        self.links.setPlaceholderText('每行粘贴一个 B 站视频链接或 MP4 直链。仅下载有权保存的内容。')
        self.links.setMaximumHeight(94)
        v.addWidget(self.links)
        self.directory = QLabel()
        self.directory.setTextFormat(Qt.PlainText)
        self.directory.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.quality = Choice()
        self.quality.addItem('可用最高', 0)
        for q, name in TIERS.items():
            self.quality.addItem(name, q)
        row(v, self.directory, self.quality,
            button('加入队列', self.enqueue, 'go')).setStretch(0, 1)
        self.tip = label('批量任务仅下载。重启后可点「中断恢复」。MP4 直链须先在上方重新粘贴。', 'muted')
        self.tip.setWordWrap(True)
        v.addWidget(self.tip)
        self.summary = label('暂无任务', 'head')
        self.summary.setTextFormat(Qt.PlainText)
        v.addWidget(self.summary)
        self.list = QListWidget()
        self.list.setWordWrap(True)
        v.addWidget(self.list, 1)
        self.retry = button('重试 / 继续', self.retry_job)
        self.remove = button('移出列表', self.remove_job)
        self.study = button('导入精听', self.learn)
        self.pause = button('暂停', host.pause_task)
        self.cancel = button('取消当前', host.halt)
        row(v, self.retry, self.remove, self.study, None, self.pause, self.cancel, button('收起', self.hide))
        self.list.currentRowChanged.connect(self.controls)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.render)
        self.timer.setInterval(350)

    def showEvent(self, event):
        super().showEvent(event)
        self.quality.setCurrentIndex(max(0, self.quality.findData(self.host.preferred_quality)))
        self.render()
        self.timer.start()

    def hideEvent(self, event):
        self.timer.stop()
        super().hideEvent(event)

    def recover(self):
        if self.host.retired or self.host.account_page.frozen or self.host.archiving:
            return
        from recovery_ui465 import RecoveryDialog
        w = self.host
        if w.recovery_dialog is not None:
            w.recovery_dialog.raise_()
            return
        self.hide()
        w.recovery_dialog = dialog = RecoveryDialog(w)

        def finished(_):
            w.recovery_dialog = None
            dialog.deleteLater()
            if not w.retired:
                w.recovery_count()

        dialog.finished.connect(finished)
        dialog.open()

    def enqueue(self):
        h = self.host
        pending = {job.url for job in h.transfers if job.state in ('等待', '下载中', '已暂停')}
        added = 0
        invalid = []
        for text in self.links.toPlainText().splitlines():
            if not text.strip():
                continue
            try:
                url, name = parse_link(text)
            except ValueError:
                invalid.append(text)
                continue
            if url in pending:
                continue
            h.transfers.append(Transfer(url, h.location/name, self.quality.currentData(), batch=True))
            resume_download465.remember(h, h.transfers[-1])
            pending.add(url)
            added += 1
        self.links.setPlainText('\n'.join(invalid))
        self.tip.setText(f'新增 {added} 个任务，已跳过排队中的重复链接。'+
                         ('输入框中保留了无法识别的链接。' if invalid else '完成后可选中导入精听。'))
        if added:
            h.remember_download(self.quality.currentData())
            h.queue_timer.start()
            self.render()

    def selected(self):
        i = self.list.currentRow()
        return self.host.transfers[i] if 0 <= i < len(self.host.transfers) else None

    def controls(self, *_):
        item = self.selected()
        h = self.host
        self.retry.setEnabled(bool(item and item.state in ('失败', '已暂停', '已取消')))
        self.remove.setEnabled(bool(item and item is not h.transfer))
        self.study.setEnabled(bool(item and item.state == '完成' and h.start.isEnabled()))
        self.pause.setEnabled((h.downloading or h.analyzing) and not h.stop.is_set())
        self.pause.setText('继续分析' if h.analyzing and h.stop.paused.is_set() else '暂停')
        self.cancel.setEnabled(self.pause.isEnabled())

    def retry_job(self):
        item = self.selected()
        if item and item.state in ('失败', '已暂停', '已取消'):
            item.state, item.message = '等待', ''
            resume_download465.remember(self.host, item)
            self.host.queue_timer.start()
            self.render()

    def remove_job(self):
        i = self.list.currentRow()
        if i >= 0 and self.selected() is not self.host.transfer:
            removed = self.host.transfers.pop(i)
            if removed.state != '完成':
                taskstore465.drop(self.host.study_home, resume_download465.marker(removed))
            self.list.takeItem(i)
            self.render()

    def learn(self):
        item = self.selected()
        if item and item.state == '完成' and self.host.available():
            self.hide()
            self.host.source.setText(str(item.dest))
            self.host.begin()

    def render(self):
        h = self.host
        directory = str(h.location)
        self.directory.setText(self.directory.fontMetrics().elidedText(directory, Qt.ElideMiddle, max(130,self.directory.width())))
        self.directory.setToolTip(directory)
        if h.downloading:
            msg = h.download_panel.stage.text()+'   '+h.download_panel.detail.text()
        elif h.analyzing:
            msg = h.analysis_label.text()
        else:
            msg = '等待下载  '+str(sum(j.state=='等待' for j in h.transfers))+'   ·   已完成  '+str(
                sum(j.state=='完成' for j in h.transfers))
        self.summary.setText(msg)
        for i, item in enumerate(h.transfers):
            if self.list.count() <= i:
                self.list.addItem('')
            text = f'{i+1:02d}   {item.state}    {item.dest.name}'
            if item.message:
                text += '\n       '+item.message
            if self.list.item(i).text()!=text:
                self.list.item(i).setText(text)
        if self.list.currentRow()<0 and h.transfers:
            self.list.setCurrentRow(0)
        self.controls()


class TaskCenter:
    def init_tasks(self, home):
        self.preference_file = home/'preferences353.json'
        self.location = home / DOWNLOADS
        self.previous_download = None
        self.preferred_quality = 0
        try:
            prefs = read(self.preference_file, {})
            path = prefs.get('directory')
            if isinstance(path, str) and Path(path).is_absolute():
                self.previous_download = Path(path)
            if prefs.get('quality') in TIERS:
                self.preferred_quality = prefs['quality']
        except (ValueError, TypeError, OSError):
            pass
        self.transfers = []
        self.transfer = self.task_dialog = None
        self.analyzing = self.streaming = False
        self.queue_timer = QTimer(self)
        self.queue_timer.setInterval(450)
        self.queue_timer.timeout.connect(self.next_job)
        self.task_button = button('任务', self.show_tasks)
        self.recovery_dialog = None
        self.recovery_count()
        self.task_button.setToolTip('批量下载、暂停与重试')
        self.task_bar = QWidget()
        bar = QHBoxLayout(self.task_bar)
        bar.setContentsMargins(6, 0, 0, 0)
        self.analysis_label = label('', 'muted')
        self.analysis_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        bar.addWidget(self.analysis_label, 1)
        self.analysis_bar = QProgressBar()
        self.analysis_bar.setAccessibleName('当前阶段进度')
        self.analysis_bar.setFixedSize(130, 7)
        self.analysis_bar.setTextVisible(False)
        bar.addWidget(self.analysis_bar)
        self.pause_job = button('暂停', self.pause_task)
        bar.addWidget(self.pause_job)
        self.task_bar.hide()

    def remember_download(self, quality):
        self.preferred_quality = quality or 0
        try:
            write(self.preference_file, dict(directory=str(self.previous_download or self.location),
                                             quality=self.preferred_quality))
        except OSError:
            self.status.setText('本次可继续下载，画质偏好未保存')

    def recovery_count(self):
        count = len(taskstore465.records(self.study_home))
        self.task_button.setText(f'任务 · 待核对 {count}' if count else '任务')
        if self.task_dialog is not None:
            self.task_dialog.recovery_btn.setText(f'中断恢复 ({count})' if count else '中断恢复')

    def show_tasks(self):
        if self.task_dialog is None:
            self.task_dialog = TaskDialog(self)
        self.recovery_count()
        self.task_dialog.show()
        self.task_dialog.raise_()

    def next_job(self):
        if self.account_page.frozen or QApplication.activeModalWidget() or self.close_after or self.downloading or self.analyzing or self.archiving or self.checking_account:
            return
        job = next((j for j in self.transfers if j.state=='等待'), None)
        if not job:
            self.queue_timer.stop()
            self.task_button.setText('任务')
            return
        if (not self.start.isEnabled() or self.tasks.unfinished_tasks or self.reader.job
                or self.logging_in or not self.events.empty()):
            return
        if job.mode!=2 and not self.allow_switch():
            job.state = '已暂停'
            return
        self.start_transfer(job)

    def start_transfer(self, job):
        try:
            video_name(job.dest.name)
            if job.dest.parent != directory(self.study_home, create=True):
                raise ValueError
            if job.batch and job.dest.exists():
                job.dest = candidate(job.dest.parent, job.dest.stem)
        except (OSError, ValueError):
            job.state, job.message = '失败', '请检查文件名和本库下载目录权限后重试。'
            self.status.setText(job.message)
            return
        self.transfer = job
        resume_download465.remember(self, job)
        job.state = '下载中'
        self.download_mode = job.mode
        self.options = self.analysis_options()
        self.silence()
        self.switch('studio')
        self.focus_mode.setChecked(False)
        self.previous_page = self.stack.currentWidget()
        self.download_panel.waiting('正在准备下载…')
        self.stack.setCurrentWidget(self.download_panel)
        self.downloading = True
        self.busy(True)
        self.stop.transfer_stage = job.stage
        self.end.setText('取消下载')
        self.status.setText('准备下载 · '+job.dest.name)
        self.analysis_label.setText('下载中  ·  '+job.dest.name)
        self.analysis_label.setToolTip(job.dest.name)
        self.analysis_bar.setRange(0, 0)
        self.task_bar.show()
        self.pause_job.setText('暂停下载')
        self.pause_job.setEnabled(True)
        self.task_button.setText(f"任务 {sum(j.state in ('等待','下载中') for j in self.transfers)}")
        threading.Thread(target=worker, args=(job.url, job.dest, self.stop, self.emit, job.quality,
                         self.profile(), job.auto_name), daemon=True).start()

    def end_transfer(self, kind, value):
        job = self.transfer
        self.task_bar.hide()
        if not job:
            return
        if kind=='saved':
            taskstore465.drop(self.study_home, resume_download465.marker(job))
            job.state, job.dest = '完成', Path(value)
        elif self.stop.is_set():
            job.state = '已暂停' if getattr(self.stop,'keep',False) else '已取消'
            if job.state == '已取消':
                taskstore465.drop(self.study_home, resume_download465.marker(job))
        else:
            job.state, job.message = '失败', value
        self.transfer = None
        self.task_button.setText('任务')
        if not self.close_after:
            self.queue_timer.start()

    def pause_task(self):
        if self.downloading:
            self.stop.keep = True
            self.stop.set()
            self.pause_job.setEnabled(False)
            self.download_panel.waiting('正在暂停，保留可续传片段…')
        elif self.analyzing:
            if self.stop.paused.is_set():
                self.stop.paused.clear()
                self.pause_job.setText('暂停分析')
                self.status.setText('继续分析…')
            else:
                self.stop.paused.set()
                self.pause_job.setText('继续分析')
                self.status.setText('已请求暂停，当前计算结束后暂停。已加载台词可继续学习。')

    def task_progress(self, stage, done, total, count):
        self.analysis_bar.setRange(0, 100 if total else 0)
        self.analysis_bar.setValue(min(100,done*100//total) if total else 0)
        text = stage+(f'  {min(100,done*100//total)}%' if total else '')
        if count:
            text += f'    ·    {count} 句'
        if self.streaming:
            text += '    ·    已就绪部分可精听'
        self.analysis_label.setText(text)
        self.analysis_label.setToolTip(text)

    def transcript(self, wav, batch):
        if not self.analyzing or not batch or self.close_after:
            return
        if not self.streaming:
            self.streaming = True
            self.load(wav, batch, '边分析边学习', self.live_video, None, self.options[2], self.live_source)
            self.lines.setEnabled(True)
            self.status.setText('现在可以回听、查词和收藏，后续台词将自动追加。')
            return
        from captions351 import original
        from PySide6.QtGui import QColor
        try:
            edits = read(wav.with_name('edits.json'), {})
        except (OSError, ValueError):
            edits = {}
        first = len(self.cues)
        for row_data in original(batch, ['']*len(batch)):
            a, b, raw, flag, zh, key = row_data
            i = len(self.cues)
            self.timeline.append(row_data)
            self.starts.append(a)
            self.cues[i] = (a,b,raw,flag and key not in edits)
            record = self.book.get(key,{})
            text = edits.get(key,raw)
            self.zh.append(record.get('zh',zh))
            self.add('',text,record.get('notes',{}).get(text,''),auto=True)
            if self.cues[i][-1]:
                self.lines.item(i).setForeground(QColor('#b04915'))
            elif self.review.isChecked():
                self.lines.item(i).setHidden(True)
        self.refresh_times(first)

    def translations(self, start, values):
        if not self.streaming:
            return
        for i, value in enumerate(values,start):
            if i not in self.cues:
                continue
            self.timeline[i][4] = value
            if 'zh' not in self.book.get(self.key_at(i),{}):
                self.zh[i] = value
                self.lines.item(i).setToolTip(value)
                if self.lines.currentRow()==i:
                    self.help_line(i)
                    self.captions()

    def accept_lesson(self, value):
        wav, rows, mode, video, hints, clean, source = value
        if self.streaming and self.wav==wav and len(rows)==len(self.cues):
            self.translations(0, hints)
            if self.imported_title and not self.info.get('renamed'):
                self.info.update(title=self.imported_title,from_platform=True)
                self.program_name.setText(self.imported_title)
                self.program_name.setToolTip(self.imported_title)
                self.imported_title=''
                self.last_state=None
            self.checkpoint()
            self.status.setText(f'{mode}  ·  {len(rows)} 句  ·  分析完成')
            self.reader.loaded(True)
        else:
            self.streaming=False
            self.load(*value)

    def finish_analysis(self):
        if not self.analyzing:
            return
        self.task_bar.hide()
        self.analyzing = self.streaming = False
        if self.close_after:
            QTimer.singleShot(0, self.close)
