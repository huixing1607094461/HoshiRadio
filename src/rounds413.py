"""One resumable practice queue per collection. Never store prompts, answers or audio."""
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
import json
import secrets
import sqlite3

import review354 as review


@dataclass(frozen=True)
class Round:
    daily: int = 10
    size: int = 20
    completed: int = 0
    ids: tuple = ()
    kind: int = 0
    mixed: int = 0
    revision: int = 0
    # Recomputed from current cards and history, never persisted.
    new: int = 0
    due: int = 0
    retry: int = 0
    learned: int = 0
    blocked: int = 0
    waiting: int = 0
    future: int | None = None
    current: str = ''
    short: bool = False

    @property
    def full(self):
        return self.completed >= self.size


def word_keys(rows):
    return {row['id']: review.key(row) for row in rows
            if row['word'] and row['pos'] not in ('语块', '语法', '表达')}


def note_first(first, words, card, at, previous):
    """Call in (at, rowid) order. A pre-existing interval marks an older word."""
    if card in words:
        first.setdefault(words[card], at if previous == 0 else 0)


_FIELDS = ('daily', 'size', 'completed', 'ids', 'kind', 'mixed')
_INVALID = '学习轮次数据无效'
_STALE = '学习进度已变化，请重新进入学习页'


def _check(condition):
    if not condition:
        raise ValueError(_INVALID)


def _check_state(state):
    for name, low, high in (('daily', 0, 999), ('size', 1, 999), ('completed', 0, 999),
                            ('kind', 0, review.MIXED), ('mixed', 0, review.MIXED - 1)):
        value = getattr(state, name)
        _check(type(value) is int and low <= value <= high)
    _check(len(state.ids) <= max(0, state.size - state.completed))
    _check(all(type(i) is int and 0 < i < 2**63 for i in state.ids))
    _check(len(set(state.ids)) == len(state.ids))
    _check(not state.mixed or state.kind == review.MIXED and state.ids)


def _unique_fields(pairs):
    data = dict(pairs)
    _check(len(data) == len(pairs))
    return data


def load(db):
    """Read old libraries without upgrading them. Invalid state never reaches the queue."""
    table = db.execute("SELECT type FROM sqlite_master WHERE name='round413' COLLATE NOCASE").fetchone()
    if table is None:
        return Round()
    _check(table[0] == 'table')
    columns = [(r[1], r[2], r[3], r[5]) for r in db.execute('PRAGMA table_xinfo(round413)')]
    _check(columns == [('id', 'INTEGER', 0, 1), ('revision', 'INTEGER', 1, 0), ('state', 'TEXT', 1, 0)])
    rows = db.execute('SELECT rowid,id,revision,state FROM round413 LIMIT 2').fetchall()
    if not rows:
        return Round()
    rowid, key, revision, raw = rows[0]
    _check(len(rows) == 1 and rowid == key == 1 and type(revision) is int and revision > 0)
    _check(isinstance(raw, str) and len(raw) <= 24000)
    try:
        data = json.loads(raw, object_pairs_hook=_unique_fields)
    except (ValueError, RecursionError):
        raise ValueError(_INVALID) from None
    _check(isinstance(data, dict) and data.keys() == set(_FIELDS) and isinstance(data['ids'], list))
    data['ids'] = tuple(data['ids'])
    state = Round(revision=revision, **data)
    _check_state(state)
    _check(state.completed or not state.kind)
    return state


def validate(db):
    """Validate a restored library before it can replace the current one."""
    try:
        state = load(db)
        if state.ids:
            _check(set(state.ids) <= {row[0] for row in db.execute('SELECT id FROM cards')})
    except sqlite3.Error:
        raise ValueError(_INVALID) from None


def _save(db, state, undo=None):
    """Caller holds the collection write transaction, including during grading."""
    _check_state(state)
    # Only automatic refills and question choices may extend an existing receipt.
    continuing = review.can_undo(db, undo) and undo.revision == state.revision
    # An opaque revision also rejects a window bound to another library with the same IDs.
    state = replace(state, revision=secrets.randbits(62) + 1)
    raw = json.dumps({key: getattr(state, key) for key in _FIELDS}, separators=(',', ':'))
    db.execute("""CREATE TABLE IF NOT EXISTS round413(
        id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL, state TEXT NOT NULL)""")
    changed = db.execute("""INSERT INTO round413 VALUES(1,?,?) ON CONFLICT(id) DO UPDATE
                            SET revision=excluded.revision,state=excluded.state""", (state.revision, raw))
    _check(changed.rowcount == 1)
    if continuing:
        undo.changes, undo.revision = db.total_changes, state.revision
    return state


