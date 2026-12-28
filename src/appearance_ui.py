"""Preview the banner and reading preferences before applying them."""
from dataclasses import replace

from PySide6.QtCore import Qt, QSignalBlocker
from PySide6.QtWidgets import QDialog, QFileDialog, QGridLayout, QSlider, QTabWidget, QVBoxLayout

from appearance import SlideLoader
from appearance450 import MINUTES, Settings
from design import Check, Choice, button, label, panel, row
from reading453 import family
from themes454 import THEMES, preset
from twilight import Landscape


class AppearanceDialog(QDialog):
    def __init__(self, w, controller):
        super().__init__(w)
        self.setAttribute(Qt.WA_DontShowOnScreen, w.testAttribute(Qt.WA_DontShowOnScreen))
        self.setWindowModality(Qt.WindowModal)
        self.setWindowTitle('外观')
        self.setMinimumSize(570, 506)
        self.resize(740, 560)
        self.controller = controller
        self.loader = SlideLoader(self)
        self.loader.ready.connect(self.loaded)
        self.finished.connect(self.loader.cancel)
        self.folder = ''
        self.names = ()
        self.slide = None
        self.theme = controller.settings.theme
        self.advancing_from = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(11)
        self.state = label('', 'tag')
        row(layout, label('外观预览', 'title'), None, self.state)
        self.preview = Landscape(wide=True)
        self.preview.setAccessibleName('横幅预览')
        self.preview.setMinimumHeight(146)
        hero = QVBoxLayout(self.preview)
        hero.setContentsMargins(24, 18, 24, 18)
        hero.addWidget(label('横幅预览', 'heroLabel'))
        hero.addWidget(label('絵星☆放送部', 'heroTitle'))
        hero.addWidget(label('从喜欢的节目，听懂第一句。', 'white'))
        hero.addStretch()
        layout.addWidget(self.preview, 1)

        self.choose = button('选择图片目录…', self.choose_folder)
        self.picker = Choice()
        self.picker.setAccessibleName('选择预览图片')
        self.picker.setPlaceholderText('选择目录后可挑选图片')
        self.picker.setSizeAdjustPolicy(Choice.AdjustToMinimumContentsLengthWithIcon)
        self.picker.setMinimumContentsLength(12)
        self.picker.currentIndexChanged.connect(self.pick)
        self.reset = button('恢复固定彩羽', self.restore)
        row(layout, self.choose, self.picker, self.reset).setStretch(1, 1)

        self.tabs = QTabWidget()
        self.tabs.setStyleSheet("""
            QTabWidget::pane {border:none}
            QTabBar::tab {padding:7px 16px;color:#515979;background:#eeeff8;border-radius:7px}
            QTabBar::tab:selected {color:white;background:#534bc0}
            QTabBar::tab:focus {border:1px solid #8273ef}
        """)
        self.rotation_tab()
        self.effects_tab(controller.settings)
        self.layout_tab()
        self.theme_tab()
        self.set_layout(controller.settings)
        layout.addWidget(self.tabs)
        self.message = label('')
        self.message.setWordWrap(True)
        self.cancel_btn = button('取消', self.reject)
        self.apply_btn = button('应用', self.apply, 'go')
        row(layout, self.message, self.cancel_btn, self.apply_btn).setStretch(0, 1)
        for action in (self.choose, self.reset, self.next_btn, self.stop, self.reset_effects,
                       self.reset_layout, self.defaults, self.cancel_btn, self.apply_btn):
            action.setAutoDefault(False)
            action.setMinimumHeight(36)

        if controller.slide is not None or controller.failed:
            self.loaded(controller.slide)
        else:
            self.restore()

    def rotation_tab(self):
        controls, box = panel(12, 8)
        controls.setStyleSheet('QComboBox:disabled {color:#858ba5;background:#f4f5fa}')
        self.tabs.addTab(controls, '轮播')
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
        box.addStretch()
        info = label('只读取所选目录第一层的 JPG、PNG、WebP、BMP 图片。\n'
                     '单张最多 32 MiB、3200 万像素。图片和目录信息仅在本机使用。', 'muted')
        info.setWordWrap(True)
        box.addWidget(info)
        self.order.currentIndexChanged.connect(self.update_rotation)
        self.startup.toggled.connect(self.update_rotation)
        self.interval.currentIndexChanged.connect(self.update_rotation)

    def effects_tab(self, settings):
        controls, box = panel(12, 6)
        self.tabs.addTab(controls, '可读性')
        grid = QGridLayout()
        grid.setColumnStretch(1, 1)
        grid.setVerticalSpacing(2)
        box.addLayout(grid)
        self.brightness = QSlider(Qt.Horizontal)
        self.mask = QSlider(Qt.Horizontal)
        self.blur = QSlider(Qt.Horizontal)
        self.readouts = []
        for i, (slider, title, low, high, initial) in enumerate((
                (self.brightness, '亮度', -50, 50, settings.brightness),
                (self.mask, '额外遮罩', 0, 80, settings.mask),
                (self.blur, '模糊', 0, 20, settings.blur))):
            slider.setAccessibleName(title)
            slider.setRange(low, high)
            slider.setValue(initial)
            slider.setMinimumHeight(26)
            slider.valueChanged.connect(self.update_effects)
            name = label(title)
            name.setBuddy(slider)
            value = label('', 'timecode')
            value.setFixedWidth(58)
            value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            grid.addWidget(name, i, 0)
            grid.addWidget(slider, i, 1)
            grid.addWidget(value, i, 2)
            self.readouts.append(value)
        self.reset_effects = button('恢复可读性默认值', lambda: self.set_effects(Settings()))
        help_text = label('只调整横幅背景。遮罩越深，白字越清晰。', 'muted')
        help_text.setWordWrap(True)
        row(box, help_text, self.reset_effects).setStretch(0, 1)

    def layout_tab(self):
        controls, box = panel(12, 4)
        self.tabs.addTab(controls, '字体与布局')
        self.typeface = Choice()
        self.typeface.setAccessibleName('精听字体')
        for name, key in (('默认', 'auto'), ('黑体', 'gothic'), ('宋体', 'serif')):
            self.typeface.addItem(name, key)
        self.text_size = Choice()
        self.text_size.setAccessibleName('精听字号')
        for name, size in (('标准', 0), ('较大', 2), ('大号', 4)):
            self.text_size.addItem(name, size)
        self.reset_layout = button('恢复字体与布局', lambda: self.set_layout(Settings()))
        row(box, label('精听字体'), self.typeface, label('字号'), self.text_size,
            None, self.reset_layout)
        self.sample_jp = label('明日〔あした〕も聞こう。')
        self.sample_zh = label('明天也一起听吧。')
        row(box, self.sample_jp, self.sample_zh, None, gap=16)
        self.compact = Check('紧凑布局')
        self.simple = Check('简洁播放')
        row(box, self.compact, label('缩小导航栏、页面边距和台词行距。', 'muted'), None)
        row(box, self.simple, label('单句循环、逐句停和 A–B 移到播放栏「⋯」。', 'muted'), None)
        self.typeface.currentIndexChanged.connect(self.update_layout)
        self.text_size.currentIndexChanged.connect(self.update_layout)
        self.compact.toggled.connect(self.update_layout)
        self.simple.toggled.connect(self.update_layout)

    def theme_tab(self):
        controls, box = panel(10, 5)
        self.tabs.addTab(controls, '主题')
        grid = QGridLayout()
        grid.setVerticalSpacing(5)
        box.addLayout(grid)
        self.themes = {}
        for i, (key, theme) in enumerate(THEMES.items()):
            choice = button(theme.name, lambda _, k=key: self.choose_theme(k))
            choice.setAutoDefault(False)
            choice.setCheckable(True)
            choice.setAutoExclusive(True)
            choice.setMinimumHeight(34)
            choice.setStyleSheet(f"""
                QPushButton {{background:{theme.surface};color:#252945;
                             border:2px solid {theme.surface};padding:4px}}
                QPushButton:hover {{border-color:{theme.accent}}}
                QPushButton:checked {{background:{theme.accent};color:white;border-color:{theme.accent}}}
                QPushButton:focus {{border:2px dashed {theme.accent}}}
                QPushButton:checked:focus {{border-color:white}}
            """)
            grid.addWidget(choice, i // 3, i % 3)
            grid.setColumnStretch(i % 3, 1)
            self.themes[key] = choice
        self.themes[self.theme].setChecked(True)
        self.theme_note = label('', 'muted')
        self.defaults = button('恢复全部外观默认值', self.restore_defaults)
        self.defaults.setToolTip('恢复固定彩羽、关闭轮播并重置所有外观设置，保留本机图片。')
        row(box, self.theme_note, None, self.defaults)

    def choose_theme(self, key):
        self.theme = key
        self.themes[key].setChecked(True)
        settings = preset(self.settings, key)
        self.set_effects(settings)
        self.set_layout(settings)
        if self.apply_btn.isEnabled():
            self.message.setText('保留当前选图和轮播。点「应用」后使用预览的主题。')

    def restore_defaults(self):
        self.restore()
        self.choose_theme('rainbow')
        self.message.setText('点「应用」后恢复默认外观并停止轮播。本机图片会保留。')

    def set_layout(self, settings):
        with (QSignalBlocker(self.typeface), QSignalBlocker(self.text_size),
              QSignalBlocker(self.compact), QSignalBlocker(self.simple)):
            self.typeface.setCurrentIndex(self.typeface.findData(settings.font))
            self.text_size.setCurrentIndex(self.text_size.findData(settings.size))
            self.compact.setChecked(settings.compact)
            self.simple.setChecked(settings.simple)
        self.update_layout()

    def update_layout(self):
        s = self.sync_draft()
        self.sample_jp.setStyleSheet(f'font:600 {17+s.size}px "{family(s.font)}";color:#272845')
        self.sample_zh.setStyleSheet(f'font:{14+s.size}px "{family(s.font, chinese=True)}";color:#676b92')
        self.reset_layout.setEnabled(s.font != 'auto' or bool(s.size) or s.compact or s.simple)

    @property
    def settings(self):
        base = self.slide.settings if self.slide else Settings()
        return replace(base, brightness=self.brightness.value(),
                       mask=self.mask.value(), blur=self.blur.value(),
                       font=self.typeface.currentData(), size=self.text_size.currentData(),
                       compact=self.compact.isChecked(), simple=self.simple.isChecked(), theme=self.theme)

    def sync_draft(self):
        s = self.settings
        if self.slide is not None:
            self.slide = replace(self.slide, settings=s)
        custom = ' · 自定义' if preset(s, s.theme) != s else ''
        layout = '紧凑布局' if s.compact else '常规布局'
        player = '简洁播放' if s.simple else '完整播放'
        self.theme_note.setText(f'{THEMES[s.theme].name}{custom}\n'
                                f'{self.typeface.currentText()} · {self.text_size.currentText()} · {layout} · {player}')
        return s

    def update_effects(self):
        settings = self.sync_draft()
        for field, text in zip(self.readouts, (str(settings.brightness), f'{settings.mask}%',
                                              str(settings.blur))):
            field.setText(text)
        self.reset_effects.setEnabled(any((settings.brightness, settings.mask, settings.blur)))
        if not self.loader.busy:
            self.preview.set_background(self.slide.image if self.slide else None, settings)

    def set_effects(self, settings):
        for slider, value in ((self.brightness, settings.brightness), (self.mask, settings.mask),
                              (self.blur, settings.blur)):
            with QSignalBlocker(slider):
                slider.setValue(value)
        self.update_effects()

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
        return replace(settings, shuffle=self.order.currentData(),
                       startup=self.startup.isChecked(), minutes=self.interval.currentData())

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
        self.message.setText('点「应用」后生效。取消会保留原设置和剩余计时。')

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
        self.update_effects()
        self.apply_btn.setEnabled(slide is not None)
        if slide is None:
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
        self.update_effects()
        self.state.setText('固定彩羽')
        self.message.setText('点「应用」后使用固定彩羽，保留本机图片。')
        self.apply_btn.setEnabled(True)

    def apply(self):
        if not self.apply_btn.isEnabled() or self.loader.busy:
            return
        if self.controller.apply(self.slide, self.settings):
            self.accept()
        else:
            self.message.setText('无法应用，原设置已保留。请重新选图或稍后重试。')
