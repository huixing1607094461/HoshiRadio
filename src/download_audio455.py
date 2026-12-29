"""Publish complete online listening tracks while keeping lesson audio in place."""
from contextlib import ExitStack
from functools import lru_cache
import json
import re
import threading

import appearance450 as local
from downloads455 import copy_one, directory
from media_title import candidate


_LOCK = threading.Lock()


def _check(cancel):
    if cancel is not None and cancel.is_set():
        raise InterruptedError


def _existing(home, cancel):
    found = {}
    try:
        root = directory(home)
    except FileNotFoundError:
        return found
    with local._directory(root):
        for path in root.iterdir():
            _check(cancel)
            if path.suffix.lower() == '.wav':
                try:
                    size = local._stamp(local._info(path))[2]
                except (OSError, ValueError):
                    continue
                found.setdefault(size, []).append(path)
    return found


@lru_cache(maxsize=256)
def _same(source, stamp, other, other_stamp):
    # The two file identities, sizes and modification times invalidate this cache.
    with ExitStack() as stack:
        if (local._stamp(local._pin(source, stack)) != stamp or
                local._stamp(local._pin(other, stack)) != other_stamp):
            raise ValueError('音轨已变化，请刷新。')
        a = stack.enter_context(source.open('rb'))
        b = stack.enter_context(other.open('rb'))
        while chunk := a.read(1024 * 1024):
            if chunk != b.read(len(chunk)):
                return False
        return not b.read(1)


def _publish(home, wav, title, existing, cancel):
    stamp = local._stamp(local._info(wav))
    for other in existing.get(stamp[2], ()):
        _check(cancel)
        with local._directory(other.parent):
            if _same(wav, stamp, other, local._stamp(local._info(other))):
                return other
    _check(cancel)
    root = directory(home, create=True)
    name = candidate(root, title if isinstance(title, str) and title.strip() else '在线音轨').with_suffix('.wav').name
    path = copy_one(home, wav, name, cancel=cancel)
    existing.setdefault(stamp[2], []).append(path)
    return path


def publish(home, wav, title, cancel=None):
    """Called by the download worker after the lesson WAV has been committed."""
    with _LOCK, local._directory(wav.parent):
        return _publish(home, wav, title, _existing(home, cancel), cancel)


def collect(home, cancel=None):
    """Recover earlier online tracks only. Imported local originals have a source."""
    failed = 0
    lessons = home / 'lessons'
    _check(cancel)
    try:
        with local._directory(lessons):
            folders = [p for p in lessons.iterdir() if re.fullmatch('[a-f0-9]{20}', p.name)]
    except FileNotFoundError:
        return 0
    with _LOCK:
        existing = _existing(home, cancel)
        for folder in folders:
            _check(cancel)
            try:
                with local._directory(folder):
                    try:
                        raw, _ = local._read(folder / 'course35.json', 8 * 1024 * 1024)
                    except FileNotFoundError:
                        continue
                    data = json.loads(raw.decode('utf-8-sig'))
                    if (not isinstance(data, dict) or data.get('audio') is not True
                            or data.get('source')):
                        continue
                    _publish(home, folder / 'audio.wav', data.get('title'), existing, cancel)
            except InterruptedError:
                raise
            except (OSError, ValueError, RecursionError):
                failed += 1
    return failed
