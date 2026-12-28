"""Resizable studio panes and playback-only fullscreen."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QGridLayout, QHBoxLayout, QLineEdit, QMenu, QPlainTextEdit, QScrollArea, QSizePolicy, QSplitter,
    QStackedWidget, QVBoxLayout, QWidget, QWidgetAction,
)
from design import Choice, button, label, panel, row
from notes355 import DEPTHS
from passage import Passage
from reading453 import CaptionArea
from context362 import ContextPanel, FILE, _identity
from word_popup import Explanation


def flexible(widget):
    widget.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    return widget


def popup(host, title, widgets):
    """Keep live controls in one menu, including their original signal connections."""
    menu = QMenu(host)
    action = QWidgetAction(menu)
    page = QWidget()
    box = QVBoxLayout(page)
    heading = label(title, 'head')
    box.addWidget(heading)
    for item in widgets:
        if isinstance(item, tuple):
            row(box, *item)
        else:
            box.addWidget(item)
    action.setDefaultWidget(page)
    menu.addAction(action)
    host.setToolTip(title)
    host.clicked.connect(lambda: menu.popup(host.mapToGlobal(host.rect().topRight())))
    return box, heading


class PlaybackSurface(QWidget):
    """Keep the maximized HWND intact while the same player occupies the monitor."""
    def __init__(self, studio):
        super().__init__(studio, Qt.Window | Qt.FramelessWindowHint)
        self.setWindowTitle(studio.windowTitle())
        self.setScreen(studio.screen())
        self.setAttribute(Qt.WA_DontShowOnScreen, studio.testAttribute(Qt.WA_DontShowOnScreen))
        self.setWindowModality(Qt.WindowModal)
        QVBoxLayout(self).setContentsMargins(0, 0, 0, 0)
        studio.blind_shortcut(self)

    def closeEvent(self, event):
        studio = self.parentWidget()
        if studio.full_surface is self:
            studio.toggle_fullscreen()
        event.accept()


class StudioLayout:
    def studio_widgets(self, utilities):
        self.playback_full = False
        self.full_surface = None
        self.show_left = button('', None, 'icon', 'leftPanel')
        self.show_right = button('', None, 'icon', 'rightPanel')
        for b, title in [(self.show_left, '台词与分词精读'), (self.show_right, 'AI 助教')]:
            b.setToolTip('展开 / 收起' + title)
            b.setAccessibleName(title)
            b.setCheckable(True)
            b.setChecked(True)
            b.toggled.connect(self.update_columns)
            utilities.addWidget(b)
        self.focus_mode = button('专注', None, 'ghost')
        self.focus_mode.setCheckable(True)
        self.focus_mode.toggled.connect(self.focus_layout)
        self.base_split.setObjectName('studioSplit')
        self.base_split.setStyleSheet("""
            QSplitter::handle:hover {background:#cec9fa;border-radius:4px}
            QSplitter#studioSplit QPushButton {font-size:13px;padding:6px 7px}
            QSplitter#studioSplit QLineEdit {padding:4px 7px}
            QSplitter#studioSplit QComboBox {padding:4px 5px}
            QListWidget[compact="true"]::item {padding-top:4px;padding-bottom:4px}
        """)
        self.transcript_pane()
        self.reading_pane()
        self.controls()
        self.assistant_pane()
        self.passage = Passage(self)
        self.lines.itemSelectionChanged.connect(self.bind_context)
        for split, sizes in [(self.base_split, [310, 646, 340]),
                             (self.left_column, [370, 340]),
                             (self.middle_column, [490, 220]),
                             (self.assistant, [310, 380])]:
            split.setChildrenCollapsible(False)
            split.setHandleWidth(8 if split is self.base_split else 10)
            split.setSizes(sizes)
        self._pending_panels = {}
        self._drafts = {}

    def transcript_pane(self):
        self.script_frame, box = panel(10, 5)
        self.left_column.addWidget(self.script_frame)
        self.program_name = flexible(label('', 'muted'))
        self.near_title = label('附近台词', 'head')
        self.expand_lines = button('全部台词', self.all_lines, 'ghost')
        self.expand_lines.setCheckable(True)
        self.search_line = QLineEdit()
        self.search_line.setPlaceholderText('查找日文或中文，回车找下一句')
        self.search_line.setClearButtonEnabled(True)
        self.search_line.returnPressed.connect(self.find_line)
        self.search_line.hide()
        search = button('', self.toggle_search, 'ghost', 'search')
        search.setToolTip('查找台词')
        row(box, self.near_title, None, self.expand_lines, search, gap=3)
        box.addWidget(self.search_line)
        # A taller viewport shows more lines, without changing the line metrics.
        self.lines.setUniformItemSizes(True)
        self.lines.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.lines.setTextElideMode(Qt.ElideRight)
        box.addWidget(self.lines, 1)
        s = self.sentences
        row(box, s.filter, s.listing, None, self.review, gap=3)
        row(box, self.follow, None, button('字幕工具', self.subtitle_menu, 'ghost'), s.more, gap=3)
        self.lines.currentRowChanged.connect(self.center_line)
        self.lines.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)

    def center_line(self, *_):
        if not self.expand_lines.isChecked() and self.lines.currentItem() and self.syncing:
            self.lines.scrollToItem(self.lines.currentItem(), QAbstractItemView.PositionAtCenter)

    def all_lines(self, on):
        self.expand_lines.setText('收起' if on else '全部台词')
        self.near_title.setText('节目台词' if on else '附近台词')
        self.word_frame.setVisible(not on)
        if self.lines.currentItem():
            self.lines.scrollToItem(self.lines.currentItem(), QAbstractItemView.PositionAtCenter)

    def toggle_search(self):
        self.search_line.setVisible(self.search_line.isHidden())
        if self.search_line.isVisible():
            self.search_line.setFocus()

    def find_line(self):
        key = self.search_line.text().strip().casefold()
        for n in range(len(self.rows)):
            i = (self.lines.currentRow()+1+n) % len(self.rows)
            if not self.lines.item(i).isHidden() and key in (self.rows[i][1]+self.zh[i]).casefold():
                self.lines.setCurrentRow(i)
                self.pick(self.lines.item(i))
                return
        self.status.setText('当前筛选中没有找到台词')

    def reading_pane(self):
        self.side = QStackedWidget()
        self.middle_column.addWidget(self.side)
        single, box = panel(11, 5)
        self.side.addWidget(single)
        self.read_index = label('', 'muted')
        self.learned = button('标为已学', self.mark)
        self.learned.setCheckable(True)
        self.learned.setEnabled(False)
        self.edit = QLineEdit()
        self.edit.setObjectName('jp')
        self.edit.setPlaceholderText('选中一句台词，或输入日语')
        self.edit.textChanged.connect(self.note_visibility)
        self.ocrline = QLineEdit()
        self.ocrline.setPlaceholderText('可补充中文，修改自动保存')
        self.ocrline.textEdited.connect(self.save_zh)
        self.raw = flexible(label('', 'hint'))
        self.termslabel = flexible(label('', 'hint'))
        self.guide = flexible(label('', 'muted'))
        self.guide.setStyleSheet('color:#6655b9;font:15px "Yu Gothic UI"')
        self.guide.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.word_frame, words = panel(11, 7)
        self.left_column.addWidget(self.word_frame)
        self.init_practice(words, self.side, button)
        s = self.sentences
        more = button('⋯', None, 'ghost')
        popup(more, '校正与回听', [button('重识别', self.retry), button('AI 校对', self.proof),
              button('听分离人声', self.clean_play), button('收藏本句', lambda: self.bookmark())])
        row(box, label('本句精读', 'head'), self.read_index, None, s.smart,
            button('笔记', lambda: s.save('memo'), 'ghost', 'notes'), more)
        self.read_scroll = QScrollArea()
        self.read_scroll.setWidgetResizable(True)
        self.read_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.read_scroll.setMinimumHeight(48)
        body = QWidget()
        content = QVBoxLayout(body)
        content.setContentsMargins(0, 0, 0, 0)
        content.setSpacing(5)
        row(content, label('原文', 'muted'), self.edit).setStretch(1, 1)
        row(content, label('跟读', 'muted'), self.guide).setStretch(1, 1)
        row(content, label('译文', 'muted'), self.ocrline).setStretch(1, 1)
        info = row(content, self.raw, self.termslabel)
        info.setStretch(0, 2)
        info.setStretch(1, 1)
        content.addStretch(1)
        self.read_scroll.setWidget(body)
        box.addWidget(self.read_scroll, 1)
        self.lines.currentRowChanged.connect(lambda _: self.read_scroll.verticalScrollBar().setValue(0))
        self.explain = button('讲解此句', self.manual, 'go')
        row(box, self.learned, s.star, s.hard, None, button('保存校正', self.correct), self.explain, gap=4)
        self.lines.itemDoubleClicked.connect(lambda _: self.play())

    def highlight_words(self, a, b):
        if self.edit.hasFocus() or self.passage.rows or max(a,b)>=len(self.words.data):
            return
        if min(a,b)<0:
            self.edit.deselect()
            return
        start, stop = sorted((a,b))
        text = self.edit.text()
        pos = 0
        for i, (word,*_) in enumerate(self.words.data[:stop+1]):
            offset = text.find(word, pos)
            if offset < 0:
                return
            if i == start:
                first = offset
            pos = offset+len(word)
        self.edit.setSelection(len(text[:first].encode('utf-16-le'))//2,
                               len(text[first:pos].encode('utf-16-le'))//2)

    def controls(self):
        self.screen_frame.setStyleSheet('QPushButton{font-size:13px;padding:6px 4px}')
        self.pause.setFixedSize(34, 34)
        self.pause.setAccessibleName('播放')
        self.pause.setStyleSheet('border-radius:17px;padding:0')
        self.reveal.hide()
        self.blind.setText('盲听')
        self.blind.setToolTip('盲听 F8')
        self.reveal.setText('看答案')
        self.reveal.setToolTip('按住看答案，松开后恢复原提示层级')
        self.speed.setFixedWidth(68)
        self.subtitle_mode.setFixedWidth(98)
        self.blind_level.setFixedWidth(98)
        self.blind_level.hide()
        volume = button('', None, 'ghost', 'sound')
        popup(volume, '音量', [(self.volume_text, self.vol)])
        self.ab_menu = button('A–B', None, 'ghost')
        popup(self.ab_menu, '区间循环', [(self.set_a, self.set_b),
              (self.ab_toggle, button('清除', self.clear_ab))])
        self.ab_toggle.toggled.connect(lambda on: self.ab_menu.setText('A–B ✓' if on else 'A–B'))
        self.full_button = button('', self.toggle_fullscreen, 'ghost', 'focus')
        self.full_button.setToolTip('全屏播放 / 退出全屏  F11')
        self.full_button.setAccessibleName('全屏播放')
        self.player_more = button('⋯', None, 'ghost')
        self.dictation_dialog = None
        self.listening_dialog = None
        self.listening_button = button('听懂自评', self.open_listening)
        self.blind_listening = button('自评', self.open_listening, 'ghost')
        self.blind_listening.setToolTip('听懂自评与集中再练')
        self.blind_listening.hide()
        self.dictation_button = button('逐句听写', self.open_dictation)
        self.blind_dictation = button('听写', self.open_dictation, 'ghost')
        self.blind_dictation.setToolTip('逐句听写 · 听原声，写下日文，再揭晓本句')
        self.blind_dictation.hide()
        self.blind.toggled.connect(self.sync_dictation_button)
        self.blind_level.currentIndexChanged.connect(self.sync_dictation_button)
        extras, self.more_heading = popup(self.player_more, '听写、字幕偏移与遮罩', [
            (self.dictation_button, self.listening_button),
            (label('整期偏移'), self.offset, button('重置', lambda: self.offset.setValue(0))),
            label('负数提前，正数推迟。', 'hint'), self.mask,
            (label('上沿'), self.top, label('高度'), self.height_pct),
            (button('后退 5 秒', lambda: self.seek(self.player.position()-5000)),
             button('前进 5 秒', lambda: self.seek(self.player.position()+5000))),
            (button('上一句', lambda: self.step(-1)), button('下一句', lambda: self.step(1))),
            button('停止回听', self.silence)])
        self.player_more.setAccessibleName('更多播放选项')
        self.player_more.setMinimumWidth(26)
        self.simple_controls = False
        self.extra_controls = QHBoxLayout()
        extras.insertLayout(1, self.extra_controls)
        self.loop_button = button('单句循环', self.loop_sentence, 'ghost')
        self.replay = button('重听', lambda: self.play(), 'ghost')
        self.controls_row = row(self.player_layout, self.pause, self.replay,
            self.loop_button, self.pause_each, self.blind, self.reveal, self.blind_dictation, self.blind_listening, self.ab_menu,
            None, self.speed, volume, self.subtitle_mode, self.blind_level, self.full_button, self.player_more, gap=1)
        self.player_layout.removeWidget(self.stack)
        stage = QGridLayout()
        stage.setContentsMargins(0,0,0,0)
        stage.setSpacing(0)
        stage.addWidget(self.stack, 0, 0)
        heading = QWidget()
        heading.setStyleSheet('background:transparent')
        head = QGridLayout(heading)
        self.program_name.setStyleSheet('color:white;background:#770e1230;border-radius:6px;padding:5px')
        self.focus_mode.setStyleSheet('color:white;background:#990e1230')
        head.addWidget(self.program_name, 0, 0)
        head.addWidget(self.focus_mode, 0, 1)
        head.setColumnStretch(0, 1)
        stage.addWidget(heading, 0, 0, Qt.AlignTop)
        strip = QWidget()
        captions = QVBoxLayout(strip)
        captions.setSpacing(0)
        captions.setContentsMargins(0,0,0,0)
        for caption in (self.jp_caption, self.zh_caption):
            self.player_layout.removeWidget(caption)
            caption.setStyleSheet(caption.styleSheet()+';background:#eaf9f9ff;padding:3px')
        self.caption_area = CaptionArea(self.jp_caption, self.zh_caption, self.stack)
        captions.addWidget(self.caption_area)
        self.blind_note = QPlainTextEdit()
        self.blind_note.setAccessibleName('本句讲解')
        self.blind_note.setReadOnly(True)
        self.blind_note.setFocusPolicy(Qt.NoFocus)
        self.blind_note.setContextMenuPolicy(Qt.NoContextMenu)
        self.blind_note.setFixedHeight(68)
        self.blind_note.setStyleSheet('background:#f6f6ff;color:#413b69;padding:3px;border:none')
        self.blind_note.hide()
        captions.addWidget(self.blind_note)
        stage.addWidget(strip, 0, 0, Qt.AlignBottom)
        self.player_layout.insertLayout(0, stage, 1)
        self.stack.currentChanged.connect(lambda i: heading.setVisible(i!=2))
        # Reserve space in the splitter even when the player moves to a fullscreen window.
        self.regular_minimum = max(490, self.controls_row.minimumSize().width()+26)
        self.screen_slot.parentWidget().setMinimumWidth(self.regular_minimum)

    def simplify_controls(self, simple):
        if self.simple_controls == simple:
            return
        # Reuse the same controls, including their key bindings, state and menus.
        self.simple_controls = simple
        for index, control in ((2, self.loop_button), (3, self.pause_each), (8, self.ab_menu)):
            if simple:
                self.controls_row.removeWidget(control)
                self.extra_controls.addWidget(control)
            else:
                self.extra_controls.removeWidget(control)
                self.controls_row.insertWidget(index, control)
            control.show()
        self.more_heading.setText('循环、听写与字幕设置' if simple else '听写、字幕偏移与遮罩')
        self.player_more.setToolTip('单句循环、逐句停、A–B、听写与字幕设置' if simple else '听写、字幕偏移与遮罩')
        self.screen_slot.parentWidget().setMinimumWidth(420 if simple else self.regular_minimum)

    def sync_dictation_button(self, *_):
        show = self.blind.isChecked() and self.blind_level.currentIndex()<3
        self.blind_dictation.setVisible(show)
        self.blind_listening.setVisible(show)

    def open_dictation(self):
        from dictation_ui import DictationDialog
        self.open_exercise('dictation_dialog', DictationDialog, '听写')

    def open_listening(self, retry=False, *, focus=None):
        from listening_ui import ListeningDialog
        self.open_exercise('listening_dialog', lambda w: ListeningDialog(w, retry, focus=focus),
                           '听懂自评', retry, from_stats=focus is not None)

    def open_exercise(self, field, factory, action, retry=False, *, from_stats=False):
        popup_widget = self.dictation_button.window()
        if isinstance(popup_widget, QMenu) and popup_widget.isVisible():
            popup_widget.close()
        if self.dictation_dialog is not None or self.listening_dialog is not None:
            return
        studio = self.current_page()=='studio'
        if not studio and not (retry and self.current_page()=='review'
                               or from_stats and self.current_page()=='home'):
            return
        if (self.downloading or self.processing or self.analyzing
                or (studio and (not self.wav or self.lines.currentRow() not in self.cues))):
            self.status.setText('请先打开已完成的节目，选择一句台词再'+action)
            return
        self.claim_audio()
        self.silence()
        self.collection.stop()
        self.dismiss_hints()
        blind, level = self.blind.isChecked(), self.blind_level.currentIndex()
        if studio:
            self.blind.setChecked(True)
            self.blind_level.setCurrentIndex(0)

        def restore(*_):
            setattr(self, field, None)
            self.today.play_state()
            if not studio:
                return
            if blind:
                self.blind_level.setCurrentIndex(level)
            else:
                self.blind.setChecked(False)

        try:
            dialog = factory(self)
            setattr(self, field, dialog)
            if dialog is self.dictation_dialog:
                self.today.watch(dialog.input)
                self.today.watch(dialog.reference)
                player = dialog.session.player
            else:
                player = dialog.player
            dialog.reveal.clicked.connect(self.today.read)
            player.playbackStateChanged.connect(self.today.play_state)
            player.mediaStatusChanged.connect(self.today.play_state)
            dialog.finished.connect(restore)
            dialog.finished.connect(dialog.deleteLater)
            dialog.show()
        except Exception:
            restore()
            raise

    def loop_sentence(self):
        if self.segment and self.segment[2]:
            self.silence()
        else:
            self.play(True)

    def assistant_pane(self):
        frame, box = panel(12, 6)
        self.right_column = frame
        self.base_split.addWidget(frame)
        self.assistant = QSplitter(Qt.Vertical)
        self.manage_notes = button('批量与历史', lambda: self.desk.show_desk())
        more = button('⋯', None, 'ghost')
        popup(more, '讲解与用量', [self.reader.action, self.manage_notes,
              button('讲解设置', self.options_dialog), button('AI 用量', self.show_usage),
              button('复制提问词', self.copy)])
        row(box, label('✦ AI 助教', 'head'), None, more,
            button('›', lambda: self.show_right.setChecked(False), 'ghost'))
        self.lessons = QStackedWidget()
        self.assistant.addWidget(self.lessons)
        single = QWidget()
        top = QVBoxLayout(single)
        top.setContentsMargins(0,0,0,0)
        self.lessons.addWidget(single)
        self.depth = Choice()
        self.depth.addItems(DEPTHS)
        self.depth.setCurrentIndex(1)
        self.depth.setToolTip('应用于单句、批量与自动讲解。切换不会自动请求。')
        row(top, label('本句讲解', 'head'), None, self.depth)
        self.notes = Explanation(self)
        self.notes.setMinimumHeight(70)
        self.notes.setPlaceholderText('选择台词，点击「讲解此句」。讲解保存在本机。云端请求可能计费。')
        top.addWidget(self.notes, 1)
        self.questions = QStackedWidget()
        self.questions.addWidget(label('继续追问 · 请先选择本地课程台词', 'muted'))
        self.assistant.addWidget(self.questions)
        box.addWidget(self.assistant, 1)

    def bind_context(self, rows=None):
        if not hasattr(self, 'passage'):
            return
        if rows is None:
            rows = self.passage.rows or (self.lines.currentRow(),)
        rows = tuple(rows)
        # Qt emits selection changes while the old list is being cleared.
        # Never bind its indexes or drafts to the incoming course.
        valid = (not self.processing and self.lesson_dir and rows and
                 all(i in self.cues and 0 <= i < len(self.rows) and i < len(self.timeline) for i in rows))
        key = (self.lesson_dir / FILE, _identity(self, rows)) if valid else None
        previous = self.context_dialog
        if previous:
            if key == (previous.path, previous.key) and rows == previous.rows:
                return
            self.questions.removeWidget(previous)
            self.context_dialog = None
            self.release_context(previous)
        if not valid:
            self.questions.setCurrentIndex(0)
            return
        panel = self._pending_panels.pop(key, None)
        if panel is None:
            panel = ContextPanel(self, rows, 'passage' if len(rows)>1 else 'single')
            panel.question.setPlainText(self._drafts.pop(key, ''))
            panel.question.textChanged.connect(self.pause_for_question)
        self.context_dialog = panel
        self.questions.addWidget(panel)
        self.questions.setCurrentWidget(panel)

    def pause_for_question(self):
        if self.context_dialog and self.context_dialog.question.hasFocus():
            self.silence()

    def release_context(self, panel):
        if panel is self.context_dialog:
            return
        key = panel.path, panel.key
        if panel.busy:
            self._pending_panels[key] = panel
            return
        self._pending_panels.pop(key, None)
        if panel.question.toPlainText():
            self._drafts[key] = panel.question.toPlainText()
        panel.deleteLater()

    def ask_word(self, text):
        self.open_context(self.passage.rows or None)
        if self.context_dialog and not self.context_dialog.busy:
            field = self.context_dialog.question
            self.context_dialog.set_question((field.toPlainText()+'\n「'+text+'」在这里是什么意思？').strip())

    def update_columns(self, *_):
        # Keep the player and the held button stationary during a temporary reveal.
        visible = (not self.playback_full or self.full_surface is not None) and not self.hidden_answers and not self.peeking
        sides = visible and not self.focus_mode.isChecked()
        self.left_column.setVisible(sides and self.show_left.isChecked())
        self.right_column.setVisible(sides and self.show_right.isChecked())
        self.side.setVisible(visible)
        self.focus_mode.setVisible(not self.playback_full)
        if hasattr(self,'blind_note'):
            self.blind_explanation()

    def toggle_fullscreen(self):
        self.cancel_peek()
        self.track.dismiss()
        self.playback_full = not self.playback_full
        self.full_button.setAccessibleName('退出全屏' if self.playback_full else '全屏播放')
        # Qt on Windows performs a restore to normal geometry before maximizing
        # a fullscreen window. Do not change that window's state in this case.
        if self.playback_full and self.isMaximized():
            self.full_surface = PlaybackSurface(self)
            self.focus_mode.hide()
            self.full_surface.layout().addWidget(self.screen_frame)
            self.screen_frame.show()
            self.full_surface.showFullScreen()
            self.blind_explanation()
        elif self.full_surface is not None:
            surface, self.full_surface = self.full_surface, None
            self.screen_slot.addWidget(self.screen_frame)
            self.screen_frame.show()
            self.update_columns()
            surface.hide()
            surface.deleteLater()
        else:
            if self.playback_full:
                self.saved_sizes = self.base_split.sizes(), self.middle_column.sizes()
            self.nav_frame.setVisible(not self.playback_full)
            self.footer.setVisible(not self.playback_full)
            self.update_columns()
            if self.playback_full:
                self.showFullScreen()
            else:
                self.showNormal()
                for splitter, sizes in zip((self.base_split,self.middle_column), self.saved_sizes):
                    if all(sizes):
                        splitter.setSizes(sizes)
        self.full_button.setFocus()
