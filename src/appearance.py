"""Window-owned banner preferences. Only worker threads decode personal images."""
from dataclasses import replace
import threading

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QApplication

import appearance450 as files
from reading453 import ReadingStyle
from themes454 import effective, preset
from colors455 import WindowColors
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

    def request(self, settings, *, advance=False):
        self.cancel()
        self.task = stop = threading.Event()
        finished = self.finished

        def decode():
            try:
                decode_file = files.next_slide if advance else files.load_slide
                slide = decode_file(settings, cancel=stop)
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
    changed = Signal(str)

    def __init__(self, w):
        super().__init__(w)
        self.host, self.home = w, w.study_home
        self.banners = tuple(b for b in w.findChildren(Landscape) if b.wide)
        self.dialog = self.slide = None
        self.failed = False
        self.settings = files.load(self.home)
        self.reading = ReadingStyle(w)
        self._layout = None
        self.closed = False
        self.colors = WindowColors(w)
        self._apply_layout()
        QApplication.styleHints().colorSchemeChanged.connect(self._system_changed)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self.advance)
        self.remaining = None
        self.loader = SlideLoader(self)
        self.loader.ready.connect(self._restore)
        if self.settings.folder:
            w.appearance_btn.setEnabled(False)
            self.loader.request(self.settings, advance=self.settings.startup)
        else:
            self._render(None)

    def _apply_layout(self):
        settings = self.settings
        key = settings.font, settings.size, settings.compact, settings.simple
        if key != self._layout:
            self.reading.apply(settings)
            self.host.set_density(settings.compact)
            self.host.simplify_controls(settings.simple)
            self._layout = key
        self._color(effective(settings.theme))

    def _color(self, mode):
        if self.colors.mode != mode:
            self.colors.apply(mode)
            self.changed.emit(mode)

    def _system_changed(self, scheme):
        if not self._current():
            return
        if self.settings.theme == 'system':
            self._color(effective('system', scheme))

    def set_theme(self, key):
        """Save only the color mode, even while a different background is loading in the editor."""
        if (not self._current() or self.host.account_page.frozen or self.host.archiving
                or self.loader.busy):
            return False
        try:
            settings = preset(self.settings, key)
            if settings == self.settings:
                return True
            files.save(self.home, settings)
        except (OSError, ValueError):
            return False
        self.settings = settings
        if self.slide is not None:
            self.slide = replace(self.slide, settings=settings)
        self._color(effective(key))
        return True

    def _current(self):
        return not self.closed and not self.host.retired and self.home == self.host.study_home

    def _schedule(self):
        self.timer.stop()
        if (self._current() and self.settings.minutes and self.slide is not None
                and not self.loader.busy and self.dialog is None):
            self.timer.start(self.remaining if self.remaining is not None else self.settings.minutes * 60000)
        self.remaining = None

    def advance(self):
        if (not self._current() or not self.settings.minutes or self.dialog is not None
                or self.loader.busy or self.slide is None):
            return
        self.timer.stop()
        if self.host.archiving or self.host.account_page.frozen:
            self._schedule()
            return
        self.loader.request(self.settings, advance=True)

    def _restore(self, slide):
        if not self._current():
            return
        self.host.appearance_btn.setEnabled(True)
        if slide is not None and not files.valid(slide):
            slide = None
        if slide is not None and slide.settings.name != self.settings.name:
            if self.apply(slide):
                return
            if self.slide is None:
                # On startup there is no previous frame in memory. Read the
                # saved name once, without asking for another rotation.
                self.host.appearance_btn.setEnabled(False)
                self.loader.request(self.settings)
                return
            # Keep the last committed choice if a timed change could not be saved.
            if files.valid(self.slide):
                self._schedule()
                return
            slide = None
        self.failed = slide is None
        self._render(slide)
        self._schedule()

    def _render(self, slide):
        self.slide = slide
        for banner in self.banners:
            banner.set_background(slide.image if slide else None, self.settings)

    def apply(self, slide, settings=None):
        if (not self._current() or self.host.account_page.frozen or self.host.archiving
                or self.loader.busy or slide is not None and not files.valid(slide)):
            return False
        if settings is None:
            settings = slide.settings if slide else files.Settings()
        if (slide and slide.settings != settings) or (slide is None and settings.folder):
            return False
        try:
            files.save(self.home, settings)
        except (OSError, ValueError):
            return False
        self.settings, self.failed = settings, False
        self._apply_layout()
        self._render(slide)
        self.remaining = None
        self._schedule()
        return True

    def open(self):
        if (not self._current() or self.host.account_page.frozen or self.host.archiving
                or self.dialog is not None or not self.host.appearance_btn.isEnabled()):
            return
        from appearance_ui import AppearancePage
        # A settings preview owns its own draft. Pause the countdown during edits.
        if self.timer.isActive():
            self.remaining = max(1, self.timer.remainingTime())
        self.timer.stop()
        self.loader.cancel()
        if self.slide is not None and not files.valid(self.slide):
            self.failed = True
            self._render(None)
        self.dialog = dialog = AppearancePage(self.host, self)

        def finished():
            self.dialog = None
            self.host.account_page.leave_appearance(dialog)
            dialog.deleteLater()
            self._schedule()

        dialog.finished.connect(finished)
        self.host.account_page.show_appearance(dialog)

    def shutdown(self):
        if self.closed:
            return
        self.closed = True
        QApplication.styleHints().colorSchemeChanged.disconnect(self._system_changed)
        self.colors.shutdown()
        self.timer.stop()
        self.loader.cancel()
        if self.dialog is not None:
            self.dialog.reject()
