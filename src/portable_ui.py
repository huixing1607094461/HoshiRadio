"""First-run choices before opening any guest or account database."""
from datetime import datetime
import os
from pathlib import Path
import queue
import tempfile
import threading

from PySide6.QtCore import QFile, QFileInfo, QStandardPaths, QTimer, Qt
from PySide6.QtWidgets import QDialog, QFileDialog, QLineEdit, QMessageBox, QVBoxLayout

from design import STYLE, Check, button, label, panel, row
import migrate_install as migration
from auth365 import AuthService, AccountError
from update_service import version_key
from storage_paths import (StudyLocationError, bind_study_root, check_destination,
                           local_folder, release_empty_binding, study_root)

WELCOME_DONE = '.hoshi-welcome'


def fresh_install(root):
    # Even a partial library must never be merged with a different installation.
    known = migration.TREES | migration.FILES | {migration.PROFILES}
    return not any(os.path.lexists(folder / name) for folder in {root, study_root(root)} for name in known)


def _desktop(root):
    marker = root / '.desktop-ready'
    try:
        return (migration.ordinary(root) and not migration.ordinary(root / 'HoshiRadio.exe')
                and not migration.ordinary(marker) and marker.stat().st_size == len(root.name)
                and marker.read_bytes() == root.name.encode('ascii'))
    except (OSError, migration.Unsafe):
        return False


def previous_install(root, version, hint=None):
    """Scan siblings only. A verified updater hint may refer to another drive."""
    current = version_key(version)
    if not current or root.name != version or not root.is_absolute() or root.anchor.startswith(('\\', '//')):
        return None
    try:
        if os.name == 'nt':
            import ctypes
            if ctypes.windll.kernel32.GetDriveTypeW(root.anchor) not in (2, 3):
                return None
        if not all(migration.ordinary(p) for p in reversed(root.parents)) or not _desktop(root):
            return None
        if root.resolve(strict=True) != root or not fresh_install(root):
            return None
        # Before 4.6.6 there was no handoff. Never guess between two old libraries.
        candidates = (Path(hint),) if hint is not None else root.parent.iterdir()
        selected = None
        for path in candidates:
            key = version_key(path.name)
            if not key or key >= current:
                continue
            if hint is not None:
                local_folder(path)
            if not _desktop(path) or fresh_install(path):
                continue
            library = study_root(path)
            for name in migration.FILES | migration.TREES | {migration.PROFILES}:
                entry = library / name
                if os.path.lexists(entry) and migration.ordinary(entry) != (name not in migration.FILES):
                    return None
            if selected or any(os.path.lexists(folder / name) for folder in {path, library}
                               for name in (migration.MIGRATING, '.recover461.json')):
                return None
            selected = path
        return selected
    except (OSError, ValueError, RuntimeError):
        return None


def shortcut(root, desktop, version):
    exe = root / 'HoshiRadio.exe'
    path = desktop / f'絵星☆放送部 {version}.lnk'
    if not exe.is_file() or not desktop.is_dir():
        return False
    if not os.path.lexists(path) and not QFile.link(str(exe), str(path)):
        return False
    target = QFileInfo(str(path)).symLinkTarget()
    return bool(target) and Path(target) == exe


def account_warning(source, target):
    try:
        if not any(key.parts for key in migration.libraries(study_root(source))):
            return ''
        old = AuthService.load(source)
        new = AuthService.load(target)
        if old and new and old.host == new.host:
            return ''
    except (AccountError, OSError, migration.Unsafe, StudyLocationError):
        pass
    return ('账号服务缺失或不一致。账号库会保留离线副本，暂时只能使用访客库。'
            '请向发布者取得与旧版相同的账号服务配置，重启后登录原账号。')


def transfer(source, backup, target, result):
    saved = False
    try:
        migration.create_backup(source, backup, target)
        saved = True
        migration.migrate(backup, source, target, apply=True)
    except migration.Unsafe as exc:
        error = str(exc)
    except Exception:
        error = '无法完成复制或校验。请检查可用空间、目录权限和旧版资料是否完整。'
    else:
        result.put(None)
        return
    result.put(error + (f' 已保留完整备份于 {backup}，请先排查原因，以免重复占用空间。' if saved else ''))


def _path_field(title):
    field = QLineEdit()
    field.setAccessibleName(title)
    field.setReadOnly(True)
    field.setFocusPolicy(Qt.ClickFocus)
    field.textChanged.connect(field.setToolTip)
    return field


