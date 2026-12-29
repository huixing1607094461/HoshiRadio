"""One local media folder per library. External files are copied only on request."""
from contextlib import ExitStack, nullcontext
from dataclasses import dataclass
from datetime import datetime
import os
from pathlib import Path
import tempfile
import threading

from PySide6.QtCore import Qt, QSize, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QPalette
from PySide6.QtWidgets import (QFileDialog, QListWidget, QListWidgetItem, QStyle,
                               QStyledItemDelegate, QVBoxLayout, QWidget)

import appearance450 as local
from design import button, label, row
from profiles365 import DOWNLOADS, MEDIA, PROFILES


_VIDEO = {'.mp4', '.mkv', '.mov', '.webm', '.avi'}
_INVALID = '请选择本机普通音视频文件。'


def video_name(value):
    name = value.strip()
    stem = name[:-4] if name.lower().endswith('.mp4') else name
    if (not stem or local._reserved(stem) or Path(stem).name != stem or ':' in stem
            or len(stem.encode('utf-16-le')) > 500):
        raise ValueError('文件名无效。')
    return stem + '.mp4'


def directory(home, *, create=False):
    root = home / DOWNLOADS
    if create:
        with local._directory(home):
            try:
                root.mkdir()
            except FileExistsError:
                pass  # Let the pinned checks below reject links without following them.
    with local._directory(root):
        return root


def _permitted(home, path):
    # A profile must not import from a sibling or the installation's guest library.
    if path.is_relative_to(home):
        return not path.is_relative_to(home / PROFILES)
    if home.parent.name.casefold() == PROFILES and path.is_relative_to(home.parent.parent):
        return False
    return not any(part.casefold() == PROFILES for part in path.parts)


def _source_directory(path):
    if path.is_absolute() and path == path.parent:
        # A file originally saved directly on a local volume has no named parent.
        local._local(path / 'file')
        return nullcontext()
    return local._directory(path)


def previous_directory(home, raw):
    try:
        path = Path(raw)
        if path != home / DOWNLOADS and _permitted(home, path):
            with _source_directory(path):
                if _permitted(home, path.resolve(strict=True)):
                    return path
    except (TypeError, OSError, ValueError):
        pass
    return None


def _check(cancel):
    if cancel is not None and cancel.is_set():
        raise InterruptedError


def _publish(tmp, target, cancel):
    # Neither Windows rename nor POSIX link replaces an existing destination.
    for i in range(1, 10001):
        _check(cancel)
        dest = target if i == 1 else target.with_name(f'{target.stem} ({i}){target.suffix}')
        try:
            if os.name == 'nt':
                tmp.rename(dest)
            else:
                os.link(tmp, dest)
            return dest
        except FileExistsError:
            continue
    raise FileExistsError


def copy_one(home, source, name=None, *, cancel=None):
    """Publish a complete, unchanged file without deleting or overwriting media."""
    _check(cancel)
    source = Path(source)
    name = source.name if name is None else name
    suffix = source.suffix.lower()
    if (suffix not in MEDIA or not _permitted(home, source) or Path(name).name != name
            or Path(name).suffix.lower() != suffix):
        raise ValueError(_INVALID)
    local._local(source)
    target = home / DOWNLOADS / name
    local._local(target)
    with ExitStack() as stack:
        stack.enter_context(_source_directory(source.parent))
        stamp = local._stamp(local._pin(source, stack))
        if stamp[2] <= 0 or not _permitted(home, source.resolve(strict=True)):
            raise ValueError(_INVALID)
        root = directory(home, create=True)
        stack.enter_context(local._directory(root))
        if source.parent == root:
            return source
        with source.open('rb') as src:
            if local._stamp(os.fstat(src.fileno())) != stamp:
                raise ValueError(_INVALID)
            stream = tempfile.NamedTemporaryFile(dir=root, suffix='.part', delete=False)
            tmp = Path(stream.name)
            try:
                with stream:
                    while data := src.read(1024 * 1024):
                        _check(cancel)
                        stream.write(data)
                if tmp.stat().st_size != stamp[2] or local._stamp(local._info(source)) != stamp:
                    raise ValueError(_INVALID)
                return _publish(tmp, target, cancel)
            finally:
                tmp.unlink(missing_ok=True)


