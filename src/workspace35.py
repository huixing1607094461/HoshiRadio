"""Library, player and notebook integration."""
import sqlite3
import threading
import time
from datetime import datetime
from pathlib import Path

from design import Choice, Check
from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtWidgets import *
from PySide6.QtMultimedia import QMediaPlayer

from design import STYLE, label, panel, row, button
from twilight import Emblem, icon, IRIS, INK
from shelf import Library
from interaction import Navigation
from review_ui import ReviewPage
from courses import read, write, content, update_info
from examples352 import Hit, validate
import archive35
from teaching_settings import TeachingSettings
from notes355 import DEPTHS, valid_record, remember
from recording import HOME
from resource_setup import present
from storage_paths import study_root
from passage import Passage, TranscriptList
from studio_layout import StudioLayout
from usage_ui362 import UsageDialog
from account_ui import AccountPage


class Workspace(StudioLayout):
    def layout35(self,reader_type,completion,app_version):
        # Keep the selected guest root across account switches. A caller passing
        # an isolated library explicitly must not pick up the installed profile.
        self.guest_home = self.guest_home or self.study_home or study_root(HOME)
        self.study_home = self.study_home or self.guest_home
        self.reverted_restore = archive35.recover(self.study_home)
        if QApplication.style().objectName().lower()!='fusion':
            QApplication.setStyle('Fusion')
        self.setObjectName('root')
        self.setStyleSheet(STYLE)
        size=self.screen().availableGeometry()
        self.resize(min(1330,size.width()-36),min(880,size.height()-66))
        self.book={}
        self.lesson_dir=None
        self.context_dialog=None
        self.question_level='N5'
        self.info={}
        self.imported_title=''
        self.resume_at=None
        self.processing=False
        self.archiving=False
        self.restore_preview=None
        self.last_state=None
        self.status=label('就绪','muted')
        self.status.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        self.status.setToolTip('查看当前任务状态')
        self.pending=label('','muted')
        outer=QVBoxLayout(self)
        outer.setContentsMargins(0,0,0,10)
        outer.setSpacing(10)
        nav,top=panel(0,8,'nav')
        top.setContentsMargins(22,9,22,9)
        outer.addWidget(nav)
        self.nav={}
        self.sections={
            'home': ('首页','home'), 'library': ('节目库','shelf'),
            'studio': ('精听室','wave'), 'search': ('搜台词','search'),
            'review': ('收藏与复习','save'), 'account': ('我的','person'),
        }
        for name,(title,symbol) in self.sections.items():
            b=button(' '+title, lambda _,j=name:self.switch(j),'navTab',symbol)
            b.setCheckable(True)
            self.nav[name]=b
        self.preferences=button('',self.options_dialog,'icon','settings')
        self.preferences.setToolTip('导入选项与讲解设置')
        self.preferences.setAccessibleName(self.preferences.toolTip())
        self.tools=button('',self.file_menu,'icon','archive')
        self.tools.setToolTip('学习备份与导出')
        self.tools.setAccessibleName(self.tools.toolTip())
        self.navigation=Navigation(list(self.nav.values()))
        self.version_tag=label(app_version,'tag')
        self.version_tag.setFixedHeight(24)
        header=QHBoxLayout()
        top.addLayout(header)
        identity=QHBoxLayout()
        identity.addWidget(Emblem())
        identity.addWidget(label('絵星☆放送部','brand'))
        identity.addWidget(self.version_tag)
        identity.addStretch()
        header.addLayout(identity,1)
        header.addWidget(self.navigation)
        utilities=QHBoxLayout()
        utilities.addStretch()
        utilities.addWidget(self.tools)
        utilities.addWidget(self.preferences)
        header.addLayout(utilities,1)
        content_box=QVBoxLayout()
        content_box.setContentsMargins(16,0,16,0)
        outer.addLayout(content_box,1)
        self.pages=QStackedWidget()
        content_box.addWidget(self.pages,1)
        self.shelf=Library(self,self.study_home)
        studio=QWidget()
        v=QVBoxLayout(studio)
        v.setContentsMargins(0,0,0,0)
        v.setSpacing(9)
        self.source=QLineEdit()
        self.source.setPlaceholderText('粘贴 B 站链接、MP4 直链，或拖入本地文件')
        self.source.addAction(icon('link','#787ca1'),QLineEdit.LeadingPosition)
        self.start=button('导入节目',self.import_source,'go','plus')
        self.source.returnPressed.connect(self.import_source)
        self.end=button('停止识别',self.halt)
        self.end.setEnabled(False)
        self.end.hide()
        self.init_download(button)
        self.options=()
        self.sourcebar=QWidget()
        bar=QVBoxLayout(self.sourcebar)
        bar.setContentsMargins(16,4,16,0)
        row(bar,self.source,self.local_btn,self.login_btn,self.remember,self.save_video,self.start).setStretch(0,1)
        self.shelf.layout().insertWidget(0,self.sourcebar)
        self.follow=Check('跟随播放')
        self.follow.setChecked(True)
        self.review=Check('只看待核对')
        self.review.toggled.connect(self.filter)
        self.make_settings(reader_type,completion)
        self.base_split=sp=QSplitter()
        sp.setHandleWidth(12)
        v.addWidget(sp,1)
        self.lines=TranscriptList()
        self.init_studio(sp,button)
        self.nav_frame=nav
        self.studio_widgets(utilities)
        self.stack.currentChanged.connect(self.captions)
        self.notes.textChanged.connect(self.blind_explanation)
        self.lessons.currentChanged.connect(self.blind_explanation)
        self.collection=ReviewPage(self)
        from today_ui import Today
        self.today=Today(self,self.study_home)
        self.account_page=AccountPage(self,HOME)
        self.appearance_btn=self.account_page.appearance_btn
        views=dict(home=self.today,library=self.shelf,studio=studio,
                   search=self.shelf.search_page,review=self.collection,account=self.account_page)
        for name in self.sections:
            views[name].setProperty('pageName',name)
            self.pages.addWidget(views[name])
        self.footer=QWidget()
        foot=QHBoxLayout(self.footer)
        foot.setContentsMargins(26,0,26,0)
        foot.addWidget(self.status,1)
        from playlist425 import BackgroundBar
        self.playlist_bar = BackgroundBar(self)
        foot.addWidget(self.playlist_bar)
        for player in self.today.players:
            player.playbackStateChanged.connect(self.claim_audio)
        foot.addWidget(self.pending)
        foot.addWidget(self.task_bar,2)
        foot.addWidget(self.end)
        foot.addWidget(self.task_button)
        outer.addWidget(self.footer)
        self.player.mediaStatusChanged.connect(self.media_ready)
        self.pulse=QTimer(self)
        self.pulse.timeout.connect(self.checkpoint)
        self.pulse.timeout.connect(self.today.save)
        self.pulse.start(4000)
        from appearance import Appearance
        self.appearance=Appearance(self)
        self.appearance.changed.connect(self.refresh_colors)
        self.switch('home')
        if self.teaching.failed_read:
            self.status.setText('旧讲解设置暂时无法读取，请检查当前 Windows 用户。')

    def make_settings(self,reader_type,completion):
        self.settings=QDialog(self)
        d=self.settings
        d.setWindowTitle('节目与讲解设置')
        d.resize(620,540)
        v=QVBoxLayout(d)
        v.setContentsMargins(24,22,24,22)
        v.setSpacing(12)
        self.device=Choice()
        self.device.addItems(['GPU · Turbo','CPU · Turbo'])
        if not present(HOME, 'gpu'):
            self.device.setCurrentIndex(1)
        self.force=Check('重新分析')
        self.redo=Choice()
        self.redo.addItems(['全部步骤','仅日语转写','仅中文 OCR'])
        self.redo.setEnabled(False)
        self.force.toggled.connect(self.redo.setEnabled)
        self.vocal=Check('分离人声（较慢）')
        self.ocr=Choice()
        self.ocr.addItems(['中文字幕 OCR · 下方 30%','字幕在下方 50%','字幕在全画面','关闭字幕 OCR'])
        if not present(HOME, 'ocr'):
            self.ocr.setCurrentIndex(3)
        self.vocal_available = present(HOME, 'vocal')
        self.vocal.setEnabled(self.vocal_available)
        self.vocal.setToolTip('可从「识别资源」导入旧版人声分离模型')
        self.precise=Check('三帧 OCR')
        self.precise.setToolTip('在每句前、中、后各采样一次，优先采用重复出现的中文。识别耗时较长。')
        self.last_precision=False
        self.group=Choice()
        self.audio_only=Check('仅分析音频')
        self.audio_only.toggled.connect(self.ocr.setDisabled)
        row(v,label('导入与识别','title'),None,button('识别资源', self.recognition_resources))
        row(v,self.device,self.ocr,self.audio_only)
        row(v,self.vocal,self.force,self.redo,self.precise,None)
        row(v,label('词库范围'),self.group,None,label('重做单项时请沿用原人声设置','hint'))
        row(v,self.example_btn,self.open_download,button('学习缓存',self.folder),button('查词 / 编辑词库',self.dictionary))
        v.addSpacing(10)
        self.provider=Choice()
        self.provider.addItems(['本机 Ollama','DeepSeek','自定义'])
        self.url=QLineEdit()
        self.url.setPlaceholderText('接口地址')
        self.model=QLineEdit()
        self.model.setPlaceholderText('模型名称')
        self.key=QLineEdit()
        self.key.setEchoMode(QLineEdit.Password)
        self.auto=Check('自动逐句讲解')
        self.reader=reader_type(self,completion)
        self.usage_button=button('AI 用量',self.show_usage,'ghost')
        row(v,label('讲解设置','title'),None,self.reader.auto,self.auto,self.usage_button)
        row(v,self.provider,self.model)
        v.addWidget(self.url)
        v.addWidget(self.key)
        sl=QHBoxLayout()
        v.addLayout(sl)
        self.teaching=TeachingSettings(self,sl,button)
        tips=label('API Key 由当前 Windows 用户加密保存。更改地址会清空该服务的密钥。\n通读会发送整期日语台词，讲解会附带摘要和前后三句。追问前显示范围和学习水平并单独确认。云端服务可能计费。','muted')
        tips.setWordWrap(True)
        v.addWidget(tips)
        self.settings_msg=label('','muted')
        self.settings_msg.setWordWrap(True)
        row(v,self.settings_msg,None,button('完成',d.accept,'go'))

    def recognition_resources(self):
        if not self.start.isEnabled():
            self.settings_msg.setText('请等当前任务完成后再调整识别资源。')
            return
        from resource_ui import ResourceDialog
        dialog = ResourceDialog(HOME, self.settings)
        dialog.exec()
        if dialog.report is not None:
            if not dialog.report.gpu_ready:
                self.device.setCurrentIndex(1)
            if not dialog.report.ocr_ready:
                self.ocr.setCurrentIndex(3)
            if not dialog.report.vocal_ready:
                self.vocal.setChecked(False)
            self.vocal_available = dialog.report.vocal_ready
            self.vocal.setEnabled(self.vocal_available)
        dialog.deleteLater()

    def options_dialog(self):
        self.settings_msg.setText('原设置无法读取。填写后点保存可替换旧文件。' if self.teaching.failed_read else '')
        self.settings.exec()
        self.teaching.flush()

    def program_label(self):
        return self.info.get('title') or (Path(self.active).stem if self.active else '未命名节目')

    def show_usage(self):
        if not hasattr(self, 'ai_usage'):
            return
        UsageDialog(self.ai_usage, self).exec()

    def ask_context(self, request):
        self.tasks.put(request)

    def open_context(self, rows=None):
        self.silence()
        self.bind_context(rows)
        if self.context_dialog is None:
            self.status.setText('请选择有效的本地课程台词。')
            return
        self.focus_mode.setChecked(False)
        self.show_right.setChecked(True)
        self.context_dialog.question.setFocus()

    def current_page(self):
        return self.pages.currentWidget().property('pageName')

    def claim_audio(self, state=QMediaPlayer.PlayingState):
        # Browsing only changes pages. Starting another audio source takes priority.
        dialog = self.playlist_dialog
        if dialog is not None and dialog.background and state==QMediaPlayer.PlayingState:
            dialog.stop()

    def switch(self,page,*,review_card=None):
        if self.retired or self.account_page.frozen:
            for name, tab in self.nav.items():
                tab.setChecked(name == self.current_page())
            return
        if (self.downloading or self.processing or self.analyzing) and page not in ('studio','review'):
            self.nav[page].setChecked(False)
            self.nav[self.current_page()].setChecked(True)
            self.status.setText('当前任务完成或取消后可切换页面')
            return
        if self.current_page()=='review':
            if page=='review':
                self.nav['review'].setChecked(True)
                return
            self.collection.leave(switching=True)
        if page!='studio':
            if self.current_page()=='studio':
                self.dismiss_hints()
            if self.playback_full:self.toggle_fullscreen()
            self.checkpoint()
            self.silence()
        if page!='search':
            if self.current_page()=='search':
                self.shelf.stopped_search(keep=True)
            else:
                self.shelf.stop_preview()
        if page!=self.current_page():
            self.today.close_stats()
            self.today.activity.tick(leave=True)
            if self.playlist_dialog is not None and self.playlist_dialog.background:
                self.today.play_state()
            self.today.save()
        if page in ('home','library'):
            self.shelf.refresh()
            if page=='home':
                self.today.refresh()
            elif not self.shelf.skipped:
                self.status.setText('拖入本地文件，或在上方粘贴视频链接')
        if page=='review':
            try:
                self.collection.enter(review_card)
                self.status.setText(self.collection.study_shortcuts() if review_card is None
                                    else '已定位到原卡，双击回听或按空格播放。')
            except (sqlite3.Error,OSError,ValueError):
                self.collection.leave()
                self.nav['review'].setChecked(False)
                self.status.setText('收藏暂时无法打开，请检查收藏库与目录权限')
                return
        if self.current_page() == 'account' and page != 'account':
            self.account_page.show_overview()
        index=list(self.sections).index(page)
        self.pages.setCurrentIndex(index)
        for toggle in (self.show_left,self.show_right):
            toggle.setVisible(page=='studio')
        self.navigation.select(index)
        for j,b in self.nav.items():
            b.setChecked(j==page)
        self.navigation_icons()
        if page=='review':
            self.collection.setFocus()
        elif page=='account':
            self.status.setText('学习数据保存在本机。放送部账号与 B 站登录相互独立。')
            self.account_page.refresh()
        elif page=='search':
            self.status.setText('在例句库试听不会改变精听进度。双击台词可返回对应节目。')
            self.shelf.search_choices()
            self.shelf.text.setFocus()
        elif page=='studio':
            self.sentences.reload()
            self.blind_explanation()
            self.lines.setFocus()

    def navigation_icons(self):
        from themes454 import is_dark
        colors = ('#d6d2ff', '#c7cbe0') if is_dark(self) else (IRIS, INK)
        for name, tab in self.nav.items():
            tab.setIcon(icon(self.sections[name][1], colors[0 if tab.isChecked() else 1]))

    def refresh_colors(self):
        from reading455 import ReadingBrowser
        self.navigation_icons()
        self.navigation.update()
        self.words.update()
        if self.jp_caption.text():
            self.captions()
        self.shelf.hits.viewport().update()
        for browser in self.findChildren(ReadingBrowser):
            browser.refresh_colors()

    def import_source(self):
        if self.source.text().strip():
            self.begin()
        elif self.available():
            self.browse()

    def import_now(self):
        if self.current_page()!='library':
            self.switch('library')
        if self.current_page()!='library':return
        self.status.setText('拖入文件或粘贴链接。识别选项与自动讲解可在右上角设置中调整。')
        self.source.setFocus()
        self.source.selectAll()

    def focus_layout(self,on):
        self.update_columns()
        self.focus_mode.setText('退出专注' if on else '专注')

    def dismiss_hints(self):
        self.cancel_peek()
        self.track.dismiss()
        self.notes.dismiss()
        QToolTip.hideText()

    def caption_ready(self,i):
        return (i in self.cues and 0<=i<len(self.rows) and not self.processing
                and self.stack.currentWidget() is not self.download_panel)

    def captions(self,*_):
        i=self.lines.currentRow()
        mode=self.subtitle_mode.currentIndex()
        stage=self.blind_stage() if self.blind.isChecked() else None
        ready=self.caption_ready(i)
        if stage is None:
            japanese, chinese, kana = mode not in (2,3), mode in (0,2), mode==4
        else:
            japanese, chinese, kana = stage>=1, stage==3, stage>=2
        self.render_japanese(self.rows[i][1] if ready and japanese else '',kana,stage=stage)
        self.zh_caption.setText(self.zh[i] if ready and chinese and i<len(self.zh) else '')
        for w in (self.jp_caption,self.zh_caption):
            w.setVisible(bool(w.text()))
            w.setToolTip(w.text() if stage is None else '')
        self.blind_explanation()

    def blind_explanation(self):
        """Show the current explanation once, keeping it in the player if the pane is unavailable."""
        i=self.lines.currentRow()
        note=''
        if (self.blind.isChecked() and self.blind_stage()==3 and self.caption_ready(i)
                and self.edit.text().strip()==self.rows[i][1]):
            # QPlainTextEdit normalizes line endings in imported explanations.
            text=(self.rows[i][2] or '').replace('\r\n','\n').replace('\r','\n')
            in_pane=(not self.playback_full and not self.peeking and self.notes.isVisible()
                     and self.notes.toPlainText()==text)
            if text.strip() and text!='等待讲解…' and not in_pane:
                note=text
        if self.blind_note.toPlainText()!=note:
            self.blind_note.setPlainText(note)
        self.blind_note.setVisible(bool(note))

    def file_menu(self):
        menu=QMenu(self)
        for name,fn in [('导出日语 SRT',self.srt),('导出讲解笔记',self.save),
                        ('备份学习数据…',lambda:self.archive(False)),('恢复学习备份…',lambda:self.archive(True))]:
            menu.addAction(name,fn)
        menu.exec(self.tools.mapToGlobal(self.tools.rect().bottomLeft()))

    def release_media(self):
        self.silence()
        position = self.resume_at[0] if self.resume_at else self.player.position()
        # Clearing the source emits positionChanged(0). It is not a request
        # to select the first cue or discard the current correction draft.
        follow = self.follow.isChecked()
        self.follow.setChecked(False)
        try:
            self.player.setSource(QUrl())
        finally:
            self.follow.setChecked(follow)
        self.resume_at = (position, None)

    def archive(self, restoring):
        if self.archiving or self.retired or self.account_page.frozen or not self.available():
            return
        if restoring:
            path = QFileDialog.getOpenFileName(self, '恢复本机学习备份', '', '学习备份 (*.zip)')[0]
        else:
            default = self.study_home / datetime.now().strftime('学习备份-%Y%m%d-%H%M%S.zip')
            path = QFileDialog.getSaveFileName(self, '备份课程、讲解、收藏及词库，不含原片和密钥',
                                               str(default), '学习备份 (*.zip)')[0]
        if not path or self.retired or self.account_page.frozen:
            return
        # A native file chooser runs a nested event loop. Recheck all writers.
        if (not self.account_page.idle() or not self.available()
                or self.account_page.refreshing or self.account_page.restoring or self.account_page.expiring):
            self.status.setText('请等待当前任务完成后重试')
            return
        if self.checkpoint() is False or getattr(self, 'book_dirty', False):
            return
        self.claim_audio()
        if restoring:
            self.silence()
            self.collection.stop()
            self.shelf.stop_preview()
            self.today.activity.tick(leave=True)
        if not self.today.save():
            return
        self.shelf.stopped_search(keep=True)
        self._archive_job(None if restoring else False, Path(path))

    def _archive_job(self, restoring, source, plan=None):
        # None is a read-only preview. Keep the player and review session until confirmation.
        home = self.study_home
        self.archiving = True
        title = ('正在校验备份并准备预览…' if restoring is None else
                 '正在保存恢复前快照并恢复…' if restoring else '正在备份学习数据…')
        self.progress = QProgressDialog(title, '', 0, 0, self)
        self.progress.setAttribute(Qt.WA_DontShowOnScreen, self.testAttribute(Qt.WA_DontShowOnScreen))
        self.progress.setWindowTitle('本地学习数据')
        if restoring is None:
            self.progress.setCancelButtonText('取消预览')
            self.progress.canceled.connect(lambda: self.status.setText('正在结束校验…'))
        else:
            self.progress.setCancelButton(None)
        self.progress.setWindowModality(Qt.ApplicationModal)
        self.progress.setWindowFlags(Qt.Dialog | Qt.CustomizeWindowHint | Qt.WindowTitleHint)
        self.setEnabled(False)
        self.progress.setEnabled(True)
        self.progress.show()

        def job():
            try:
                if restoring is None:
                    result = home, source, archive35.preview(home, source)
                elif restoring:
                    result = archive35.restore(home, source, plan=plan)
                else:
                    archive35.backup(home, source)
                    result = source
            except Exception as exc:
                self.emit('archive', (restoring, None, exc.with_traceback(None)))
            else:
                self.emit('archive', (restoring, result, None))

        try:
            threading.Thread(target=job, daemon=True).start()
        except RuntimeError as exc:
            self.archive_done(restoring, None, exc)

    def _confirm_restore(self, home, source, plan):
        from restore_ui461 import RestorePreview
        self.restore_preview = dialog = RestorePreview(self, source, plan)

        def decided(result):
            self.restore_preview = None
            dialog.deleteLater()
            if (not result or self.retired or home != self.study_home or self.account_page.frozen
                    or self.account_page.expiring):
                self.archiving = False
                self.status.setText('已取消恢复')
                return
            self.release_media()
            self.collection.leave()
            self.shelf.search_index.clear()
            self.shelf.stopped_search()
            self._archive_job(True, source, plan)

        dialog.finished.connect(decided)
        dialog.open()

    def archive_done(self, restoring, path, error):
        canceled = restoring is None and self.progress.wasCanceled()
        self.progress.reset()
        self.progress.deleteLater()
        self.setEnabled(True)
        if restoring is None and not error and not canceled:
            self._confirm_restore(*path)
            return
        if isinstance(error, archive35.PendingError):
            self.today.restored = True
            self.lesson_dir = None
            QMessageBox.critical(self, '恢复未完成', '当前库需要回退。请保留学习库和备份，关闭其他窗口后重新启动。')
            self.archiving = False
            self.close()
            return
        if canceled:
            self.archiving = False
            self.status.setText('已取消恢复')
            return
        if error:
            if isinstance(error, archive35.ChangedError):
                text = '备份或当前库已有变化，请重新选择并核对预览。'
            elif isinstance(error, archive35.BusyError):
                text = '学习库正在使用，请关闭其他窗口后重试。'
            elif isinstance(error, archive35.SpaceError):
                text = '磁盘空间不足，无法安全完成操作。'
            elif restoring is False:
                text = '备份未完成，请检查学习库、剩余空间和目录权限。'
            else:
                text = '恢复未完成，请检查备份完整性、文件权限和可用空间。'
            self.archiving = False
            QMessageBox.warning(self, '操作未完成', text)
            if restoring and self.current_page() == 'review':
                self.collection.enter()
            if restoring and self.wav:
                self.player.setSource(QUrl.fromLocalFile(str(Path(self.active or self.wav).resolve())))
            return
        if restoring:
            self.today.restored = True
            self.lesson_dir = None
            QMessageBox.information(self, '恢复完成', f'恢复前的独立快照位于\n{path}\n请重新启动程序。')
            self.archiving = False
            self.close()
        else:
            self.archiving = False
            QMessageBox.information(self, '备份完成', f'已保存至\n{path}\n备份含个人学习资料，请妥善保管。')

    def open_entry(self,entry,target=None):
        if not self.available():
            return
        folder=entry['folder']
        try:
            lines,zh=content(entry)
            path=entry.get('source','')
            video=path if path and Path(path).is_file() and not entry.get('audio') else ''
            wav=folder/'audio.wav'
            if not wav.is_file():
                raise ValueError('音频缓存已移动，请重新导入节目')
            if not self.allow_switch():
                return
            if isinstance(target, Hit):
                # A draft confirmation can run a nested event loop and save changes.
                try:
                    if self.retired or self.account_page.frozen or target.entry['folder'] != folder:
                        return
                    validate(target, self.db_path, location=True)
                except (OSError, ValueError, TypeError, AttributeError, sqlite3.Error):
                    self.status.setText('来源有变化，请重新搜索并核对原文。')
                    return
            self.source.setText(path)
            self.processing=True
            self.resume_at=None
            self.open_video(video)
            self.load(wav,lines,'节目库',video,zh,entry.get('clean',False),path,
                      opening=entry,target=target)
            if (path and not video and not Path(path).is_file()
                    and (not isinstance(target, Hit) or self.matches_range(target))):
                self.status.setText('原片已移动，正在使用音频缓存。可在节目卡片菜单中重新关联。')
        except (OSError, ValueError, TypeError, IndexError) as e:
            self.processing=False
            QMessageBox.warning(self,'课程未能打开',str(e)[:180])

    def prepare_course(self,wav,active,origin,clean,opening):
        self.dismiss_hints()
        self.lesson_dir=wav.parent if wav.name=='audio.wav' and (self.streaming or (wav.parent/'turbo10.json').exists()) else None
        self.info={}
        self.book={}
        self.saved_marks=set()
        self.book_dirty=False
        self.last_state=None
        self.resume_at=None
        if not self.lesson_dir:
            return
        try:
            info=read(wav.with_name('course35.json'),{})
            self.book=read(wav.with_name('notebook35.json'),{})
            if not all(valid_record(v) for v in self.book.values()):
                raise ValueError('讲解文件格式无效')
            if opening:
                info.update({k:v for k,v in opening.items() if k in ('title','clean','source','audio')})
                self.audio_only.setChecked(info.get('audio',False))
                self.vocal.setChecked(clean and self.vocal_available)
            else:
                source=origin or active
                if source and not str(source).startswith(('http:','https:')):
                    info['source']=str(Path(source).resolve())
                    info.setdefault('title',Path(source).stem)
                if self.imported_title and not info.get('renamed') and (
                    not info.get('title') or info['title']==Path(source).stem or info.get('from_platform')):
                    info.update(title=self.imported_title,from_platform=True)
                self.imported_title=''
                info.update(clean=clean,audio=not bool(active))
                if self.processing:
                    top=self.options[-1] if self.options else self.analysis_options()[-1]
                    prefix='precise-' if self.last_precision else ''
                    info['ocr']=f'ocr-{prefix}{top}.json' if top is not None and active else ''
            self.info=info
            self.saved_marks=set(info.get('learned',[]))
            self.speed.setCurrentText(info.get('speed','1.0×'))
            self.vol.setValue(int(info.get('volume',self.vol.value())))
        except (OSError,ValueError,TypeError):
            self.lesson_dir=None
            self.book={}
            QMessageBox.warning(self,'学习记录','节目资料读取异常。已暂停本期自动保存，原文件未改动。')

    def matches_range(self, hit):
        rows = hit.rows
        return (self.lesson_dir == hit.entry['folder'] and bool(rows) and rows[0] == hit.index
                and not self.passage.problem(rows)
                and tuple((self.key_at(j), self.rows[j][1]) for j in rows) == hit.anchor)

    def started(self,target,auto):
        self.processing=False
        review = isinstance(target, Hit) and not self.matches_range(target)
        if review:
            target = None
        if self.current_page()!='review' or not self.analyzing:
            self.switch('studio')
        if self.current_page()!='studio':
            self.sentences.reload()
        i = target.index if isinstance(target, Hit) else target
        if i is None:
            i = int(self.info.get('row',0))
        i=max(0,min(i,len(self.rows)-1))
        self.syncing=True
        self.lines.setCurrentRow(i)
        self.syncing=False
        title=self.info.get('title') or (Path(self.active).stem if self.active else '音频精听')
        self.program_name.setText(title)
        self.program_name.setToolTip(title)
        self.showrow(i)
        if isinstance(target, Hit):
            if target.category == '选段讲解':
                self.passage.depth.setCurrentText(target.depth)
            if not self.sentences.select(target.rows):
                review = True
                target = None
        if review:
            self.status.setText('台词有变化，无法还原选区。请重新搜索并核对原文。')
        self.lines.scrollToItem(self.lines.item(i),QAbstractItemView.PositionAtCenter)
        self.resume_at=(int(self.info.get('position',0)),target)
        self.media_ready(self.player.mediaStatus())
        self.checkpoint()
        self.reader.loaded(auto and not self.streaming)

    def media_ready(self,status):
        if self.resume_at is None or status not in (QMediaPlayer.LoadedMedia,QMediaPlayer.BufferedMedia):
            return
        position,target=self.resume_at
        self.resume_at=None
        if target is not None:
            course=self.course
            def replay():
                if (self.retired or self.account_page.frozen or self.course != course
                        or self.current_page() != 'studio' or self.archiving):
                    return
                if isinstance(target, Hit):
                    if (self.passage.selected() != target.rows or not self.matches_range(target)
                            or self.edit.text() != self.rows[target.index][1]):
                        return
                    row = target.index
                else:
                    row = target
                if self.lines.currentRow() == row:
                    self.play()
            QTimer.singleShot(0,self,replay)
        elif position:
            self.syncing=True
            follow=self.follow.isChecked()
            self.follow.setChecked(False)
            self.player.setPosition(min(position,max(0,self.player.duration()-1)))
            self.follow.setChecked(follow)
            self.syncing=False

    def checkpoint(self):
        if not self.lesson_dir or self.processing or self.archiving or not self.cues:
            return
        if self.book_dirty:
            self.save_book()
        i=self.lines.currentRow()
        if i<0:
            i=self.info.get('row',0)
        position=self.resume_at[0] if self.resume_at else self.player.position()
        state=dict(row=i, position=position, speed=self.speed.currentText(),
                   volume=self.vol.value(), learned=sorted(self.saved_marks))
        if state==self.last_state:
            return
        changes={k:v for k,v in self.info.items() if k in ('source','clean','title','audio','ocr','from_platform')}
        if self.last_state is not None:
            changes={}
        changes.update(state,updated=time.time(),updated_by_user=True)
        try:
            self.info=update_info(self.lesson_dir,changes)
            self.last_state=state
        except (OSError,ValueError):
            self.status.setText('进度写入失败，请检查课程目录权限')
            return False

    def key_at(self,i):
        return self.timeline[i][5]

    def mark(self,on):
        i=self.lines.currentRow()
        if i in self.cues:
            if on and self.lesson_dir:
                self.today.activity.mark(self.lesson_dir,self.key_at(i))
                self.today.save()
            (self.saved_marks.add if on else self.saved_marks.discard)(self.key_at(i))
            self.checkpoint()
            self.line_labels(i)

    def line_labels(self,i):
        self.learned.setEnabled(i in self.cues)
        known=i in self.cues and self.key_at(i) in self.saved_marks
        self.learned.setChecked(known)
        self.learned.setText('✓ 已学' if known else '标为已学')
        self.explain.setText('重新讲解' if i>=0 and self.rows[i][2] else '讲解此句')
        original=''
        if i in self.cues:
            original=('待核对  ·  ' if self.cues[i][-1] else '原稿  ·  ')+self.cues[i][2][:140]
            if not self.note_for(i) and self.book.get(self.key_at(i),{}).get('notes'):
                original='原文已修改  ·  旧讲解见「批量与历史」  ·  '+original
        self.raw.setText(original)
        self.raw.setToolTip(original)
        self.read_index.setText(f'第 {i+1} 句' if i>=0 else '')
        self.bind_context()
        self.captions()

    def save_zh(self,value):
        i=self.lines.currentRow()
        if i not in self.cues:
            return
        self.zh[i]=value
        self.lines.item(i).setToolTip(value)
        self.captions()
        self.book.setdefault(self.key_at(i),{})['zh']=value
        self.save_book()

    def save_book(self):
        if not self.lesson_dir:
            return
        try:
            write(self.lesson_dir/'notebook35.json',self.book)
            self.book_dirty=False
        except OSError:
            self.book_dirty=True
            self.status.setText('讲解或中文字幕保存失败，将自动重试')

    def note_for(self,i):
        if i in self.cues:
            return self.book.get(self.key_at(i),{}).get('notes',{}).get(self.rows[i][1],'')
        return ''

    def keep_note(self,i,note,depth='初学者',tokens=None):
        if i in self.cues:
            remember(self.book.setdefault(self.key_at(i),{}),self.rows[i][1],note,depth,tokens)
            self.save_book()
