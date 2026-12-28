"""Session-only playlist of original bookmarks. No writes and no Qt in the decoder."""
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
import io
import math
import os
from pathlib import Path
import random
import sqlite3
import stat
import struct
import time
import wave

import review354
import sentences


_FIELDS = 'id,lesson,a,b,line,word,base,source,length(sound)'
_SECONDS = 300
_BYTES = 64 * 1024 * 1024
LIMIT_MESSAGE = '单条最多播放 5 分钟、64 MiB。较长片段请在「收藏与复习」点「回看原片」。'
CHANGED_MESSAGE = '收藏或学习库已变化，请重新加入列表。'
_UNAVAILABLE = '原片与收藏存档均不可用，可跳过这一条。'
_FORMATS = 'mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi,mp3,aac,flac,ogg'
_EXTENSIONS = {'.wav', '.mp4', '.m4a', '.mov', '.mkv', '.webm', '.avi', '.mp3', '.aac', '.flac', '.ogg'}


@dataclass(frozen=True)
class Track:
    id: int
    lesson: str
    program: str
    title: str
    start: float
    end: float
    text: str
    word: str
    _owner: tuple = field(default=(), repr=False)
    _row: tuple = field(default=(), repr=False)


def _owner(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError(CHANGED_MESSAGE)
    return path, info.st_dev, info.st_ino


@contextmanager
def _db(path):
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True, timeout=.2)) as db:
        db.execute('PRAGMA trusted_schema=OFF')
        yield db


def items(w) -> tuple[Track, ...]:
    """Index metadata only. Audio is fetched on demand for the selected card."""
    path = w.db_path
    if getattr(w, 'retired', False) or not path.is_file():
        return ()
    owner = _owner(path)
    programs = {}
    for group in getattr(getattr(w, 'shelf', None), 'entries', ()):
        for entry in group.get('variants') or [group]:
            programs[entry['folder'].name] = group['folder'].name, group.get('title')
    result = []
    with _db(path) as db:
        for row in db.execute(f'SELECT {_FIELDS} FROM cards ORDER BY id'):
            key, lesson, start, end, text, word, _, source, size = row
            if lesson == 'manual' and not size:
                continue
            if not (isinstance(start, (float, int)) and isinstance(end, (float, int))
                    and 0 <= start < end < 1e9):
                start = end = 0
            lesson = lesson if isinstance(lesson, str) else ''
            program, title = programs.get(lesson, (lesson or 'unknown', ''))
            if not isinstance(title, str) or not title.strip():
                title = Path(source).stem if isinstance(source, str) and Path(source).is_absolute() else ''
            text = text if isinstance(text, str) else ''
            word = word if isinstance(word, str) else ''
            result.append(Track(key, lesson, program, title or '音频课程', start, end, text, word, owner, row))
    return tuple(result)


def order(tracks, *, randomize=False, current=None) -> tuple[Track, ...]:
    """Shuffle once per cycle, retaining a stable previous/next order."""
    seen, result = set(), []
    for track in tracks:
        if track.id not in seen:
            result.append(track)
            seen.add(track.id)
    if randomize:
        random.shuffle(result)
        if current in seen:
            pos = next(i for i, t in enumerate(result) if t.id == current)
            result[pos], result[0] = result[0], result[pos]
    return tuple(result)


def _file(source):
    if not isinstance(source, str) or source.startswith(('\\', '//')):
        raise ValueError(_UNAVAILABLE)
    path = Path(source)
    if (not path.is_absolute() or path.suffix.lower() not in _EXTENSIONS or '..' in path.parts
            or ':' in source[len(path.drive):]):
        raise ValueError(_UNAVAILABLE)
    if os.name == 'nt':
        from ctypes import windll
        if windll.kernel32.GetDriveTypeW(path.anchor) not in (2, 3, 5, 6):
            raise ValueError(_UNAVAILABLE)
    for part in (*reversed(path.parents), path):
        info = part.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError(_UNAVAILABLE)
    if not stat.S_ISREG(info.st_mode):
        raise ValueError(_UNAVAILABLE)
    return path


def _no_external_io(*_):
    raise ValueError(_UNAVAILABLE)


