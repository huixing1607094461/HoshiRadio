"""Save a theme immediately, keeping background and layout edits separate."""
from dataclasses import replace

from PySide6.QtCore import Qt, QSignalBlocker, Signal
from PySide6.QtWidgets import QButtonGroup, QFileDialog, QHBoxLayout, QScrollArea, QVBoxLayout, QWidget

from appearance import SlideLoader
from appearance450 import MINUTES, Settings
from design import Check, Choice, button, label, panel, row
from theme_tiles456 import ThemeTile
from themes454 import THEMES
from twilight import Landscape


class AppearancePage(QWidget):
    finished = Signal(int)

    def __init__(self, w, controller):
        super().__init__(w)
        self.setAccessibleName('外观')
        self.controller = controller
        self.closed = False
        self.loader = SlideLoader(self)
        self.loader.ready.connect(self.loaded)
        self.folder = ''
        self.names = ()
        self.slide = None
        self.advancing_from = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        layout.addWidget(scroll, 1)
        body = QWidget()
        scroll.setWidget(body)
        box = QVBoxLayout(body)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(10)

        header = QHBoxLayout()
        header.setSpacing(10)
        box.addLayout(header)
        options, controls = panel(10)
        header.addWidget(options, 1)
        intro = QVBoxLayout()
        intro.setSpacing(4)
        intro.addWidget(label('界面主题', 'head'))
        self.theme_note = label('', 'muted')
        intro.addWidget(self.theme_note)
        intro.addWidget(label('选择后立即生效并保存。', 'muted'))
        self.themes = {}
        group = QButtonGroup(self)
        for key in THEMES:
            choice = ThemeTile(key)
            choice.clicked.connect(lambda _, k=key: self.choose_theme(k))
            group.addButton(choice)
            self.themes[key] = choice
        row(controls, *self.themes.values()).insertLayout(0, intro, 1)
        options, controls = panel(14, 4)
        header.addWidget(options)
        controls.addWidget(label('布局', 'head'))
        self.compact = Check('紧凑布局')
        self.compact.setToolTip('缩小导航栏、页面边距和台词行距。')
        self.simple = Check('简洁播放')
        self.simple.setToolTip('单句循环、逐句停和 A–B 移到播放栏「⋯」。')
        self.compact.setChecked(controller.settings.compact)
        self.simple.setChecked(controller.settings.simple)
        self.compact.toggled.connect(self.sync)
        self.simple.toggled.connect(self.sync)
        row(controls, self.compact, self.simple, gap=16)
        controls.addWidget(label('简洁播放将部分操作移到「⋯」。', 'muted'))

        self.preview = Landscape(wide=True)
        self.preview.setAccessibleName('横幅预览')
        self.preview.setMinimumHeight(120)
        self.preview.setMaximumHeight(214)
        hero = QVBoxLayout(self.preview)
        hero.setContentsMargins(24, 16, 24, 16)
        hero.addStretch()
        hero.addWidget(label('横幅预览', 'heroLabel'))
        hero.addWidget(label('絵星☆放送部', 'heroTitle'))
        hero.addWidget(label('从喜欢的节目，听懂第一句。', 'white'))
        hero.addStretch()
        box.addWidget(self.preview, 1)

        pictures, controls = panel(14, 8)
        box.addWidget(pictures)
        self.state = label('', 'tag')
        self.choose = button('选择图片目录…', self.choose_folder)
        self.picker = Choice()
        self.picker.setAccessibleName('选择预览图片')
        self.picker.setPlaceholderText('选择目录后可挑选图片')
        self.picker.setSizeAdjustPolicy(Choice.AdjustToMinimumContentsLengthWithIcon)
        self.picker.setMinimumContentsLength(10)
        self.picker.currentIndexChanged.connect(self.pick)
        self.reset = button('恢复固定彩羽', self.restore)
        row(controls, self.state, self.choose, self.picker, self.reset).setStretch(2, 1)
        self.rotation_controls(controls)
        info = label('只读取所选目录第一层的 JPG、PNG、WebP、BMP 图片。单张最多 32 MiB、3200 万像素。', 'muted')
        info.setWordWrap(True)
        controls.addWidget(info)

        footer, actions = panel(12)
        self.message = label('')
        self.message.setWordWrap(True)
        self.defaults = button('重置背景与布局', self.restore_defaults)
        self.defaults.setToolTip('恢复固定彩羽，关闭轮播、紧凑布局和简洁播放。')
        self.cancel_btn = button('取消', self.reject)
        self.apply_btn = button('应用', self.apply, 'go')
        row(actions, self.message, self.defaults, self.cancel_btn, self.apply_btn).setStretch(0, 1)
        layout.addWidget(footer)
        for action in (self.choose, self.reset, self.next_btn, self.stop,
                       self.defaults, self.cancel_btn, self.apply_btn):
            action.setMinimumHeight(36)

        controller.changed.connect(self.show_theme)
        self.show_theme()
        if controller.slide is not None or controller.failed:
            self.loaded(controller.slide)
        else:
            self.restore()
        if not controller.failed:
            self.message.setText('「应用」和「取消」只影响背景与布局。')

    def rotation_controls(self, box):
        self.order = Choice()
        self.order.setAccessibleName('换图顺序')
        self.order.addItem('按文件名', False)
        self.order.addItem('随机', True)
        self.next_btn = button('换一张', self.advance)
        self.next_btn.setToolTip('按所选顺序预览下一张，跳过损坏图片')
        self.startup = Check('启动时换图')
        self.interval = Choice()
        self.interval.setAccessibleName('定时轮播间隔')
        for minutes in MINUTES:
            self.interval.addItem(f'每 {minutes} 分钟' if minutes else '关闭定时轮播', minutes)
        self.stop = button('停止轮播', self.stop_rotation)
        self.stop.setToolTip('关闭启动换图和定时轮播，保留当前图片。点「应用」生效。')
        row(box, self.order, self.next_btn, None, self.startup, self.interval, self.stop)
        self.rotation = label('', 'muted')
        self.rotation.setWordWrap(True)
        box.addWidget(self.rotation)
        self.order.currentIndexChanged.connect(self.update_rotation)
        self.startup.toggled.connect(self.update_rotation)
        self.interval.currentIndexChanged.connect(self.update_rotation)

    @property
    def theme(self):
        return self.controller.settings.theme

    def show_theme(self):
        self.themes[self.theme].setChecked(True)
        for key, tile in self.themes.items():
            tile.setFocusPolicy(Qt.StrongFocus if key == self.theme else Qt.ClickFocus)
        mode = THEMES[self.controller.colors.mode].name
        self.theme_note.setText(f'当前为{mode}')

    def choose_theme(self, key):
        if self.closed:
            return
        saved = key == self.theme or self.controller.set_theme(key)
        self.show_theme()
        if not saved:
            if self.themes[key].hasFocus():
                self.themes[self.theme].setFocus()
            self.theme_note.setText('主题保存失败，请重试。')
            return
        self.sync()

    def restore_defaults(self):
        self.compact.setChecked(False)
        self.simple.setChecked(False)
        self.restore()
        self.message.setText('点「应用」后重置背景与布局，保留主题和本机图片。')

    @property
    def settings(self):
        return self.options(self.slide.settings if self.slide else Settings())

    def sync(self):
        settings = self.settings
        if self.slide is not None:
            self.slide = replace(self.slide, settings=settings)
        if not self.loader.busy:
            self.preview.set_background(self.slide.image if self.slide else None, settings)

    def choose_folder(self):
        folder = QFileDialog.getExistingDirectory(
            self, '选择本机图片目录', '', QFileDialog.ShowDirsOnly | QFileDialog.DontResolveSymlinks)
        if folder and self.isVisible():
            self.set_picker(folder)
            self.request(Settings(folder))

    def set_picker(self, folder, names=(), name=''):
        self.folder = folder
        with QSignalBlocker(self.picker):
            if self.names != names:
                self.names = names
                self.picker.clear()
                for candidate in names:
                    self.picker.addItem(candidate, candidate)
            self.picker.setCurrentIndex(self.picker.findData(name))
        self.picker.setEnabled(bool(names))

    def pick(self, index):
        if index >= 0 and self.folder:
            self.request(Settings(self.folder, self.picker.itemData(index)))

    def options(self, settings):
        # Preserve earlier reading and image effects even after changing the folder.
        return replace(self.controller.settings, folder=settings.folder, name=settings.name,
                       shuffle=bool(settings.folder) and self.order.currentData(),
                       startup=bool(settings.folder) and self.startup.isChecked(),
                       minutes=self.interval.currentData() if settings.folder else 0,
                       compact=self.compact.isChecked(), simple=self.simple.isChecked())

    def update_rotation(self):
        active = self.slide is not None
        for control in (self.order, self.startup, self.interval, self.next_btn):
            control.setEnabled(active)
        self.stop.setEnabled(active and bool(self.startup.isChecked() or self.interval.currentData()))
        if not active:
            self.rotation.setText('选好本机图片后，可设置启动换图和定时轮播。')
            return
        settings = self.options(self.slide.settings)
        self.slide = replace(self.slide, settings=settings)
        modes = []
        if settings.startup:
            modes.append('每次启动时换图')
        if settings.minutes:
            modes.append(f'每 {settings.minutes} 分钟换图')
        status = '，'.join(modes) or '固定显示当前图片'
        self.rotation.setText(f'应用后，{status}。只有一张可用图片时保持原图。')
        self.message.setText('点「应用」确认换图设置。取消会保留原图和剩余计时。')

    def stop_rotation(self):
        with QSignalBlocker(self.startup), QSignalBlocker(self.interval):
            self.startup.setChecked(False)
            self.interval.setCurrentIndex(0)
        self.update_rotation()
        self.message.setText('点「应用」后停止自动换图，保留当前预览图。')

    def advance(self):
        if self.slide:
            self.request(self.slide.settings, advance=True)

    def request(self, settings, *, advance=False):
        self.advancing_from = settings.name if advance else None
        self.slide = None
        self.update_rotation()
        self.apply_btn.setEnabled(False)
        self.state.setText('正在读取')
        self.message.setText('正在读取本机图片，可以重新选图或取消。')
        self.loader.request(self.options(settings), advance=advance)

    def loaded(self, slide):
        self.slide = slide
        self.apply_btn.setEnabled(slide is not None)
        if slide is None:
            self.sync()
            self.update_rotation()
            self.state.setText('暂用固定彩羽')
            self.message.setText('无法预览。请另选可读图片或目录，也可以恢复固定彩羽。')
            return
        self.set_picker(slide.settings.folder, slide.names, slide.settings.name)
        with QSignalBlocker(self.order), QSignalBlocker(self.startup), QSignalBlocker(self.interval):
            self.order.setCurrentIndex(self.order.findData(slide.settings.shuffle))
            self.startup.setChecked(slide.settings.startup)
            self.interval.setCurrentIndex(self.interval.findData(slide.settings.minutes))
        self.update_rotation()
        self.sync()
        self.state.setText(f'本地图片  {self.picker.currentIndex()+1} / {self.picker.count()}')
        if self.advancing_from == slide.settings.name:
            self.message.setText('没有其他可用图片。添加图片后可再点「换一张」。')
        self.advancing_from = None

    def restore(self):
        self.loader.cancel()
        self.slide = None
        self.advancing_from = None
        self.order.setCurrentIndex(0)
        self.startup.setChecked(False)
        self.interval.setCurrentIndex(0)
        self.update_rotation()
        self.set_picker('')
        self.sync()
        self.state.setText('固定彩羽')
        self.message.setText('点「应用」后使用固定彩羽，保留本机图片。')
        self.apply_btn.setEnabled(True)

    def apply(self):
        if self.closed or not self.apply_btn.isEnabled() or self.loader.busy:
            return
        if self.controller.apply(self.slide, self.settings):
            self.finish(1)
        else:
            self.message.setText('无法应用，原设置已保留。请重新选图或稍后重试。')

    def finish(self, result):
        if not self.closed:
            self.closed = True
            self.loader.cancel()
            self.finished.emit(result)

    def reject(self):
        self.finish(0)

    def closeEvent(self, event):
        self.reject()
        event.accept()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.reject()
        else:
            super().keyPressEvent(event)
