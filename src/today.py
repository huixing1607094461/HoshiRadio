"""Local activity ledger. No media paths, transcript text or remote requests."""
from collections import defaultdict
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from hashlib import sha256
from pathlib import Path
import sqlite3
import stat
import time
from typing import NamedTuple

import review354 as review
import rounds413
import sentences

FILE = 'today360.sqlite3'
DEFAULTS = (30, 10, 30, 20, 5)
IDLE = 300


def midnight(day):
    return datetime.combine(day, datetime.min.time()).timestamp()


def streak(day, active):
    """Count consecutive active dates ending on this date, including it."""
    count = 0
    while day in active:
        count += 1
        if day == date.min:
            break
        day -= timedelta(days=1)
    return count


class Totals(NamedTuple):
    seconds: float | None = None
    marks: int = 0
    reviewed: int = 0
    attempts: int = 0
    new: int = 0
    practiced: int = 0


class Report(NamedTuple):
    days: dict[date, Totals]
    total: Totals
    streak: int
    has_activity: bool
    has_reviews: bool


@dataclass
class _Counts:
    marks: set = field(default_factory=set)
    reviewed: set = field(default_factory=set)
    practiced: set = field(default_factory=set)
    attempts: int = 0
    new: int = 0

    def totals(self, seconds):
        return Totals(seconds, len(self.marks), len(self.reviewed), self.attempts,
                      self.new, len(self.practiced))

    def add(self, other):
        self.marks.update(other.marks)
        self.reviewed.update(other.reviewed)
        self.practiced.update(other.practiced)
        self.attempts += other.attempts
        self.new += other.new  # Each lemma has at most one first rating in its entire history.


