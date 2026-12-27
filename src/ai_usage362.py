"""Private, content-free AI request ledger for 3.6.2.

The ledger deliberately stores no prompt, response, endpoint, model or key. It
only keeps the time bucket, local program label, feature, success state and
the usage value returned by the service when one was supplied.
"""
from contextlib import closing, contextmanager
from datetime import date, datetime
import sqlite3
import threading
import time

FILE = 'ai_usage362.sqlite3'
VERSION = 1
_local = threading.local()


def _valid_number(value):
    return type(value) in (int, float) and value >= 0


def validate(db):
    if db.execute('PRAGMA user_version').fetchone()[0] != VERSION:
        raise ValueError('AI 用量版本不兼容')
    for row in db.execute('SELECT at,day,month,program,feature,tokens,ok,retry,estimate FROM requests'):
        at, day, month, program, feature, tokens, ok, retry, estimate = row
        if not _valid_number(at) or date.fromisoformat(str(day)).isoformat() != day:
            raise ValueError('AI 用量日期无效')
        if not isinstance(month, str) or len(month) != 7 or month[4] != '-':
            raise ValueError('AI 用量月份无效')
        if not all(isinstance(x, str) and x for x in (program, feature)):
            raise ValueError('AI 用量标签无效')
        if tokens is not None and (type(tokens) is not int or tokens < 0):
            raise ValueError('AI token 数无效')
        if type(ok) is not int or ok not in (0, 1) or type(retry) is not int or retry not in (0, 1):
            raise ValueError('AI 请求状态无效')
        if estimate is not None and not _valid_number(estimate):
            raise ValueError('AI 估算金额无效')
    for key, value in db.execute('SELECT key,value FROM settings'):
        if key not in ('price_per_million', 'budget_monthly'):
            raise ValueError('AI 用量设置无效')
        float(value)


def _schema(db):
    if db.execute('PRAGMA user_version').fetchone()[0] == 0:
        db.execute('''CREATE TABLE requests(
            id INTEGER PRIMARY KEY,
            at REAL NOT NULL,
            day TEXT NOT NULL,
            month TEXT NOT NULL,
            program TEXT NOT NULL,
            feature TEXT NOT NULL,
            tokens INTEGER,
            ok INTEGER NOT NULL,
            retry INTEGER NOT NULL DEFAULT 0,
            estimate REAL)''')
        db.execute('CREATE INDEX requests_day ON requests(day)')
        db.execute('CREATE INDEX requests_program ON requests(program)')
        db.execute('CREATE TABLE settings(key TEXT PRIMARY KEY,value TEXT NOT NULL)')
        db.execute('PRAGMA user_version=1')
    validate(db)


