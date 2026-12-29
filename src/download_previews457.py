"""Visible download thumbnails. Only the GUI thread owns the bounded memory cache."""
from collections import OrderedDict
from contextlib import ExitStack
import os
import threading

from PySide6.QtCore import QObject, Qt, QTimer, Signal

import appearance450 as local
from profiles365 import DOWNLOADS, MEDIA


_LIMIT = 128  # Normal cache, about 34 MiB at 352 × 198 × 4 bytes per image.
_MAX_VISIBLE = 512  # Temporarily fit a larger viewport, including 4K at 100%.
_WORKERS = 2


def _read(home, item, cancel):
    path = item.path
    if cancel.is_set() or path.parent != home / DOWNLOADS or path.suffix.lower() not in MEDIA:
        return None
    local._local(path)
    with local._directory(path.parent), ExitStack() as stack:
        if local._stamp(local._pin(path, stack)) != item.stamp:
            return None
        with path.open('rb') as stream:
            if cancel.is_set() or local._stamp(os.fstat(stream.fileno())) != item.stamp:
                return None
            from media_preview457 import preview
            image = preview(stream, item.kind == '视频', cancel)
        if (cancel.is_set() or image is None or image.isNull()
                or local._stamp(local._info(path)) != item.stamp):
            return None
    if image.width() > 352 or image.height() > 198:
        image = image.scaled(352, 198, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    return image


def _run(home, item, cancel, finished):
    try:
        image = _read(home, item, cancel)
    except Exception:
        image = None  # A locked or invalid file keeps its original file icon.
    try:
        finished.emit(cancel, image)
    except RuntimeError:
        pass  # The window has already been deleted.


class Previews(QObject):
    finished = Signal(object, object)

    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.grid = view.list
        self.grid.previews = self
        self.active = False
        self.cache = OrderedDict()
        self.capacity = _LIMIT
        self.workers = {}
        self.delay = QTimer(self)
        self.delay.setSingleShot(True)
        self.delay.timeout.connect(self._load)
        self.grid.resized.connect(self.schedule)
        self.grid.verticalScrollBar().valueChanged.connect(self.schedule)
        self.finished.connect(self._done, Qt.QueuedConnection)

    def image(self, row):
        if self._ready() and 0 <= row < len(self.view.items):
            return self.cache.get(self.view.items[row])
        return None

    def _ready(self):
        return self.active and self.view._current() and self.view.isVisible()

    def stop(self):
        self.active = False
        self.delay.stop()
        for cancel in self.workers:
            cancel.set()
        self._trim(0 if self.view.closed else _LIMIT)

    def _trim(self, capacity):
        self.capacity = capacity
        while len(self.cache) > capacity:
            self.cache.popitem(last=False)

    def start(self):
        # Reuse unchanged successes only. Refresh must retry previously unreadable files.
        present = set(self.view.items)
        self.cache = OrderedDict((item, image) for item, image in self.cache.items()
                                 if image is not None and item in present)
        self.active = True
        self.schedule()

    def schedule(self):
        if self._ready():
            self.delay.start(45)

    def _load(self):
        if not self._ready():
            return
        visible = self.grid.visible_rows()[:_MAX_VISIBLE]
        for cancel, row in self.workers.items():
            if row not in visible:
                cancel.set()
        busy = {row for cancel, row in self.workers.items() if not cancel.is_set()}
        remaining = []
        for row in visible:
            item = self.view.items[row]
            if item in self.cache:
                self.cache.move_to_end(item)
            elif row not in busy:
                remaining.append(row)
        self._trim(max(_LIMIT, len(visible)))
        for row in remaining[:_WORKERS-len(self.workers)]:
            cancel = threading.Event()
            self.workers[cancel] = row
            args = self.view.home, self.view.items[row], cancel, self.finished
            try:
                threading.Thread(target=_run, args=args, daemon=True).start()
            except RuntimeError:
                self.finished.emit(cancel, None)

    def _done(self, cancel, image):
        row = self.workers.pop(cancel, None)
        if row is None or not self._ready():
            return
        if not cancel.is_set():
            self.cache[self.view.items[row]] = image
            self._trim(self.capacity)
            self.grid.viewport().update(self.grid.visualItemRect(self.grid.item(row)))
        if not self.delay.isActive():
            self._load()