@dataclass(frozen=True)
class Item:
    path: Path
    size: int
    kind: str
    stamp: tuple

    @property
    def name(self):
        return self.path.name


def scan(home, cancel=None):
    try:
        root = directory(home)
    except FileNotFoundError:
        return ()
    items = []
    with local._directory(root):
        for path in root.iterdir():
            _check(cancel)
            suffix = path.suffix.lower()
            if suffix not in MEDIA:
                continue
            try:
                stamp = local._stamp(local._info(path))
            except (OSError, ValueError):
                continue
            if stamp[2]:
                items.append(Item(path, stamp[2], '视频' if suffix in _VIDEO else '音频', stamp))
    return tuple(sorted(items, key=lambda x: (-x.stamp[3], x.name.casefold())))


def open_local(home, item=None):
    try:
        root = directory(home, create=item is None)
        with local._directory(root):
            path = root
            if item is not None:
                path = item.path
                if (path.parent != root or path.suffix.lower() not in MEDIA
                        or local._stamp(local._info(path)) != item.stamp):
                    return False
            return QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
    except (OSError, ValueError):
        return False


def _size(n):
    for unit in ('B', 'KB', 'MB', 'GB', 'TB'):
        if n < 1024 or unit == 'TB':
            return f'{n} B' if unit == 'B' else f'{n:.1f} {unit}'
        n /= 1024


class _MediaRow(QStyledItemDelegate):
    def sizeHint(self, option, index):
        return QSize(1, option.fontMetrics.height() + 22)

    def paint(self, painter, option, index):
        selected = option.state & QStyle.State_Selected
        hover = option.state & QStyle.State_MouseOver
        palette, metrics = option.palette, option.fontMetrics
        kind, name, size, modified = index.data(Qt.UserRole)
        painter.save()
        painter.fillRect(option.rect, palette.brush(
            QPalette.Highlight if selected else QPalette.AlternateBase if hover else QPalette.Base))
        painter.setPen(palette.color(QPalette.HighlightedText if selected else QPalette.Text))
        rect = option.rect.adjusted(12, 0, -12, 0)
        for text, sample in ((modified, '0000-00-00  00:00'), (size, '999.9  MB')):
            width = metrics.horizontalAdvance(sample) + 16
            if rect.width() > width+140:
                painter.drawText(rect, Qt.AlignVCenter | Qt.AlignRight, text)
                rect.adjust(0, 0, -width, 0)
        painter.drawText(rect, Qt.AlignVCenter | Qt.AlignLeft, kind)
        rect.adjust(metrics.horizontalAdvance(kind) + 18, 0, 0, 0)
        painter.drawText(rect, Qt.AlignVCenter | Qt.AlignLeft,
                         metrics.elidedText(name, Qt.ElideMiddle, rect.width()))
        painter.restore()


