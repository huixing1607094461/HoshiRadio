"""Restartable local work, kept separate from completed courses and exports."""
import hashlib
import json
from pathlib import Path
import threading
import time

from courses import read, write, valid_lines


class Control(threading.Event):
    """The UI can always test cancellation. Only workers wait on the pause gate."""
    def __init__(self):
        super().__init__()
        self.paused = threading.Event()

    def gate(self):
        while self.paused.is_set() and not self.wait(.1):
            pass


def stamp(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False).encode()).hexdigest()


def restore(path, identity):
    try:
        data = read(path, {})
        if data.get('key') == identity:
            return data
    except (OSError, ValueError):
        pass
    return {}


class Transcript:
    def __init__(self, wav, emit, live, restart=False):
        self.wav = wav
        self.path = wav.with_name('asr353.json')
        self.key = stamp([wav.stat().st_size, wav.stat().st_mtime_ns, 'turbo10'])
        data = {} if restart else restore(self.path, self.key)
        rows = data.get('rows', [])
        self.frame = data.get('frame', 0)
        if not isinstance(rows, list) or (rows and not valid_lines(rows)) or type(self.frame) != int:
            rows, self.frame = [], 0
        self.rows = rows
        self.live = live
        self.emit = emit
        self.published = 0
        self.saved = 0

    def checkpoint(self, frame, duration, flush=False):
        now = time.monotonic()
        if not flush and now-self.saved < 1.5 and len(self.rows)-self.published < 8:
            return
        self.frame = frame
        write(self.path, dict(key=self.key, frame=frame, rows=self.rows))
        self.saved = now
        self.emit('analysis_progress', ('日语识别', frame, duration, len(self.rows)))
        if self.live and self.published < len(self.rows):
            self.emit('transcript', (self.wav, self.rows[self.published:]))
        self.published = len(self.rows)


def recognize_zh(source, wav, lines, stop, emit, top, precise, restart=False, live=True):
    from recording import check
    from study import Reader, subtitles
    path = wav.with_name('ocr353.json')
    file = Path(source)
    identity = stamp([str(file.resolve()), file.stat().st_mtime_ns, file.stat().st_size, lines, top, precise])
    data = {} if restart else restore(path, identity)
    result = data.get('hints', [])
    if not isinstance(result, list) or len(result)>len(lines) or not all(isinstance(x,str) for x in result):
        result = []
    if result and live:
        emit('translations', (0, result[:]))
    emit('analysis_progress', ('中文字幕', len(result), len(lines), len(lines)))
    check(stop)
    reader = Reader() if len(result)<len(lines) else None
    while len(result)<len(lines):
        check(stop)
        start = len(result)
        batch = lines[start:start+10]
        hints = subtitles(source, batch, stop, emit, top, precise, reader=reader)
        result.extend(hints)
        write(path, dict(key=identity, hints=result))
        emit('analysis_progress', ('中文字幕', len(result), len(lines), len(lines)))
        if live:
            emit('translations', (start, hints))
    return result


def speed_text(rate, remaining):
    if rate<=0:
        return ''
    text = f'{rate/1e6:.2f} MB/s' if rate>=1e6 else f'{rate/1000:.0f} KB/s'
    if remaining>0:
        seconds = max(1, round(remaining/rate))
        text += f'  ·  约剩 {seconds//60} 分 {seconds%60:02d} 秒' if seconds>=60 else f'  ·  约剩 {seconds} 秒'
    return text
