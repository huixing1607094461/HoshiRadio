"""A rebuildable transcript index owned by one library window."""
from array import array
from collections import defaultdict
import re
import stat
import unicodedata

from courses import content, read
from lexicon import hira


CHANGED = '节目或收藏已变化，请重新搜索。'


def norm(text):
    return hira(unicodedata.normalize('NFKC', text or '').casefold()).strip()


def _stamp(path, *, directory=False):
    try:
        info = path.lstat()
    except FileNotFoundError:
        if not directory:
            return None
        raise
    if getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError(CHANGED)
    if directory and stat.S_ISDIR(info.st_mode):
        return info.st_dev, info.st_ino
    if not directory and stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
        return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns
    raise ValueError(CHANGED)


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
    ocr = tuple((p.name, _stamp(p)) for p in sorted(folder.glob('ocr-*.json')))
    return folder, root, identity, entry.get('ocr'), ocr, tuple(_stamp(folder / n) for n in files)


def lines(entry, *, with_keys=False):
    folder = entry['folder']
    rows = content(entry, with_keys=True)
    edits = read(folder/'edits.json', {})
    notes = read(folder/'notebook35.json', {})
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
        self.rows = lines(entry, with_keys=True)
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
        self.clear()

    def clear(self):
        # A cancelled worker may still hold the previous dictionary.
        self._tracks = {}

    def track(self, entry, stop):
        tracks = self._tracks
        folder = entry['folder']
        if folder.parent != self.home / 'lessons' or stop.is_set():
            return None
        try:
            stamp = source(entry)
            old = tracks.get(folder)
            if old and old.stamp == stamp:
                return old
            track = Track(entry, stamp, stop)
            if stop.is_set() or stamp != source(entry):
                return None
            tracks[folder] = track
            return track
        except (OSError, ValueError, TypeError, AttributeError):
            return None
