"""Explicit listening self-assessments, separate from card scheduling and study time."""
from collections import Counter, defaultdict
from contextlib import closing, contextmanager
from dataclasses import dataclass, field, replace
from hashlib import sha256
import json
import re
import sqlite3
import stat
import struct
import time
import wave

import courses
import sentences
import today


LABELS = ('没听懂', '听懂一点', '大致听懂', '完全听懂')
_LESSON = re.compile('[a-f0-9]{20}')
_TOKEN = re.compile('[a-f0-9]{64}')
_INVALID = '听懂自评记录无效'
_CHANGED = '节目或台词已变化，请重新打开听懂自评。'
_NO_AUDIO = '本句音频不可用，仍可查看历史。'


@dataclass(frozen=True)
class Item:
    lesson: str
    token: str
    title: str
    index: int
    start: float
    end: float
    text: str
    grade: int | None
    hard: bool
    _source: tuple = field(repr=False)
    _sound: tuple | None = field(repr=False)


def _check(ok):
    if not ok:
        raise ValueError(_INVALID)


def _exists(db):
    row = db.execute("SELECT type FROM sqlite_master WHERE name='listening423' COLLATE NOCASE").fetchone()
    if row is None:
        return False
    _check(row[0] == 'table')
    columns = [(r[1], r[2], r[3], r[5]) for r in db.execute('PRAGMA table_xinfo(listening423)')]
    _check(columns == [('id', 'INTEGER', 0, 1), ('lesson', 'TEXT', 1, 0), ('token', 'TEXT', 1, 0),
                       ('at', 'INTEGER', 1, 0), ('grade', 'INTEGER', 1, 0)])
    return True


def _check_entry(lesson, token, at, grade):
    _check(isinstance(lesson, str) and _LESSON.fullmatch(lesson))
    _check(isinstance(token, str) and _TOKEN.fullmatch(token))
    _check(type(at) is int and 0 <= at <= 253402300799)
    _check(type(grade) is int and grade in range(len(LABELS)))


def validate(db):
    """An older activity database need not contain this optional table."""
    try:
        if _exists(db):
            for rowid, key, *entry in db.execute('SELECT rowid,id,lesson,token,at,grade FROM listening423'):
                _check(type(key) is int and rowid == key > 0)
                _check_entry(*entry)
    except sqlite3.Error:
        raise ValueError(_INVALID) from None


def _stamp(path, *, directory=False):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError(_CHANGED)
    if directory and stat.S_ISDIR(info.st_mode):
        return info.st_dev, info.st_ino
    if not directory and stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
        return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns
    raise ValueError(_CHANGED)


@contextmanager
def _read(path):
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=.2)) as db:
        db.execute('PRAGMA trusted_schema=OFF')
        yield db


def _latest(w, lesson):
    grades = defaultdict(dict)
    path = w.study_home / today.FILE
    if _stamp(path):
        with _read(path) as db:
            if _exists(db):
                query = 'SELECT lesson,token,at,grade FROM listening423'
                if lesson:
                    query += ' WHERE lesson=?'
                query += ' ORDER BY lesson,token,at DESC,id DESC'
                for key, token, at, grade in db.execute(query, (lesson,) if lesson else ()):
                    _check_entry(key, token, at, grade)
                    grades[key].setdefault(token, grade)
    return grades


def _manual(w, lesson):
    marks = defaultdict(list)
    path = w.study_home / '收藏.sqlite3'
    if _stamp(path):
        with _read(path) as db:
            if sentences.exists(db):
                query = """SELECT lesson,anchor,a,line FROM ranges361 JOIN cards ON card=id
                           WHERE hard=1 AND word=''"""
                if lesson:
                    query += ' AND lesson=?'
                for key, anchor, start, text in db.execute(query, (lesson,) if lesson else ()):
                    if isinstance(key, str) and _LESSON.fullmatch(key):
                        marks[key].append((anchor, start, text))
    return marks


def _token(key, text):
    return sha256(json.dumps([key, text], ensure_ascii=False).encode()).hexdigest()


def _source(w, lesson):
    if getattr(w, 'retired', False) or not isinstance(lesson, str) or not _LESSON.fullmatch(lesson):
        raise ValueError(_CHANGED)
    root = w.study_home / 'lessons'
    folder = root / lesson
    if not _stamp(root, directory=True) or not (identity := _stamp(folder, directory=True)):
        raise ValueError(_CHANGED)
    files = ('turbo10.json', 'timeline351.json', 'edits.json', 'offset32.txt')
    return folder, (identity, *(_stamp(folder / name) for name in files))


