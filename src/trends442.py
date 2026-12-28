"""Read-only review and listening trends for an inclusive range of local dates."""
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
import sqlite3
from time import mktime
from types import SimpleNamespace
from typing import NamedTuple

import difficult415
from knowledge430 import owner
import listening423 as listening
import review354
import sentences
import today


class Counts(NamedTuple):
    low_words: int
    low_sentences: int
    understood: int
    rated: int

    @property
    def rate(self):
        return self.understood / self.rated if self.rated else None


@dataclass(frozen=True)
class Target:
    card: int
    lesson: str
    text: str
    word: str = ''
    base: str = ''
    manual: bool = False
    low: bool = False
    difficult: bool = False
    grade: int | None = None
    item: listening.Item | None = None
    at: float = 0
    _owner: tuple = field(default=(), repr=False)
    _row: tuple = field(default=(), repr=False)


class Report(NamedTuple):
    days: dict[date, Counts]
    total: Counts
    words: tuple[Target, ...]
    sentences: tuple[Target, ...]


@dataclass
class _Day:
    words: set = field(default_factory=set)
    sentences: set = field(default_factory=set)
    ratings: dict = field(default_factory=dict)

    def counts(self):
        return Counts(len(self.words), len(self.sentences),
                      sum(g >= 2 for g in self.ratings.values()), len(self.ratings))


def _query(db):
    fields = 'SELECT id,lesson,a,b,line,word,base,pos,'
    if sentences.exists(db):
        return fields + ("coalesce(anchor,'') AS anchor,coalesce(hard,0) AS hard "
                         "FROM cards LEFT JOIN ranges361 ON card=id")
    return fields + "'' AS anchor,0 AS hard FROM cards"


def valid_card(path, target):
    """Never follow just a row number after the library or the card has changed."""
    if not isinstance(target, Target) or not target.card:
        return False
    try:
        path = Path(path).absolute()
        if owner(path) != target._owner:
            return False
        with today._read(path) as db:
            if db is None:
                return False
            row = db.execute(_query(db) + ' WHERE id=?', (target.card,)).fetchone()
            return row == target._row and owner(path) == target._owner
    except (OSError, ValueError, TypeError, OverflowError, sqlite3.Error):
        return False


def _cards(path, begin, stop, cancel):
    with today._read(path) as db:
        if db is None:
            return (), {}, {}, {}
        identity = owner(path)
        if cancel:
            db.set_progress_handler(cancel.is_set, 10000)
        db.row_factory = sqlite3.Row
        rows = {row['id']: row for row in db.execute(_query(db))}
        lows = defaultdict(dict)
        if review354.log_exists(db):
            for card, at, seq in db.execute("""
                    SELECT card,at,rowid FROM reviews354
                    WHERE card IS NOT NULL AND grade IN (0,1) AND typeof(grade)='integer'
                      AND typeof(at) IN ('integer','real') AND at>=? AND at<?
                    ORDER BY at,rowid""", (begin, stop)):
                if card in rows:
                    lows[card][date.fromtimestamp(at)] = (at, seq)
        difficult = difficult415.select(db, rows.values(), before=stop) if lows else {}
        if owner(path) != identity:
            raise ValueError('学习库已变化，请刷新。')
        return identity, rows, lows, difficult


def _ratings(path, begin, stop, daily, total, cancel):
    """Keep the selected period's last rating separate from the current replay state."""
    current, selected = defaultdict(dict), defaultdict(dict)
    with today._read(path) as db:
        if db is None:
            return current, selected
        if db.execute('PRAGMA user_version').fetchone()[0] != 1:
            raise ValueError('学习统计版本不兼容')
        if cancel:
            db.set_progress_handler(cancel.is_set, 10000)
        if listening._exists(db):
            for lesson, token, at, grade in db.execute(
                    'SELECT lesson,token,at,grade FROM listening423 ORDER BY at,id'):
                listening._check_entry(lesson, token, at, grade)
                current[lesson][token] = grade
                if begin <= at < stop:
                    key = lesson, token
                    daily[date.fromtimestamp(at)].ratings[key] = grade
                    total.ratings[key] = grade
                    selected[lesson][token] = at, grade
    return current, selected


def _location(row, legacy):
    """A whole passage keeps its own identity. Never assign its grade to every line."""
    if row['anchor']:
        try:
            pairs = sentences.unpack(row['anchor'])
            if '\n'.join(text for _, text in pairs) == row['line']:
                if len(pairs) == 1:
                    return listening._token(*pairs[0])
                return tuple(map(tuple, pairs))
        except (TypeError, ValueError, RecursionError):
            pass
        return 'unlinked', row['id']
    a, b = row['a'], row['b']
    if isinstance(a, (float, int)) and isinstance(b, (float, int)):
        key = round(a, 3), round(b, 3), row['line']
        return legacy.get(key) or key
    return 'card', row['id']


