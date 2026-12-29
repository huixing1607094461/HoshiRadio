"""A rebuildable transcript index owned by one library window."""
from array import array
from collections import OrderedDict, defaultdict
import os
import re
from threading import Lock
import unicodedata

from courses import content, file_stamp, programs, read, scan
from lexicon import hira


CHANGED = '节目或收藏已变化，请重新搜索。'


def norm(text):
    return hira(unicodedata.normalize('NFKC', text or '').casefold()).strip()


def _stamp(path, *, directory=False):
    try:
        return file_stamp(path, directory=directory)
    except ValueError as exc:
        raise ValueError(CHANGED) from exc


def owner(path):
    """A review alone can change the database timestamp and size."""
    if not path or not (stamp := _stamp(path)):
        raise ValueError(CHANGED)
    return path, _stamp(path.parent, directory=True), stamp[:2]


def source(entry):
    folder = entry['folder']
    if folder.parent.name != 'lessons' or not re.fullmatch('[a-f0-9]{20}', folder.name):
        raise ValueError(CHANGED)
    root = _stamp(folder.parent, directory=True)
    identity = _stamp(folder, directory=True)
    files = ('turbo10.json', 'timeline351.json', 'edits.json', 'notebook35.json',
             'offset32.txt', 'audio.wav')
    with os.scandir(folder) as paths:
        present = {os.path.normcase(p.name): p.name for p in paths}
    ocr = tuple((present[n], _stamp(folder / present[n])) for n in sorted(present)
                if n.startswith('ocr-') and n.endswith('.json'))
    observed = tuple(_stamp(folder / n) if n in present else None for n in files)
    return folder, root, identity, entry.get('ocr'), ocr, observed


def lines(entry, *, with_keys=False, book=None):
    folder = entry['folder']
    rows = content(entry, with_keys=True)
    edits = read(folder/'edits.json', {})
    notes = read(folder/'notebook35.json', {}) if book is None else book
    try:
        shift = float((folder/'offset32.txt').read_text('ascii'))
        if not -60 <= shift <= 60:
            shift = 0
    except (OSError, ValueError):
        shift = 0
    result = []
    for a, b, raw, _, hint, key in rows:
        jp = edits.get(key, raw)
        record = notes.get(key, {})
        zh = record.get('zh', hint)
        note = record.get('notes', {}).get(jp, '')
        start = max(0, a+shift)
        row = start, max(start+.1, b+shift), jp, zh, note
        result.append((*row, key) if with_keys else row)
    return result


class Track:
    def __init__(self, entry, stamp, stop):
        self.stamp = stamp
        self.book = read(entry['folder']/'notebook35.json', {})
        self.rows = lines(entry, with_keys=True, book=self.book)
        # Budget by source JSON bytes, excluding the audio which is never cached.
        self.size = sum(s[2] for s in stamp[-1][:-1] if s) + sum(s[2] for _, s in stamp[-2] if s)
        self.normalized = []
        self.postings = defaultdict(lambda: array('I'))
        self.locations = {}
        for i, (a, b, jp, zh, _, _) in enumerate(self.rows):
            if stop.is_set():
                return
            text, chinese = norm(jp), norm(zh)
            self.normalized.append((text, chinese))
            for char in set(text + chinese):
                self.postings[char].append(i)
            key = (a, b, jp)
            self.locations[key] = -1 if key in self.locations else i

    def candidates(self, needle):
        # One character is a valid Japanese query. Check the full substring afterwards.
        if not needle:
            return range(len(self.rows))
        return min((self.postings.get(c, ()) for c in set(needle)), key=len)


class Index:
    def __init__(self, home):
        self.home = home
        self._lock = Lock()
        self.clear()

    def clear(self):
        # A cancelled worker may still hold the previous dictionary.
        with self._lock:
            self._tracks = OrderedDict()
            self._size = 0
            self._summaries = {}
            self._audio = {}

    def scan(self, stop=None):
        cache = self._summaries
        result = scan(self.home, cache=cache, stop=stop)
        return result if cache is self._summaries and not (stop and stop.is_set()) else ([], 0)

    def programs(self, entries, stop=None):
        cache = self._audio
        if any(e['folder'].parent != self.home / 'lessons' for e in entries):
            return []
        result = programs(entries, cache=cache, stop=stop)
        return result if cache is self._audio and not (stop and stop.is_set()) else []

    def track(self, entry, stop):
        tracks = self._tracks
        folder = entry['folder']
        if folder.parent != self.home / 'lessons' or stop.is_set():
            return None
        try:
            stamp = source(entry)
            with self._lock:
                if tracks is not self._tracks or stop.is_set():
                    return None
                old = tracks.get(folder)
                if old and old.stamp == stamp:
                    tracks.move_to_end(folder)
                    return old
            track = Track(entry, stamp, stop)
            if stop.is_set() or stamp != source(entry):
                return None
            with self._lock:
                if tracks is not self._tracks or stop.is_set():
                    return None
                if folder in tracks:
                    self._size -= tracks.pop(folder).size
                tracks[folder] = track
                self._size += track.size
                while len(tracks) > 2048 or self._size > 64 * 1024 * 1024:
                    self._size -= tracks.popitem(last=False)[1].size
            return track
        except (OSError, ValueError, TypeError, AttributeError):
            return None