class UsageStore:
    def __init__(self, home):
        self.path = home / FILE

    def _connect(self, write=False):
        db = sqlite3.connect(self.path, timeout=.5)
        db.execute('PRAGMA trusted_schema=OFF')
        if write:
            _schema(db)
        return db

    def record(self, feature, program, tokens=None, ok=True, retry=False, at=None):
        stamp = float(time.time() if at is None else at)
        day = date.fromtimestamp(stamp).isoformat()
        month = day[:7]
        tokens = tokens if type(tokens) is int and tokens >= 0 else None
        program = str(program or '未命名节目')[:160]
        feature = str(feature or '其他')[:40]
        with closing(self._connect(True)) as db, db:
            price = self.setting('price_per_million', db=db)
            estimate = tokens * price / 1_000_000 if tokens is not None and price > 0 else None
            db.execute('INSERT INTO requests(at,day,month,program,feature,tokens,ok,retry,estimate) VALUES(?,?,?,?,?,?,?,?,?)',
                       (stamp, day, month, program, feature, tokens, bool(ok), bool(retry), estimate))

    def setting(self, key, default=0.0, db=None):
        own = db is None
        db = db or self._connect(True)
        try:
            row = db.execute('SELECT value FROM settings WHERE key=?', (key,)).fetchone()
            return float(row[0]) if row else float(default)
        finally:
            if own:
                db.close()

    def configure(self, price_per_million, budget_monthly):
        price = max(0.0, float(price_per_million))
        budget = max(0.0, float(budget_monthly))
        with closing(self._connect(True)) as db, db:
            db.executemany('INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)',
                           [('price_per_million', str(price)), ('budget_monthly', str(budget))])
            db.execute('UPDATE requests SET estimate=tokens*?/1000000 WHERE tokens IS NOT NULL', (price,))

    def report(self, now=None):
        stamp = time.time() if now is None else now
        day = date.fromtimestamp(stamp).isoformat()
        month = day[:7]
        if not self.path.is_file():
            return {'day': day, 'month': month, 'day_rows': [], 'month_rows': [],
                    'day_tokens': 0, 'month_tokens': 0, 'day_unknown': 0,
                    'month_unknown': 0, 'day_failed': 0, 'month_failed': 0,
                    'estimate': 0.0, 'budget': self.setting('budget_monthly')}
        with closing(sqlite3.connect(self.path.as_uri()+'?mode=ro', uri=True)) as db:
            validate(db)
            def rows(where, value):
                return list(db.execute('''SELECT program,feature,count(*),sum(CASE WHEN ok=1 THEN 1 ELSE 0 END),
                    sum(CASE WHEN tokens IS NOT NULL THEN tokens ELSE 0 END),
                    sum(CASE WHEN tokens IS NULL AND ok=1 THEN 1 ELSE 0 END),
                    sum(CASE WHEN ok=0 THEN 1 ELSE 0 END),sum(COALESCE(estimate,0))
                    FROM requests WHERE %s=? GROUP BY program,feature ORDER BY program,feature''' % where, (value,)))
            def totals(where, value):
                row = db.execute('''SELECT sum(CASE WHEN tokens IS NOT NULL THEN tokens ELSE 0 END),
                    sum(CASE WHEN tokens IS NULL AND ok=1 THEN 1 ELSE 0 END),
                    sum(CASE WHEN ok=0 THEN 1 ELSE 0 END),sum(COALESCE(estimate,0))
                    FROM requests WHERE %s=?''' % where, (value,)).fetchone()
                return tuple(int(x or 0) if i < 3 else float(x or 0) for i, x in enumerate(row))
            dt, mt = totals('day', day), totals('month', month)
            return {'day': day, 'month': month, 'day_rows': rows('day', day), 'month_rows': rows('month', month),
                    'day_tokens': dt[0], 'day_unknown': dt[1], 'day_failed': dt[2], 'day_estimate': dt[3],
                    'month_tokens': mt[0], 'month_unknown': mt[1], 'month_failed': mt[2], 'month_estimate': mt[3],
                    'estimate': mt[3], 'budget': self.setting('budget_monthly')}


class _Tracker:
    def __init__(self, store, feature, program, retry=False):
        self.store, self.feature, self.program, self.retry = store, feature, program, retry
        self.done = False
        self.tokens = None

    def finish(self, tokens, ok):
        if self.done:
            return
        self.done = True
        self.tokens = tokens if type(tokens) is int and tokens >= 0 else None
        try:
            self.store.record(self.feature, self.program, tokens, ok, self.retry)
        except (OSError, sqlite3.Error, ValueError):
            # AI work must remain usable if the optional ledger is unwritable.
            pass


def active():
    return getattr(_local, 'tracker', None)


@contextmanager
def track(store, feature, program, retry=False):
    previous = active()
    tracker = _Tracker(store, feature, program, retry)
    _local.tracker = tracker
    try:
        yield tracker
    except Exception:
        tracker.finish(None, False)
        raise
    finally:
        _local.tracker = previous


def successful(tokens):
    tracker = active()
    if tracker:
        tracker.finish(tokens, True)


def failed():
    tracker = active()
    if tracker:
        tracker.finish(None, False)