class Downloads(QWidget):
    finished = Signal(object, object, str)

    def __init__(self, w):
        super().__init__()
        self.host, self.home = w, w.study_home
        self.items = ()
        self.task = None
        self.closed = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 10, 16, 12)
        self.refresh_btn = button('刷新', self.refresh)
        self.recover_btn = button('找回旧下载', self.recover)
        self.recover_btn.setToolTip('仅复制选中的音视频到本库下载目录，保留原件。')
        self.open_folder = button('打开文件夹', lambda: self.open())
        self.open_file = button('打开文件', self.open_selected, 'go')
        row(layout, label('下载资源', 'head'), None, self.refresh_btn, self.recover_btn)
        self.list = QListWidget()
        self.list.setAccessibleName('本库下载的音视频')
        self.list.setItemDelegate(_MediaRow(self.list))
        self.list.setUniformItemSizes(True)
        self.list.currentRowChanged.connect(self.controls)
        self.list.itemActivated.connect(self.open_selected)
        layout.addWidget(self.list, 1)
        self.message = label('', 'muted')
        self.message.setWordWrap(True)
        row(layout, self.message, self.open_folder, self.open_file).setStretch(0, 1)
        self.finished.connect(self._show, Qt.QueuedConnection)
        self.controls()

    @property
    def busy(self):
        return self.task is not None

    def _current(self):
        return (not self.closed and not self.host.retired and self.home == self.host.study_home)

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()

    def shutdown(self):
        self.closed = True
        if self.task is not None:
            self.task.set()
            self.task = None
        self.items = ()
        self.list.clear()
        self.controls()

    def controls(self):
        enabled = self._current() and not self.busy
        for control in self.recover_btn, self.refresh_btn, self.open_folder:
            control.setEnabled(enabled)
        self.open_file.setEnabled(enabled and 0 <= self.list.currentRow() < len(self.items))

    def recover(self):
        if not self._current() or self.busy:
            return
        old = previous_directory(self.home, self.host.previous_download)
        try:
            start = old or directory(self.home, create=True)
        except (OSError, ValueError):
            self.message.setText('无法读取下载目录，请检查权限后刷新。')
            return
        patterns = ' '.join('*'+suffix for suffix in sorted(MEDIA))
        paths, _ = QFileDialog.getOpenFileNames(
            self, '找回旧下载 · 将复制所选文件并保留原件', str(start),
            f'音视频 ({patterns})')
        if paths:
            self._start(paths)

    def refresh(self):
        self._start(())

    def _start(self, paths):
        if not self._current() or self.busy:
            return
        self.task = cancel = threading.Event()
        home, finished = self.home, self.finished
        self.controls()
        self.message.setText('正在复制所选音视频…' if paths else '正在整理下载资源…')

        def run():
            items, copied, failed = (), 0, 0
            try:
                from download_audio455 import collect
                for path in dict.fromkeys(paths):
                    _check(cancel)
                    try:
                        if copy_one(home, path, cancel=cancel) != Path(path):
                            copied += 1
                    except (OSError, ValueError):
                        failed += 1
                _check(cancel)
                try:
                    failed += collect(home, cancel=cancel)
                except (OSError, ValueError):
                    failed += 1
                items = scan(home, cancel)
                msg = f'共 {len(items)} 个文件' if items else '暂无下载，可点「找回旧下载」选择文件。'
                if paths:
                    msg = f'已复制 {copied} 个，保留原件。' + msg
                if failed:
                    msg += f'　{failed} 个未能整理，请检查文件和磁盘空间。'
            except Exception:
                msg = '无法读取下载目录，请检查权限后刷新。'
            if not cancel.is_set():
                try:
                    finished.emit(cancel, items, msg)
                except RuntimeError:
                    pass  # Window already deleted.

        try:
            threading.Thread(target=run, daemon=True).start()
        except RuntimeError:
            self._show(cancel, (), '无法启动整理任务，请稍后刷新。')

    def _show(self, token, items, msg):
        if token is not self.task or not self._current():
            return
        self.task = None
        i = self.list.currentRow()
        selected = self.items[i].path if 0 <= i < len(self.items) else None
        self.items = items
        self.list.clear()
        for item in items:
            try:
                modified = datetime.fromtimestamp(item.stamp[3] / 1e9).strftime('%Y-%m-%d  %H:%M')
            except (ValueError, OSError, OverflowError):
                modified = '—'
            values = item.kind, item.name, _size(item.size), modified
            record = QListWidgetItem('    '.join(values))
            record.setData(Qt.UserRole, values)
            record.setToolTip(item.name)
            self.list.addItem(record)
        if items:
            self.list.setCurrentRow(next((i for i, item in enumerate(items) if item.path == selected), 0))
        self.message.setText(msg)
        self.controls()

    def open_selected(self):
        i = self.list.currentRow()
        if 0 <= i < len(self.items):
            self.open(self.items[i])

    def open(self, item=None):
        if self._current() and not self.busy and not open_local(self.home, item):
            self.message.setText('无法打开，请刷新并检查文件或默认播放器。')