def _load(w, lesson, marks, grades):
    folder, source = _source(w, lesson)
    sound = _stamp(folder / 'audio.wav')
    _stamp(folder / 'course35.json')
    title = courses.read(folder / 'course35.json', {}).get('title')
    lines = courses.read(folder / 'turbo10.json', [])
    if not courses.valid_lines(lines):
        raise ValueError(_CHANGED)
    rows = courses.track(folder, lines, None)
    edits = courses.read(folder / 'edits.json', {})
    # The library may have taken the first transcription as its default title.
    first = (lines[0][2], rows[0][2], edits.get(rows[0][5]))
    if (not isinstance(title, str) or not title.strip()
            or any(title.strip() == s[:35].strip() for s in first if isinstance(s, str))):
        title = '未命名节目'
    shift = float((folder / 'offset32.txt').read_text('ascii')) if source[-1] else 0
    if not -60 <= shift <= 60:
        raise ValueError(_CHANGED)

    counts = Counter(row[5] for row in rows)
    locations, texts, legacy = {}, {}, defaultdict(list)
    result = []
    for i, (a, b, raw, _, _, key) in enumerate(rows):
        text = edits.get(key, raw)
        if (counts[key] != 1 or not isinstance(text, str) or not text.strip()
                or not 0 <= a < b < 1e9):
            continue
        start, end = max(0, a+shift), max(0, b+shift)
        locations[key], texts[i] = i, text
        legacy[round(start, 3), text].append(i)
        token = _token(key, text)
        identity = (source, token, i, start, end, text)
        result.append(Item(lesson, token, title, i, start, end, text, grades.get(token), False, identity, sound))

    hard = set()
    for anchor, start, text in marks:
        if anchor:
            try:
                hard.update(sentences.locate(anchor, locations, texts))
            except (TypeError, ValueError, RecursionError):
                continue
        elif isinstance(start, (int, float)) and isinstance(text, str):
            found = legacy.get((round(start, 3), text), ())
            if len(found) == 1:
                hard.add(found[0])
    return [replace(item, hard=True) if item.index in hard else item for item in result]


def items(w, retry=False) -> tuple[Item, ...]:
    lesson = None
    if not retry:
        if not w.lesson_dir or w.lesson_dir.parent != w.study_home / 'lessons':
            return ()
        lesson = w.lesson_dir.name
    grades, marks = _latest(w, lesson), _manual(w, lesson)
    if not retry:
        return tuple(_load(w, lesson, marks[lesson], grades[lesson]))
    targets = set(marks) | {key for key, values in grades.items() if any(g < 2 for g in values.values())}
    result = []
    for key in sorted(targets):
        try:
            rows = _load(w, key, marks[key], grades[key])
        except (OSError, ValueError):
            continue  # A removed or damaged course must not hide other reviewable sentences.
        result.extend(item for item in rows if item.hard or item.grade in (0, 1))
    return tuple(result)


def valid(w, item) -> bool:
    try:
        folder, source = _source(w, item.lesson)
        if (source, item.token, item.index, item.start, item.end, item.text) != item._source:
            return False
        if folder == getattr(w, 'lesson_dir', None) and hasattr(w, 'cues'):
            i = item.index
            a, b = w.cues[i][:2]
            shift = w.offset.value()
            return (item.text == w.rows[i][1] and item.token == _token(w.key_at(i), item.text)
                    and item.start == max(0, a+shift) and item.end == max(0, b+shift))
        return True
    except (IndexError, KeyError, OSError, ValueError):
        return False


def history(w, item):
    if not valid(w, item):
        raise ValueError(_CHANGED)
    path = w.study_home / today.FILE
    if _stamp(path):
        with _read(path) as db:
            if _exists(db):
                rows = db.execute("""SELECT at,grade FROM listening423 WHERE lesson=? AND token=?
                                     ORDER BY at DESC,id DESC""", (item.lesson, item.token)).fetchall()
                for at, grade in rows:
                    _check_entry(item.lesson, item.token, at, grade)
                return tuple(rows)
    return ()


def audio(w, item) -> bytes:
    if not valid(w, item):
        raise ValueError(_CHANGED)
    path = w.study_home / 'lessons' / item.lesson / 'audio.wav'
    if (not item._sound or _stamp(path) != item._sound
            or path.parent == getattr(w, 'lesson_dir', None) and getattr(w, 'wav', path) != path):
        raise ValueError(_NO_AUDIO)
    try:
        data = sentences.clip(path, item.start, item.end, padding=False)
    except (ValueError, OverflowError, EOFError, RuntimeError, struct.error, wave.Error):
        raise ValueError(_NO_AUDIO) from None
    if _stamp(path) != item._sound:
        raise ValueError(_NO_AUDIO)
    return data


def rate(w, item, grade) -> Item:
    now = int(time.time())
    _check_entry(item.lesson, item.token, now, grade)
    audio(w, item)
    path = w.study_home / today.FILE
    _stamp(path)
    with closing(sqlite3.connect(path, timeout=.2)) as db, db:
        db.execute('PRAGMA trusted_schema=OFF')
        db.execute('BEGIN IMMEDIATE')
        if not valid(w, item):
            raise ValueError(_CHANGED)
        today.ensure_schema(db)
        if not _exists(db):
            db.execute("""CREATE TABLE listening423(id INTEGER PRIMARY KEY, lesson TEXT NOT NULL,
                          token TEXT NOT NULL, at INTEGER NOT NULL, grade INTEGER NOT NULL CHECK(grade BETWEEN 0 AND 3))""")
            db.execute('CREATE INDEX history423 ON listening423(lesson,token,at DESC,id DESC)')
        saved = db.execute('INSERT INTO listening423(lesson,token,at,grade) VALUES(?,?,?,?)',
                           (item.lesson, item.token, now, grade))
        _check(saved.rowcount == 1)
    return replace(item, grade=grade)