class Welcome(QDialog):
    def __init__(self, root, version):
        super().__init__()
        self.root = root
        self.version = version
        self.previous = previous_install(root, version, os.environ.get('HOSHIRADIO_UPDATE_FROM'))
        self.setWindowTitle('开始使用 · 絵星☆放送部')
        self.setStyleSheet(STYLE)
        self.resize(580, 490)
        self.results = queue.SimpleQueue()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.busy = False
        self.account_note = ''
        self.update_options = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(10)
        layout.addWidget(label('欢迎来到絵星☆放送部', 'title'))
        self.destination = study_root(root)
        self.bound = self.destination != root
        self.migrated = False
        if self.previous and not self.bound:
            old_data = study_root(self.previous)
            if old_data != self.previous:
                self.destination = self.new_folder(old_data.parent)
        self.entry = _path_field('程序入口')
        self.entry.setText(str(root / 'HoshiRadio.exe'))
        self.entry.setCursorPosition(0)
        row(layout, label('程序入口', 'head'), self.entry).setStretch(1, 1)
        self.browse = button('选择位置…', self.choose_storage)
        self.reset_path = button('跟随程序', lambda: self.show_storage(self.root), 'ghost')
        row(layout, label('学习资料位置', 'head'), None, self.reset_path, self.browse)
        self.location = _path_field('学习资料位置')
        layout.addWidget(self.location)
        self.show_storage(self.destination)
        note = label('课程、下载视频、收藏和复习记录保存在这里。请选择私密目录。识别模型保存在程序目录。', 'muted')
        note.setWordWrap(True)
        layout.addWidget(note)
        box, body = panel()
        layout.addWidget(box)
        title = f'从 {self.previous.name} 继续学习' if self.previous else '已经用过旧版？'
        body.addWidget(label(title, 'head'))
        if self.previous:
            source = label(str(self.previous), 'muted')
            source.setTextFormat(Qt.PlainText)
            source.setWordWrap(True)
            body.addWidget(source)
        tips = label('请先退出旧版。迁移会先备份，再分别复制访客和账号资料。'
                     '登录凭据留在旧版，外部原片保留原路径。', 'muted')
        tips.setWordWrap(True)
        body.addWidget(tips)
        if self.previous:
            self.upgrade = button('备份并迁移…', self.use_previous, 'go')
            self.choices = (self.upgrade, button('选择其他旧版…', self.choose))
            row(body, *self.choices)
        else:
            self.upgrade = button('选择旧版程序目录…', self.choose)
            self.choices = (self.upgrade,)
            body.addWidget(self.upgrade)
        self.link = Check('在桌面创建本版本的快捷方式（可选）')
        self.link.setChecked(False)
        layout.addWidget(self.link)
        self.message = label('请核对旧版目录。选择备份位置后，还需确认迁移。' if self.previous
                             else '首次使用可直接开始，无需注册。', 'muted')
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        self.next = button('全新开始', self.accept, 'ghost' if self.previous else 'go')
        self.quit = button('退出', self.reject, 'ghost')
        row(layout, self.quit, None, self.next)
        (self.upgrade if self.previous else self.next).setDefault(True)

    def new_folder(self, parent):
        return parent / f'HoshiRadio-学习资料-{self.version}'

    def show_storage(self, path):
        self.destination = path
        self.location.setText(str(path))
        self.location.setCursorPosition(0)
        self.browse.setEnabled(not self.bound and not self.busy)
        self.reset_path.setEnabled(self.browse.isEnabled() and path != self.root)

    def choose_storage(self):
        chosen = QFileDialog.getExistingDirectory(self, '选择学习资料的存放位置，将新建本版专用目录',
                                                  str(self.destination.parent))
        if not chosen:
            return
        try:
            target = self.new_folder(Path(chosen))
            check_destination(self.root, target)
        except (OSError, StudyLocationError) as exc:
            self.storage_error(exc)
            return
        self.show_storage(target)
        self.message.setText('确认上方资料目录后，选择全新开始或从旧版迁移。')

    def storage_error(self, exc):
        self.message.setText(str(exc) if isinstance(exc, StudyLocationError)
                             else '无法访问资料位置，请检查磁盘、写入权限或选择其他位置。')

    def save_storage(self):
        try:
            if not fresh_install(self.root):
                raise StudyLocationError('已有学习资料，请退出后重新打开，避免覆盖。')
            bind_study_root(self.root, self.destination)
            return True
        except (OSError, StudyLocationError) as exc:
            self.storage_error(exc)
            return False

    def use_previous(self):
        if previous_install(self.root, self.version, self.previous) != self.previous:
            self.message.setText('无法核实旧版目录，请点「选择其他旧版」重新选择。')
            return
        self.prepare(self.previous)

    def choose(self):
        chosen = QFileDialog.getExistingDirectory(self, '选择包含旧版 HoshiRadio.exe 的目录',
                                                  str(self.root.parent))
        if not chosen:
            return
        source = Path(chosen)
        try:
            local_folder(source)
            valid = source != self.root and (source / 'HoshiRadio.exe').is_file() and not fresh_install(source)
        except (OSError, StudyLocationError) as exc:
            self.storage_error(exc)
            return
        if not valid:
            self.message.setText('请选择另一个包含程序和学习资料的旧版文件夹。')
            return
        self.prepare(source)

    def prepare(self, source):
        try:
            old_data = study_root(source)
        except StudyLocationError as exc:
            self.storage_error(exc)
            return
        location = QFileDialog.getExistingDirectory(self, '选择独立备份的存放位置', str(self.root.parent))
        if not location:
            return
        backup = Path(location) / datetime.now().strftime('放送部-学习资料备份-%Y%m%d-%H%M%S')
        self.account_note = account_warning(source, self.root)
        self.update_options = None
        if source == self.previous and previous_install(self.root, self.version, source) == source:
            from update_ui import load_settings
            try:
                options = load_settings(source)
                if options.get('auto'):
                    self.update_options = {'auto': True, 'download': options.get('download', False)}
            except (OSError, ValueError):
                pass
        question = QMessageBox(self)
        question.setWindowTitle('确认迁移')
        question.setTextFormat(Qt.PlainText)
        question.setText(f'从 {old_data} 复制到 {self.destination}\n\n先保存独立备份到 {backup}\n\n'
                         '备份包含未加密的个人资料，请勿放在共享位置。原目录会保留。'
                         + (self.account_note or '使用账号库需要同一账号服务和重新登录。'))
        question.setStandardButtons(QMessageBox.Ok | QMessageBox.Cancel)
        if self.update_options:
            action = '自动检查并下载更新' if self.update_options['download'] else '自动检查更新'
            keep = Check('沿用旧版设置 · ' + action)
            keep.setChecked(True)
            question.setCheckBox(keep)
        question.setDefaultButton(QMessageBox.Cancel)
        if question.exec() != QMessageBox.Ok:
            return
        if not self.save_storage():
            return
        if self.update_options and not keep.isChecked():
            self.update_options = None
        self.busy = True
        for control in (self.next, self.quit, self.link, self.browse, self.reset_path, *self.choices):
            control.setEnabled(False)
        self.message.setText('正在备份、复制并核对资料。完成前请勿打开旧版。')
        self.timer.start(150)
        threading.Thread(target=transfer, args=(source, backup, self.root, self.results)).start()

    def poll(self):
        if self.results.empty():
            return
        self.timer.stop()
        self.busy = False
        error = self.results.get()
        self.quit.setEnabled(True)
        self.link.setEnabled(True)
        if error:
            self.message.setText('迁移已停止，旧库保留。' + error)
            try:
                if not self.bound:
                    release_empty_binding(self.root, self.destination)
                if fresh_install(self.root):
                    for choice in self.choices:
                        choice.setEnabled(True)
                    self.show_storage(self.destination)
            except (OSError, StudyLocationError):
                self.message.setText(self.message.text() + ' 请保留所有目录，检查磁盘后重新打开。')
            return
        if self.update_options:
            from update_ui import save_settings
            try:
                save_settings(self.root, self.update_options)
            except (OSError, ValueError):
                self.account_note += ' 请到「我的 → 软件更新」重新设置自动检查。'
        self.previous = None
        self.migrated = True
        self.message.setText('学习资料已核对。下一步可从同一旧版目录导入识别资源。' + self.account_note)
        self.next.setText('继续')
        self.next.setEnabled(True)
        self.next.setDefault(True)

    def accept(self):
        if not self.busy and self.next.isEnabled():
            if self.previous and QMessageBox.question(
                    self, '要全新开始吗？', '旧版学习资料会保留在原目录。全新开始后，新版将不再显示迁移入口。',
                    QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel) != QMessageBox.Yes:
                return
            if self.migrated or self.save_storage():
                super().accept()

    def reject(self):
        if not self.busy:
            super().reject()


