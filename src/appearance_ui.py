"""Preview a local banner without changing the active window until Apply."""
from PySide6.QtCore import Qt, QSignalBlocker
from PySide6.QtWidgets import QDialog, QFileDialog, QVBoxLayout

from appearance import SlideLoader
from appearance450 import Settings
from design import Choice, button, label, row
from twilight import Landscape


class AppearanceDialog(QDialog):
    def __init__(self, w, controller):
        super().__init__(w)
        self.setAttribute(Qt.WA_DontShowOnScreen, w.testAttribute(Qt.WA_DontShowOnScreen))
        self.setWindowModality(Qt.WindowModal)
        self.setWindowTitle('外观')
        self.setMinimumSize(500, 396)
        self.resize(720, 440)
        self.controller = controller
        self.loader = SlideLoader(self)
        self.loader.ready.connect(self.loaded)
        self.finished.connect(self.loader.cancel)
        self.folder = ''
        self.names = ()
        self.slide = None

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
        self.message = label('')
        self.message.setWordWrap(True)
        self.cancel_btn = button('取消', self.reject)
        self.apply_btn = button('应用', self.apply, 'go')
        row(layout, self.message, self.cancel_btn, self.apply_btn).setStretch(0, 1)
        for action in (self.choose, self.reset, self.cancel_btn, self.apply_btn):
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

    def request(self, settings):
        self.slide = None
        self.apply_btn.setEnabled(False)
        self.state.setText('正在读取')
        self.message.setText('正在读取本机图片，可以重新选图或取消。')
        self.loader.request(settings)

    def loaded(self, slide):
        self.slide = slide
        self.preview.set_background(slide.image if slide else None)
        self.apply_btn.setEnabled(slide is not None)
        if slide is None:
            self.state.setText('暂用固定彩羽')
            self.message.setText('无法预览。请另选可读图片或目录，也可以恢复固定彩羽。')
            return
        self.set_picker(slide.settings.folder, slide.names, slide.settings.name)
        self.state.setText(f'本地图片  {self.picker.currentIndex()+1} / {self.picker.count()}')
        self.message.setText('点「应用」后更换横幅。取消将保留原设置。')

    def restore(self):
        self.loader.cancel()
        self.slide = None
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
