"""Bounded, library-local recovery hints. Loading never starts work."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile

from PySide6.QtCore import QIODevice, QLockFile, QSaveFile

import appearance450 as local
from recovery461 import JOURNAL


FILE = 'tasks465.json'
_KEY = re.compile(r'(download|analysis|ai)-[a-f0-9]{24,64}')
_LIMIT = 2 * 1024 * 1024
_ERRORS = (ValueError, OSError, TypeError, RuntimeError, OverflowError, sqlite3.Error, LookupError)


def _bytes(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode('utf8')


def _valid(record):
    return (type(record) is dict and len(record) <= 512
            and all(_KEY.fullmatch(k) and type(v) is dict and len(_bytes(v)) <= 16384
                    for k, v in record.items()))


def _unique(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError('任务记录重复')
    return value


def _load(home):
    try:
        raw, stamp = local._read(home / FILE, _LIMIT)
    except FileNotFoundError:
        return {}, None
    obj = json.loads(raw.decode('utf8'), object_pairs_hook=_unique)
    if (type(obj) is not dict or set(obj) != {'version', 'items'}
            or type(obj['version']) is not int or obj['version'] != 1 or not _valid(obj['items'])):
        raise ValueError('任务记录不可用')
    return obj['items'], stamp


def records(home):
    try:
        home = Path(home)
        with local._directory(home):
            return _load(home)[0]
    except _ERRORS:
        return {}


@contextmanager
def _locked(home):
    with local._directory(home) as (device, inode):
        lock = QLockFile(str(Path(tempfile.gettempdir()) / f'HoshiRadio-465-{device}-{inode}.lock'))
        lock.setStaleLockTime(0)
        if not lock.tryLock(1000):
            raise OSError('任务记录正在写入')
        try:
            yield
        finally:
            lock.unlock()


def _change(home, key, value, expected=None):
    try:
        if not _KEY.fullmatch(key):
            return False
        home = Path(home)
        with _locked(home):
            if os.path.lexists(home / JOURNAL):
                return False
            entries, stamp = _load(home)
            if expected is not None and entries.get(key) != expected:
                return False
            if value is None:
                if key not in entries:
                    return True
                del entries[key]
            else:
                entries[key] = value
            if not _valid(entries):
                return False
            raw = _bytes(dict(version=1, items=entries))
            if len(raw) > _LIMIT:
                return False
            output = QSaveFile(str(home / FILE))
            output.setDirectWriteFallback(False)
            if not output.open(QIODevice.WriteOnly) or output.write(raw) != len(raw):
                return False
            if _load(home)[1] != stamp:
                output.cancelWriting()
                return False
            return output.commit()
    except _ERRORS:
        return False


def put(home, key, data):
    return type(data) is dict and _change(home, key, data)


def drop(home, key, expected=None):
    return _change(home, key, None, expected)


def _handler(key):
    kind = _KEY.fullmatch(key)[1]
    if kind == 'analysis':
        import analysis465 as handler
    elif kind == 'ai':
        import resume_ai465 as handler
    else:
        import resume_download465 as handler
    return handler


def describe(w, key, data):
    try:
        if _KEY.fullmatch(key) and type(data) is dict:
            return _handler(key).describe(w, key, data)
    except _ERRORS + (KeyError, IndexError, AttributeError):
        pass
    return '无法核实的任务', '记录不完整，已禁止继续。请从原入口重新开始。', False, False


def resume(w, key, data, redo=False):
    if (w.retired or w.archiving or w.account_page.frozen or not w.account_page.idle()
            or not w.start.isEnabled() or type(data) is not dict
            or records(w.study_home).get(key) != data):
        return False
    try:
        if not describe(w, key, data)[3 if redo else 2]:
            return False
        return bool(_handler(key).resume(w, key, data, redo))
    except _ERRORS + (KeyError, IndexError, AttributeError):
        return False