def first_run(root, version):
    try:
        return _first_run(root, version)
    except StudyLocationError as exc:
        QMessageBox.warning(None, '学习库暂未打开', str(exc))
        return False


def _first_run(root, version):
    from storage_paths import relocation_busy
    if relocation_busy(root):
        QMessageBox.warning(None, '学习库迁移中', '请等待学习资料迁移完成后再打开。')
        return False
    try:
        library = study_root(root)
        if library != root:
            with tempfile.TemporaryFile(dir=library):
                pass
    except OSError:
        QMessageBox.warning(None, '学习库暂未打开', '学习目录不可写，请检查原磁盘及其权限后重试。')
        return False
    if any(os.path.lexists(folder / migration.MIGRATING) for folder in {root, library}):
        QMessageBox.warning(None, '学习库迁移中', '请等其他窗口完成迁移。若上次迁移意外中断，请保留此目录，'
                            '从旧版继续学习，并在新的空目录重试。')
        return False
    try:
        with tempfile.TemporaryFile(dir=root):
            pass
    except OSError:
        QMessageBox.warning(None, '程序目录不可写', '请完整解压到自己有写入权限的文件夹后重新打开。')
        return False
    if not fresh_install(root) or os.path.lexists(root / WELCOME_DONE):
        return True
    welcome = Welcome(root, version)
    if not welcome.exec():
        return False
    # A new guest may exit before a single database has been created.
    if fresh_install(root):
        try:
            (root / WELCOME_DONE).touch(exist_ok=False)
        except FileExistsError:
            pass
        except OSError:
            QMessageBox.information(None, '无法记录首次选择', '下次启动可能再次显示欢迎页。')
    if welcome.link.isChecked():
        desktop = QStandardPaths.writableLocation(QStandardPaths.DesktopLocation)
        if not desktop or not shortcut(root, Path(desktop), version):
            QMessageBox.information(None, '未创建快捷方式', '请直接打开本目录中的 HoshiRadio.exe。已有入口不会被覆盖。')
    return True
