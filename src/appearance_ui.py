"""Preview a local banner without changing the active window until Apply."""
from dataclasses import replace

from PySide6.QtCore import Qt, QSignalBlocker
from PySide6.QtWidgets import QDialog, QFileDialog, QVBoxLayout

from appearance import SlideLoader
from appearance450 import MINUTES, Settings
from design import Check, Choice, button, label, panel, row
from twilight import Landscape


class AppearanceDialog(QDialog):
    def __init__(self, w, controller):
        super().__init__(w)
        self.setAttribute(Qt.WA_DontShowOnScreen, w.testAttribute(Qt.WA_DontShowOnScreen))
        self.setWindowModality(Qt.WindowModal)
        self.setWindowTitle('外观')
        self.setMinimumSize(570, 476)
        self.resize(740, 530)
        self.controller = controller
        self.loader = SlideLoader(self)
        self.loader.ready.connect(self.loaded)
        self.finished.connect(self.loader.cancel)
        self.folder = ''
        self.names = ()
        self.slide = None
        self.advancing_from = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(11)
        self.state = label('', 'tag')
        row(layout, label('横幅背景', 'title'), None, self.state)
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
        info = label('只读取所选目录第一层的 JPG、PNG、WebP、BMP 图片。\n'
                     '单张最多 32 MiB、3200 万像素。图片和目录信息仅在本机使用。', 'muted')
        info.setWordWrap(True)
        layout.addWidget(info)
        controls, box = panel(10, 6)
        controls.setStyleSheet('QComboBox:disabled {color:#858ba5;background:#f4f5fa}')
        layout.addWidget(controls)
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
        self.message = label('')
        self.message.setWordWrap(True)
        self.cancel_btn = button('取消', self.reject)
        self.apply_btn = button('应用', self.apply, 'go')
        row(layout, self.message, self.cancel_btn, self.apply_btn).setStretch(0, 1)
        for action in (self.choose, self.reset, self.next_btn, self.stop, self.cancel_btn, self.apply_btn):
            action.setAutoDefault(False)
            action.setMinimumHeight(36)

        if controller.slide is not None or controller.failed:
            self.loaded(controller.slide)
        else:
            self.restore()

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
        self.preview.set_background(slide.image if slide else None)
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
        self.preview.set_background(None)
        self.state.setText('固定彩羽')
        self.message.setText('点「应用」后使用固定彩羽，保留本机图片。')
        self.apply_btn.setEnabled(True)

    def apply(self):
        if not self.apply_btn.isEnabled() or self.loader.busy:
            return
        if self.controller.apply(self.slide):
            self.accept()
        else:
            self.message.setText('无法应用，原设置已保留。请重新选图或稍后重试。')
