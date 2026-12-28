"""Sentence dictation bound to a single course, with a private in-memory replay."""
from pathlib import Path
from stat import S_ISREG
import struct
import wave

from PySide6.QtCore import QBuffer, QIODevice, QObject, QUrl, Signal
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer

from sentences import clip


_CHANGED = '节目、台词或音源已变化，请重新打开听写。'
_UNAVAILABLE = '本句音频不可用，请检查本地音频和字幕偏移。仍可查看参考稿。'


def _stamp(path):
    if path:
        try:
            info = Path(path).stat()
            if S_ISREG(info.st_mode):
                return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns
        except (OSError, ValueError):
            pass
    return None


class ClipPlayer(QObject):
    """A single in-memory clip, independent of the studio's position and loops."""
    error = Signal(str)

    def __init__(self, w, parent):
        super().__init__(parent)
        self.player = QMediaPlayer(self)
        self.sound = QAudioOutput(self)
        self.sound.setVolume(w.audio.volume())
        self.sound.setMuted(w.audio.isMuted())
        self.player.setAudioOutput(self.sound)
        self.player.setPlaybackRate(w.player.playbackRate())
        self.buffer = QBuffer(self)
        self.player.errorOccurred.connect(self._failed)

    def play_bytes(self, data) -> str:
        self.stop()
        self.buffer.setData(data)
        if not self.buffer.open(QIODevice.ReadOnly):
            self.stop()
            return _UNAVAILABLE
        self.player.setSourceDevice(self.buffer, QUrl('listen.wav'))
        self.player.play()
        return ''

    def _failed(self, *_):
        if self.buffer.isOpen() and not self.player.source().isEmpty() and self.player.error() != QMediaPlayer.NoError:
            self.stop()
            self.error.emit(_UNAVAILABLE)

    def stop(self):
        self.player.stop()
        self.player.setSource(QUrl())
        self.buffer.close()
        self.buffer.setData(b'')


class Session(ClipPlayer):
    def __init__(self, w, parent):
        super().__init__(w, parent)
        self.w = w
        self.index = self._origin = w.lines.currentRow()
        self.count = len(w.cues)
        self._scope = self._identity()
        self._rows = tuple(self._row(i) for i in range(self.count))
        self._audio = _stamp(w.wav)

    def _identity(self):
        w = self.w
        return w.course, w.lesson_dir, w.wav, w.active, w.lines.currentRow(), w.offset.value(), len(w.cues)

    def _row(self, i):
        w = self.w
        if i not in w.cues or i >= len(w.rows) or i >= len(w.timeline):
            return None
        # Only the saved correction, never the text editor or the initial ASR output.
        text = w.rows[i][1]
        if isinstance(text, str) and text.strip():
            return w.key_at(i), text, tuple(w.cues[i][:2])
        return None

    def _matches(self, i):
        return 0 <= i < self.count and self._rows[i] is not None and self._rows[i] == self._row(i)

    def valid(self) -> bool:
        w = self.w
        if (w.retired or w.current_page() != 'studio' or w.processing or w.downloading or w.analyzing
                or self._scope != self._identity() or not self._matches(self._origin)
                or not self._matches(self.index)):
            return False
        # A missing WAV still leaves a usable reference. A replacement is a different source.
        current = _stamp(w.wav)
        return current is None or current == self._audio

    def answer(self) -> str:
        return self._rows[self.index][1] if self.valid() else ''

    def move(self, delta: int) -> bool:
        if type(delta) is not int or delta not in (-1, 1) or not self.valid() or not self._matches(self.index + delta):
            return False
        self.stop()
        self.index += delta
        return True

    def replay(self) -> str:
        self.stop()
        if not self.valid():
            return _CHANGED
        w = self.w
        if self._audio is None:
            return _UNAVAILABLE
        start, end = w.bounds(self.index)
        # A negative offset may place the whole cue before zero. Do not play the
        # 100 ms minimum that the studio reserves for its timeline controls.
        end = min(end, w.cues[self.index][1] + w.offset.value())
        try:
            data = clip(w.wav, start, end, padding=False)
        except (OSError, ValueError, OverflowError, EOFError, RuntimeError, struct.error, wave.Error):
            return _UNAVAILABLE
        if _stamp(w.wav) != self._audio:
            return _CHANGED
        return self.play_bytes(data)
