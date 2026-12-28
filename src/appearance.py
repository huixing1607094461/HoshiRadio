"""Window-owned banner preferences. Only worker threads decode personal images."""
import threading

from PySide6.QtCore import QObject, Qt, Signal

import appearance450 as files
from twilight import Landscape


class SlideLoader(QObject):
    ready = Signal(object)
    finished = Signal(object, object)

    def __init__(self, parent):
        super().__init__(parent)
        self.task = None
        self.finished.connect(self._deliver, Qt.QueuedConnection)

    @property
    def busy(self):
        return self.task is not None

    def cancel(self):
        if self.task is not None:
            self.task.set()
            self.task = None

    def request(self, settings):
        self.cancel()
        self.task = stop = threading.Event()
        finished = self.finished

        def decode():
            try:
                slide = files.load_slide(settings, cancel=stop)
            except (OSError, ValueError, TypeError, RuntimeError, MemoryError, OverflowError):
                slide = None
            if not stop.is_set():
                try:
                    finished.emit(stop, slide)
                except RuntimeError:
                    pass  # A closed window no longer owns this request.

        try:
            threading.Thread(target=decode, daemon=True).start()
        except RuntimeError:
            self._deliver(stop, None)

    def _deliver(self, task, slide):
        if self.task is task:
            self.task = None
            self.ready.emit(slide)


class Appearance(QObject):
    def __init__(self, w):
        super().__init__(w)
        self.host, self.home = w, w.study_home
        self.banners = tuple(b for b in w.findChildren(Landscape) if b.wide)
        self.dialog = self.slide = None
        self.failed = False
        self.settings = files.load(self.home)
        self.loader = SlideLoader(self)
        self.loader.ready.connect(self._restore)
        if self.settings.folder:
            w.appearance_btn.setEnabled(False)
            self.loader.request(self.settings)

    def _current(self):
        return not self.host.retired and self.home == self.host.study_home

    def _restore(self, slide):
        if not self._current():
            return
        self.host.appearance_btn.setEnabled(True)
        if slide is not None and not files.valid(slide):
            slide = None
        self.failed = slide is None
        self._render(slide)

    def _render(self, slide):
        self.slide = slide
        for banner in self.banners:
            banner.set_background(slide.image if slide else None)

    def apply(self, slide):
        if (not self._current() or self.host.account_page.frozen or self.host.archiving
                or self.loader.busy or slide is not None and not files.valid(slide)):
            return False
        settings = slide.settings if slide else files.Settings()
        try:
            files.save(self.home, settings)
        except (OSError, ValueError):
            return False
        self.settings, self.failed = settings, False
        self._render(slide)
        return True

    def open(self):
        if (not self._current() or self.host.account_page.frozen or self.host.archiving
                or self.loader.busy or self.dialog is not None):
            return
        from appearance_ui import AppearanceDialog
        if self.slide is not None and not files.valid(self.slide):
            self.failed = True
            self._render(None)
        self.dialog = dialog = AppearanceDialog(self.host, self)

        def finished():
            self.dialog = None
            dialog.deleteLater()

        dialog.finished.connect(finished)
        dialog.open()

    def shutdown(self):
        self.loader.cancel()
        if self.dialog is not None:
            self.dialog.reject()
