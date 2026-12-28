"""Local activity ledger. No media paths, transcript text or remote requests."""
from contextlib import closing
from datetime import date, datetime, timedelta
from hashlib import sha256
import sqlite3
import time

import review354 as review
import rounds413
import sentences

FILE = 'today360.sqlite3'
DEFAULTS = (30, 10, 30, 20, 5)
IDLE = 300


def midnight(day):
    return datetime.combine(day, datetime.min.time()).timestamp()


def ensure_schema(db):
    if db.execute('PRAGMA user_version').fetchone()[0] == 0:
        db.execute('CREATE TABLE periods(day TEXT,start REAL,end REAL,PRIMARY KEY(day,start))')
        db.execute('CREATE TABLE marks(day TEXT,key TEXT,PRIMARY KEY(day,key))')
        db.execute('CREATE TABLE goals(id INTEGER PRIMARY KEY,value INTEGER)')
        db.execute('PRAGMA user_version=1')
    elif db.execute('PRAGMA user_version').fetchone()[0] != 1:
        raise ValueError('学习统计版本不兼容')


def validate_activity(db):
    from listening423 import validate as validate_listening
    validate_listening(db)
    if db.execute('PRAGMA user_version').fetchone()[0] != 1:
        raise ValueError('学习统计版本不兼容')
    last = {}
    for day, start, end in db.execute('SELECT day,start,end FROM periods ORDER BY day,start'):
        date.fromisoformat(str(day))
        if not all(type(x) in (int,float) for x in (start,end)) or not last.get(day,0) <= start < end <= min(start+90000,253402300799):
            raise ValueError('学习时段无效')
        last[day] = end
    for day, key in db.execute('SELECT day,key FROM marks'):
        date.fromisoformat(str(day))
        if not isinstance(key,str) or len(key)!=64:
            raise ValueError('精听记录无效')
    for idx, value in db.execute('SELECT id,value FROM goals'):
        if type(idx)!=int or idx not in range(len(DEFAULTS)) or type(value)!=int or not 0<=value<=9999:
            raise ValueError('学习目标无效')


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
        goals = list(DEFAULTS)
        if not self.path.exists():
            return {},0,goals
        with closing(sqlite3.connect(self.path.as_uri()+'?mode=ro',uri=True,timeout=.2)) as db:
            if db.execute('PRAGMA user_version').fetchone()[0]!=1:
                raise ValueError('学习统计版本不兼容')
            for i,value in db.execute('SELECT id,value FROM goals'):
                if type(i)!=int or i not in range(len(goals)) or type(value)!=int or not 0<=value<=9999:
                    raise ValueError('学习目标无效')
                goals[i] = value
            days = {date.fromisoformat(d):seconds for d,seconds in
                    db.execute('SELECT day,sum(end-start) FROM periods GROUP BY day')}
            count = db.execute('SELECT count(*) FROM marks WHERE day=?',(today.isoformat(),)).fetchone()[0]
            return days,count,goals


def cards(path, now):
    result = dict(due=0, forgotten=set(), hard=set(), mastered=0, new=0, reviewed=0,
                  practiced=0, attempts=0, dates=set(), next_due=None)
    if not path.is_file():
        return result
    today = date.fromtimestamp(now)
    begin, end = midnight(today), midnight(today+timedelta(days=1))
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=.2)) as db:
        db.row_factory = sqlite3.Row
        rows = {r['id']:r for r in db.execute('SELECT id,word,base,pos,days,due FROM cards')}
        result['due'] = sum(r['due']<=now for r in rows.values())
        result['next_due'] = min((r['due'] for r in rows.values() if r['due']>now),default=None)
        words = rounds413.word_keys(rows.values())
        result['mastered'] = len({word for i,word in words.items() if rows[i]['days']>=8})
        result['hard'] = sentences.manual(db).intersection(rows)
        if not review.log_exists(db):
            return result
        first, latest, graded, practiced = {}, {}, set(), set()
        for card,at,grade,previous in db.execute(
                'SELECT card,at,grade,previous FROM reviews354 ORDER BY at,rowid'):
            result['dates'].add(date.fromtimestamp(at))
            if begin<=at<end:
                result['attempts'] += 1
                if card in rows:
                    graded.add(card)
                    if not rows[card]['word'] and latest.get(card) in (0,1):
                        practiced.add(card)
            latest[card] = grade
            rounds413.note_first(first, words, card, at, previous)
        result['forgotten'] = {i for i in rows if latest.get(i)==0}
        if sentences.exists(db):
            practiced.update(r[0] for r in db.execute('SELECT card FROM drills361 WHERE day=?',(today.isoformat(),)))
        result['hard'] |= {i for i,r in rows.items() if not r['word'] and latest.get(i) in (0,1)}
        result.update(new=sum(begin<=at<end for at in first.values()),
                      reviewed=len(graded),practiced=len(practiced))
    return result
