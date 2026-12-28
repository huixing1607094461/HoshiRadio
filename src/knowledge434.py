"""Rebuild one library's in-memory index and pair hits from the same search."""
from pathlib import Path
from typing import NamedTuple

from courses import scan
from knowledge430 import Index


class Report(NamedTuple):
    index: Index
    count: int
    lines: int
    skipped: int


def rebuild(home, stop, progress):
    """Build off to the side. Only the active window can publish the result."""
    if stop.is_set():
        return None
    entries, skipped = scan(home)
    index = Index(home)
    count = lines = 0
    for done, entry in enumerate(entries, 1):
        if stop.is_set():
            return None
        track = index.track(entry, stop)
        if stop.is_set():
            return None
        if track is None:
            skipped += 1
        else:
            count += 1
            lines += len(track.rows)
        progress(done, len(entries))
    return None if stop.is_set() else Report(index, count, lines, skipped)


def _location(hit):
    if hit is None or hit.index < 0 or not hit.key or not hit.text.strip():
        return None
    program = hit.entry.get('program_id')
    folder = hit.entry.get('folder')
    stamp = hit.identity and hit.identity[0]
    if (type(program) is not int or program <= 0 or not isinstance(folder, Path)
            or not stamp or stamp[0] != folder or not 0 <= hit.start < hit.end
            or len(hit.anchor) != len(hit.rows)
            or hit.rows and hit.rows[0] != hit.index):
        return None
    source = hit.entry.get('source')
    return program, folder, Path(source) if source else None


def alternatives(left, hits):
    """Use only search snapshots here. Revalidate the chosen pair before opening."""
    current = _location(left)
    if not current:
        return ()
    program, folder, source = current
    other = {}
    for hit in sorted(hits, key=lambda h: h.category != '台词'):
        location = _location(hit)
        if not location:
            continue
        group, path, media = location
        if (group == program or path == folder or path.parent != folder.parent
                or source and source == media):
            continue
        # Several matches (e.g. a card, a note and the transcript) can share a clip.
        other.setdefault((group, hit.start, hit.end, hit.text), hit)
    return tuple(other.values())