def _current(db, expected):
    current = load(db)
    if expected is not None and current.revision != expected.revision:
        raise ValueError(_STALE)
    return current


def _queue(db, state, now):
    cursor = db.cursor()
    cursor.row_factory = sqlite3.Row
    rows = {r['id']: r for r in cursor.execute('SELECT id,word,base,pos,days,due FROM cards')}
    words = word_keys(rows.values())
    first, graded = {}, set()
    if review.log_exists(db):
        for card, at, previous in db.execute(
                'SELECT card,at,previous FROM reviews354 WHERE card IS NOT NULL ORDER BY at,rowid'):
            note_first(first, words, card, at, previous)
            graded.add(card)
    today = date.fromtimestamp(now)
    start = datetime.combine(today, datetime.min.time()).timestamp()
    end = datetime.combine(today + timedelta(days=1), datetime.min.time()).timestamp()
    learned = sum(start <= at < end for at in first.values())
    due = {i for i, row in rows.items() if row['due'] <= now}
    future = min((r['due'] for r in rows.values() if r['due'] > now), default=None)
    short = any(r['due'] == future and not r['days'] and i in graded for i, r in rows.items())
    kept = [i for i in state.ids if i in due]
    added = list(due.difference(kept))
    if added and len(kept) < state.size - state.completed:
        review.shuffle(added)

    # Reserve quota by lemma, not by example. A manually advanced due date is not a grade.
    ids, reserved, blocked = [], set(), set()
    counts = {'new': 0, 'due': 0, 'retry': 0}
    current, waiting = '', 0
    for i in kept + added:
        fresh = not rows[i]['days'] and i not in graded
        key = words.get(i)
        if fresh and key and key not in first and key not in reserved:
            if learned + len(reserved) >= state.daily:
                blocked.add(key)
                continue
            reserved.add(key)
        if len(ids) + state.completed >= state.size:
            waiting += 1
            continue
        category = 'new' if fresh else ('due' if rows[i]['days'] else 'retry')
        if not ids:
            current = category
        ids.append(i)
        counts[category] += 1
    mixed = state.mixed if ids and state.ids and ids[0] == state.ids[0] else 0
    return replace(state, ids=tuple(ids), mixed=mixed, current=current, short=short, **counts,
                   learned=learned, blocked=len(blocked), waiting=waiting, future=future)


def prepare(db, now, *, daily=None, size=None, next_round=False, expected=None, undo=None):
    """Reconcile the saved order, filling only free slots and never auto-starting another round."""
    with db:
        db.execute('BEGIN IMMEDIATE')
        old = _current(db, expected)
        if next_round and not old.full:
            raise ValueError('本轮尚未结束')
        state = Round(daily=old.daily, size=old.size) if next_round else old
        if daily is not None or size is not None:
            state = replace(state, daily=state.daily if daily is None else daily,
                            size=state.size if size is None else size)
            _check_state(replace(state, ids=(), mixed=0))
        state = _queue(db, state, now)
        if any(getattr(state, key) != getattr(old, key) for key in _FIELDS):
            automatic = daily is None and size is None and not next_round
            state = _save(db, state, undo if automatic else None)
    return state


def remember(db, state, kind, mixed=0, *, undo=None):
    """Before the first grade the direction belongs only to this window."""
    changed = replace(state, kind=kind, mixed=mixed)
    _check_state(changed)
    if not state.completed or state == changed:
        return changed
    with db:
        db.execute('BEGIN IMMEDIATE')
        _current(db, state)
        return _save(db, changed, undo)


def on_grade(db, card, expected):
    """Advance only a grade submitted from the current study queue."""
    state = _current(db, expected)
    if expected is None:
        changed = _discard(db, state, card) if state.revision else state
        return state, changed.revision
    if not state.ids or state.ids[0] != card:
        raise ValueError(_STALE)
    changed = _save(db, replace(state, completed=state.completed + 1, ids=state.ids[1:],
                                kind=expected.kind, mixed=0))
    return state, changed.revision


def restore_grade(db, saved, revision):
    """Restore the pre-grade queue, giving it a fresh revision to reject stale windows."""
    if load(db).revision != revision:
        raise ValueError(_STALE)
    if saved.revision:
        _save(db, saved)
    elif revision:
        _check(db.execute('DELETE FROM round413 WHERE id=1').rowcount == 1)


def _discard(db, state, card):
    ids = tuple(i for i in state.ids if i != card)
    mixed = 0 if state.ids and state.ids[0] == card else state.mixed
    return _save(db, replace(state, ids=ids, mixed=mixed))


def on_remove(db, card):
    state = load(db)
    if state.revision:
        _discard(db, state, card)
