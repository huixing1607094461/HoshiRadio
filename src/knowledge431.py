"""Read saved explanations and resolve exact, contiguous transcript anchors."""
from typing import NamedTuple

from courses import read
from knowledge430 import CHANGED, source
from notes355 import valid_record, versions
import sentences


SINGLE, PASSAGE, MEMO = '单句讲解', '选段讲解', '个人笔记'


def _unpack(value):
    try:
        return tuple(map(tuple, sentences.unpack(value)))
    except (TypeError, ValueError, RecursionError):
        return ()


def original(anchor):
    return '\n'.join(line for _, line in anchor)


class Positions:
    def __init__(self, rows):
        self.rows = rows
        self.keys = {}
        for i, row in enumerate(rows):
            key = row[5]
            self.keys[key] = i if key not in self.keys else None

    def locate(self, anchor):
        first = self.keys.get(anchor[0][0]) if anchor else None
        if first is None:
            return ()
        for i, (key, text) in enumerate(anchor, first):
            if not key or not text.strip() or self.keys.get(key) != i or self.rows[i][2] != text:
                return ()
        return tuple(range(first, first + len(anchor)))


def memo_anchor(raw, data, a, b, text):
    if raw:
        return _unpack(raw)
    # A legacy memo without an anchor needs one unique match at the saved bounds.
    i = data.locations.get((a, b, text), -1) if raw == '' and data else -1
    return ((data.rows[i][5], text),) if i >= 0 else ()


def memos(db):
    if not sentences.exists(db):
        return {}
    return {card: (anchor, memo) for card, anchor, memo in
            db.execute("SELECT card,anchor,memo FROM ranges361 WHERE memo<>''")
            if isinstance(memo, str) and memo.strip()}


class Explanation(NamedTuple):
    key: str
    anchor: tuple
    note: str
    depth: str
    at: str = ''
    active: bool = False
    translation: str = ''


def notebook(entry, stamp):
    if source(entry) != stamp:
        raise ValueError(CHANGED)
    book = read(entry['folder'] / 'notebook35.json', {})
    if source(entry) != stamp:
        raise ValueError(CHANGED)
    return book


def explanations(key, record, category):
    if not valid_record(record):
        return
    if category == SINGLE:
        seen = set()
        for item in reversed(versions(record)):
            line, text, depth = item['line'], item['text'], item['depth']
            if not text.strip() or (line, text, depth) in seen:
                continue
            seen.add((line, text, depth))
            active = record.get('notes', {}).get(line) == text
            yield Explanation(key, ((key, line),), text, depth, item['at'], active)
    else:
        for raw, notes in record.get('passage_notes', {}).items():
            anchor = _unpack(raw)
            if len(anchor) < 2:
                continue
            translation = record.get('passages', {}).get(raw, '')
            for depth, text in notes.items():
                if text.strip():
                    yield Explanation(key, anchor, text, depth, translation=translation)


def validate(hit, rows):
    if (not hit.rows or hit.rows[0] != hit.index or hit.key != hit.anchor[0][0]
            or original(hit.anchor) != hit.text or Positions(rows).locate(hit.anchor) != hit.rows
            or (rows[hit.index][0], rows[hit.rows[-1]][1]) != (hit.start, hit.end)):
        raise ValueError(CHANGED)
    if hit.category != MEMO:
        book = notebook(hit.entry, hit.identity[0])
        if hit.identity[1] not in explanations(hit.key, book.get(hit.key), hit.category):
            raise ValueError(CHANGED)