def _targets(home, lesson, rows, identity, lows, current, selected, daily, total):
    marks = [(r['anchor'], r['a'], r['line']) for r in rows if r['hard']]
    try:
        items = listening._load(SimpleNamespace(study_home=home), lesson, marks, current)
    except (OSError, ValueError, TypeError, IndexError, KeyError, RecursionError):
        items = ()  # The saved card and the rating history survive a missing or changed lesson.
    by_token, legacy = {}, {}
    for item in items:
        by_token[item.token] = item
        key = round(item.start, 3), round(item.end, 3), item.text
        legacy[key] = item.token if key not in legacy else None

    groups = defaultdict(list)
    for row in rows:
        token = _location(row, legacy)
        groups[token].append(row)
        for day in lows.get(row['id'], ()):
            daily[day].sentences.add((lesson, token))
            total.sentences.add((lesson, token))
    for token, (_, grade) in selected.items():
        if grade < 2:
            groups.setdefault(token, [])

    def priority(row):
        last = max(lows.get(row['id'], {}).values(), default=(-1, 0))
        return last, row['hard'], row['id']

    for token, matches in groups.items():
        at, grade = selected.get(token, (0, None))
        manual = any(r['hard'] for r in matches)
        row = max(matches, key=priority, default=None)
        low = row is not None and row['id'] in lows
        if not manual and not low and grade not in (0, 1):
            continue
        item = by_token.get(token)
        text = row['line'] if row else item.text if item else ''
        if low:
            at = max(at, priority(row)[0][0])
        yield Target(row['id'] if row else 0, lesson, text, manual=manual, low=low, grade=grade,
                     item=item, at=at, _owner=identity, _row=tuple(row) if row else ())


def _boundary(day):
    # On Windows datetime.timestamp() can fail even the day after the Unix epoch.
    if day <= date.fromtimestamp(0):
        return 0
    try:
        return mktime(day.timetuple())
    except OverflowError:
        return float('inf')  # Beyond the platform's last representable date.


def summary(home, end, *, start=None, db_path=None, cancel=None):
    """Return seven days by default. A cancelled worker never publishes a partial report."""
    if type(end) is not date or start is not None and (type(start) is not date or start > end):
        raise ValueError('统计日期范围无效')
    start = start or date.fromordinal(max(1, end.toordinal()-6))
    home = Path(home).absolute()
    path = home/'收藏.sqlite3' if db_path is None else Path(db_path).absolute()
    if path.parent != home:
        raise ValueError('收藏与学习统计不在同一学习库')
    if cancel and cancel.is_set():
        return None
    begin = _boundary(start)
    stop = _boundary(end + timedelta(days=1)) if end < date.max else float('inf')
    daily, total = defaultdict(_Day), _Day()
    try:
        identity, rows, lows, difficult = _cards(path, begin, stop, cancel)
        current, selected = _ratings(home/today.FILE, begin, stop, daily, total, cancel)
    except sqlite3.OperationalError:
        if cancel and cancel.is_set():
            return None
        raise

    words, grouped = {}, defaultdict(list)
    needed = {k for k, values in selected.items() if any(g < 2 for _, g in values.values())}
    for card, row in rows.items():
        if cancel and cancel.is_set():
            return None
        lesson = row['lesson'] or ''
        if not row['word']:
            grouped[lesson].append(row)
            if card in lows or row['hard']:
                needed.add(lesson)
        elif card in lows and (key := difficult415.key(row)):
            for day in lows[card]:
                daily[day].words.add(key)
            total.words.add(key)
            last = max(lows[card].values())
            if key not in words or last > words[key][0]:
                words[key] = last, Target(card, lesson, row['line'] or '', row['word'], row['base'] or '',
                                          low=True, difficult=key in difficult, at=last[0],
                                          _owner=identity, _row=tuple(row))
    targets = []
    for lesson in sorted(needed):
        if cancel and cancel.is_set():
            return None
        targets.extend(_targets(home, lesson, grouped[lesson], identity, lows,
                                current[lesson], selected[lesson], daily, total))
    if cancel and cancel.is_set():
        return None
    days = {d: daily[d].counts() for d in map(date.fromordinal, range(start.toordinal(), end.toordinal()+1))}
    ordered = tuple(target for _, target in sorted(words.values(), reverse=True))
    targets.sort(key=lambda target: target.at, reverse=True)
    return Report(days, total.counts(), ordered, tuple(targets))