def _decode(path, start, end):
    import av

    # Pass an already-open file. Block nested opens and playlist demuxers even for
    # mislabelled local files. Only decode the first audio stream, as at import.
    options = {'format_whitelist': _FORMATS, 'protocol_whitelist': '', 'max_streams': '64'}
    deadline = time.monotonic() + 5
    with path.open('rb') as src, av.open(src, container_options=options, io_open=_no_external_io,
                                        timeout=2) as media:
        if not media.streams.audio:
            raise ValueError(_UNAVAILABLE)
        stream = media.streams.audio[0]
        rate = stream.codec_context.sample_rate
        if not rate or not 0 < rate <= 384000 or not stream.time_base:
            raise ValueError(_UNAVAILABLE)
        origin = round((stream.start_time or 0) * stream.time_base * rate)
        cursor = origin + math.ceil(start*rate)
        stop = origin + math.floor(end*rate)
        if stop <= cursor:
            raise ValueError(_UNAVAILABLE)
        if 44 + 2*(stop-cursor) > _BYTES:
            raise ValueError(LIMIT_MESSAGE)
        if start > 2:
            media.seek((stream.start_time or 0) + int((start-1)/stream.time_base), stream=stream)
        convert = av.AudioResampler(format='s16', layout='mono', rate=rate)
        data = io.BytesIO()
        previous = None
        with wave.open(data, 'wb') as out:
            out.setparams((1, 2, rate, 0, 'NONE', ''))
            for frame in media.decode(stream):
                if frame.is_corrupt or frame.sample_rate != rate or time.monotonic() > deadline:
                    raise ValueError(_UNAVAILABLE)
                for pcm in convert.resample(frame):
                    if pcm.pts is None or not pcm.time_base:
                        raise ValueError(_UNAVAILABLE)
                    pos = round(pcm.pts * pcm.time_base * rate)
                    # Coarse timestamp units (e.g. 1 ms) round successive sample positions.
                    if previous is not None and abs(pos-previous) <= math.ceil(stream.time_base*rate):
                        pos = previous
                    previous = pos + pcm.samples
                    if pos > cursor:
                        raise ValueError(_UNAVAILABLE)
                    if previous > cursor:
                        last = min(stop, previous)
                        out.writeframesraw(memoryview(pcm.planes[0])[2*(cursor-pos):2*(last-pos)])
                        cursor = last
                    if cursor == stop:
                        break
                if cursor == stop:
                    break
        if cursor != stop:
            raise ValueError(_UNAVAILABLE)
        return data.getvalue()


def _original(source, start, end):
    path = _file(source)
    if path.suffix.lower() == '.wav':
        with wave.open(str(path), 'rb') as src:
            rate = src.getframerate()
            size = math.ceil((end-start)*rate) * src.getsampwidth() * src.getnchannels()
            if size + 44 > _BYTES:
                raise ValueError(LIMIT_MESSAGE)
            if not 0 < rate <= 384000 or math.floor(end*rate) > src.getnframes():
                raise ValueError(_UNAVAILABLE)
        return sentences.clip(path, start, end, padding=False)
    try:
        import av
    except ImportError:
        raise ValueError(_UNAVAILABLE) from None
    try:
        return _decode(path, start, end)
    except av.FFmpegError:
        raise ValueError(_UNAVAILABLE) from None


def _card(path, track, archive=False):
    if track._owner != _owner(path):
        raise ValueError(CHANGED_MESSAGE)
    with _db(path) as db:
        columns = _FIELDS + (f",CASE WHEN typeof(sound)='blob' AND length(sound)<={_BYTES} THEN sound END"
                             if archive else '')
        row = db.execute(f'SELECT {columns} FROM cards WHERE id=?', (track.id,)).fetchone()
        if not row or (row[:-1] if archive else row) != track._row:
            raise ValueError(CHANGED_MESSAGE)
        return row


def audio(db_path: Path, track: Track) -> tuple[bytes, str]:
    """Workers open their own read-only connections and never hold one while decoding."""
    try:
        _, _, start, end, _, _, _, source, size = _card(db_path, track)
        limited = False
        if source and track.end > track.start:
            if end-start > _SECONDS:
                raise ValueError(LIMIT_MESSAGE)
            try:
                data = _original(source, start, end)
            except (OSError, TypeError, ValueError, EOFError, OverflowError, RuntimeError, struct.error, wave.Error) as exc:
                limited = str(exc) == LIMIT_MESSAGE
            else:
                _card(db_path, track)
                return data, '原片'
        if size and size > _BYTES:
            raise ValueError(LIMIT_MESSAGE)
        if size:
            # Historical bookmarks have several different amounts of context padding.
            blob = _card(db_path, track, archive=True)[-1]
            if review354.has_audio({'sound': blob}):
                with wave.open(io.BytesIO(blob), 'rb') as clip:
                    if clip.getnframes() > (_SECONDS+1)*clip.getframerate():
                        raise ValueError(LIMIT_MESSAGE)
                return blob, '收藏存档'
        raise ValueError(LIMIT_MESSAGE if limited else _UNAVAILABLE)
    except (OSError, sqlite3.Error):
        raise ValueError(CHANGED_MESSAGE) from None