@contextmanager
def _read(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        yield None
        return
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError('学习库文件无效')
    with closing(sqlite3.connect(path.absolute().as_uri()+'?mode=ro',uri=True,timeout=.2)) as db:
        db.execute('PRAGMA trusted_schema=OFF')
        db.execute('BEGIN')
        yield db


def ensure_schema(db):
    if db.execute('PRAGMA user_version').fetchone()[0] == 0:
        db.execute('CREATE TABLE periods(day TEXT,start REAL,end REAL,PRIMARY KEY(day,start))')
        db.execute('CREATE TABLE marks(day TEXT,key TEXT,PRIMARY KEY(day,key))')
        db.execute('CREATE TABLE goals(id INTEGER PRIMARY KEY,value INTEGER)')
        db.execute('PRAGMA user_version=1')
    elif db.execute('PRAGMA user_version').fetchone()[0] != 1:
        raise ValueError('学习统计版本不兼容')


def _goals(db):
    if db.execute('PRAGMA user_version').fetchone()[0] != 1:
        raise ValueError('学习统计版本不兼容')
    goals = list(DEFAULTS)
    for idx, value in db.execute('SELECT id,value FROM goals'):
        if type(idx)!=int or idx not in range(len(DEFAULTS)) or type(value)!=int or not 0<=value<=9999:
            raise ValueError('学习目标无效')
        goals[idx] = value
    return goals


def _durations(db, *, strict=False):
    """Saved day labels survive a time zone change. Count overlapping time only once."""
    seconds, last = {}, {}
    for day, start, end in db.execute('SELECT day,start,end FROM periods ORDER BY day,start'):
        day = date.fromisoformat(str(day))
        previous = last.get(day, 0)
        if (not all(type(x) in (int,float) for x in (start,end))
                or not 0 <= start < end <= min(start+90000,253402300799)
                or strict and start < previous):
            raise ValueError('学习时段无效')
        if end > previous:
            last[day] = end
            seconds[day] = seconds.get(day, 0.0) + (end - max(start, previous))
    return seconds


def validate_activity(db):
    from listening423 import validate as validate_listening
    validate_listening(db)
    _goals(db)
    _durations(db, strict=True)
    for day, key in db.execute('SELECT day,key FROM marks'):
        date.fromisoformat(str(day))
        if not isinstance(key,str) or len(key)!=64:
            raise ValueError('精听记录无效')


class Activity:
    def __init__(self, home, clock=time.time):
        self.path = home/FILE
        self.clock = clock
        self.last = clock()
        self.read_until = self.audio_until = 0
        self.playing = False
        self.pending = []
        self.marks = set()

    def tick(self, *, reading=False, playing=None, audio=None, leave=False):
        now = self.clock()
        end = now if self.playing else min(now, max(self.read_until,self.audio_until))
        # A suspended computer or a wall clock jump is not a listening session.
        if 0 <= now-self.last <= 30:
            if end > self.last:
                if self.pending and self.pending[-1][1] == self.last:
                    self.pending[-1][1] = end
                else:
                    self.pending.append([self.last,end])
        else:
            self.read_until = self.audio_until = 0
        self.last = now
        if reading:
            self.read_until = now+IDLE
        if playing is not None:
            self.playing = playing
        if audio is not None:
            self.audio_until = now+audio
        if leave:
            self.read_until = self.audio_until = 0
            self.playing = False

    def mark(self, folder, key):
        self.tick(reading=True)
        token = sha256((folder.name+'|'+key).encode()).hexdigest()
        self.marks.add((date.fromtimestamp(self.last).isoformat(),token))

    def flush(self, goals=None):
        self.tick()
        if not self.pending and not self.marks and goals is None:
            return
        with closing(sqlite3.connect(self.path,timeout=.2)) as db, db:
            db.execute('PRAGMA trusted_schema=OFF')
            db.execute('BEGIN IMMEDIATE')
            ensure_schema(db)
            for start,end in self.pending:
                while start < end:
                    day = date.fromtimestamp(start)
                    stop = min(end,midnight(day+timedelta(days=1)))
                    # Merge adjacent checkpoints and concurrent windows before counting.
                    args = (day.isoformat(),stop,start)
                    where = ' WHERE day=? AND start<=? AND end>=?'
                    low,high = db.execute('SELECT min(start),max(end) FROM periods'+where,args).fetchone()
                    db.execute('DELETE FROM periods'+where,args)
                    db.execute('INSERT INTO periods VALUES(?,?,?)',
                               (args[0], min(start,low) if low is not None else start, max(stop,high or stop)))
                    start = stop
            db.executemany('INSERT OR IGNORE INTO marks VALUES(?,?)',self.marks)
            if goals is not None:
                db.executemany('INSERT OR REPLACE INTO goals VALUES(?,?)',enumerate(goals))
        self.pending.clear()
        self.marks.clear()

    def summary(self, today):
        daily = defaultdict(_Counts)
        days, goals, _ = _activity(self.path, today, today, daily)
        return days, len(daily[today].marks), goals


def _activity(path, start, end, daily):
    with _read(path) as db:
        if db is None:
            return {}, list(DEFAULTS), False
        goals = _goals(db)
        days = _durations(db)
        for day, key in db.execute('SELECT day,key FROM marks WHERE day BETWEEN ? AND ?',
                                   (start.isoformat(), end.isoformat())):
            if not isinstance(key, str) or len(key) != 64:
                raise ValueError('精听记录无效')
            daily[date.fromisoformat(day)].marks.add(key)
        return days, goals, True


def cards(path, now):
    today = date.fromtimestamp(now)
    daily = defaultdict(_Counts)
    result, _ = _reviews(path, today, today, daily, now)
    counts = daily[today].totals(None)
    result.update(new=counts.new, reviewed=counts.reviewed, practiced=counts.practiced,
                  attempts=counts.attempts)
    return result


def _reviews(path, start, end, daily, now=None):
    result = dict(due=0, forgotten=set(), hard=set(), mastered=0, dates=set(), next_due=None)
    with _read(path) as db:
        if db is None:
            return result, False
        db.row_factory = sqlite3.Row
        rows = {r['id']:r for r in db.execute('SELECT id,word,base,pos,days,due FROM cards')}
        words = rounds413.word_keys(rows.values())
        if now is not None:
            result['due'] = sum(r['due']<=now for r in rows.values())
            result['next_due'] = min((r['due'] for r in rows.values() if r['due']>now),default=None)
            result['mastered'] = len({word for i,word in words.items() if rows[i]['days']>=8})
            result['hard'] = sentences.manual(db).intersection(rows)
        if not review.log_exists(db):
            return result, False
        first, latest = {}, {}
        for card,at,grade,previous in db.execute(
                'SELECT card,at,grade,previous FROM reviews354 ORDER BY at,rowid'):
            if (card is not None and type(card) is not int
                    or type(at) not in (int, float) or not 0 <= at <= 253402300799
                    or type(grade) is not int or grade not in range(4)
                    or type(previous) is not int or previous < 0):
                raise ValueError('复习记录无效')
            day = date.fromtimestamp(at)
            result['dates'].add(day)
            if start <= day <= end:
                daily[day].attempts += 1
                if card in rows:
                    daily[day].reviewed.add(card)
                    if not rows[card]['word'] and latest.get(card) in (0,1):
                        daily[day].practiced.add(card)
            latest[card] = grade
            # Store the local date so an actual epoch timestamp differs from the old-word sentinel.
            rounds413.note_first(first, words, card, day, previous)
        for day in first.values():
            if day and start <= day <= end:
                daily[day].new += 1
        if sentences.exists(db):
            for card, day in db.execute('SELECT card,day FROM drills361 WHERE day BETWEEN ? AND ?',
                                        (start.isoformat(), end.isoformat())):
                if card in rows:
                    daily[date.fromisoformat(day)].practiced.add(card)
        if now is not None:
            result['forgotten'] = {i for i in rows if latest.get(i)==0}
            result['hard'] |= {i for i,r in rows.items() if not r['word'] and latest.get(i) in (0,1)}
        return result, True


def summary_range(home, start, end, *, db_path=None):
    """Inclusive local dates. Missing duration stays unknown, even on a review day."""
    if type(start) is not date or type(end) is not date or start > end:
        raise ValueError('统计日期范围无效')
    home = Path(home).absolute()
    path = home/'收藏.sqlite3' if db_path is None else Path(db_path).absolute()
    if path.parent != home:
        raise ValueError('收藏与学习统计不在同一学习库')
    daily = defaultdict(_Counts)
    durations, _, has_activity = _activity(home/FILE, start, end, daily)
    info, has_reviews = _reviews(path, start, end, daily)
    days = {}
    total = _Counts()
    seconds = None
    empty = _Counts()
    for ordinal in range(start.toordinal(), end.toordinal()+1):
        day = date.fromordinal(ordinal)
        counts = daily.get(day, empty)
        days[day] = counts.totals(durations.get(day))
        if day in durations:
            seconds = (seconds or 0.0) + durations[day]
        total.add(counts)
    active = durations.keys() | info['dates']
    return Report(days, total.totals(seconds), streak(end, active), has_activity, has_reviews)
