"""Local library. Keep the original 3.x cache folders and correction keys intact."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import wave
from captions351 import validate, original


def timeline(folder):
    data = read(folder/'timeline351.json', {})
    if data or (folder/'timeline351.json').exists():
        validate(data)
    return data


def track(folder, lines, hints):
    if folder:
        rows = timeline(folder).get('rows')
        if rows:
            return rows
    return original(lines, hints or ['']*len(lines))


def read(path, default):
    try:
        obj = json.loads(path.read_text('utf-8-sig'))
    except FileNotFoundError:
        return default
    if not isinstance(obj, type(default)):
        raise ValueError('无效的课程文件：' + path.name)
    return obj


def write(path, obj):
    with tempfile.NamedTemporaryFile('w', encoding='utf8', dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        json.dump(obj, f, ensure_ascii=False)
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def cue_key(a, raw):
    return str(a) + '|' + raw


def previous_sources(home):
    # The original key uses the absolute path, file timestamp, size and separation mode.
    found = {}
    for p in (home/'下载视频').glob('*.mp4'):
        try:
            stat = p.stat()
            key = str(p.resolve()) + str(stat.st_mtime_ns) + str(stat.st_size) + '0'
            for mode in ('v2', 'v3voc'):
                digest = hashlib.sha256((key + mode).encode()).hexdigest()[:20]
                found[digest] = (str(p), mode == 'v3voc')
        except OSError:
            continue
    return found


def valid_lines(lines):
    if not lines:
        return False
    for row in lines:
        if (not isinstance(row, list) or len(row) != 4 or not isinstance(row[2], str)
                or not isinstance(row[0], (int, float)) or not 0 <= row[0] < 1e9
                or not isinstance(row[1], (int, float)) or not 0 <= row[1] < 1e9):
            return False
    return True


def file_stamp(path, *, directory=False):
    """scandir alone omits file IDs and hard-link counts on Windows."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        if not directory:
            return None
        raise
    if getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError('节目资料包含链接。')
    if directory and stat.S_ISDIR(info.st_mode):
        return info.st_dev, info.st_ino
    if not directory and stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
        return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns
    raise ValueError('节目资料类型已变化。')


def _summary(folder, stamp):
    info = read(folder/'course35.json', {}) if stamp[3] else {}
    if (any(not isinstance(info.get(k, ''), str) for k in ('title', 'source', 'tag'))
            or any(not isinstance(info.get(k, 0), (int, float)) for k in ('updated', 'row', 'position'))
            or not isinstance(info.get('learned', []), list)):
        raise ValueError('节目资料异常。')
    lines = read(folder/'turbo10.json', [])
    if not valid_lines(lines):
        raise ValueError()
    with wave.open(str(folder/'audio.wav'), 'rb') as f:
        length = int(f.getnframes()*1000/f.getframerate())
    if 'updated' not in info:
        seconds, ns = divmod(stamp[1][3], 1_000_000_000)
        info['updated'] = seconds + ns / 1e9
    info.update(count=len(lines), length=length)
    if stamp[4]:
        rows = timeline(folder)['rows']
        marks = set(info.get('learned', []))
        info.update(count=len(rows), learned=[r[5] for r in rows if r[5] in marks])
    return info, lines[0][2][:35]


def _snapshot(folder):
    return (file_stamp(folder, directory=True), file_stamp(folder/'turbo10.json'),
            file_stamp(folder/'audio.wav'), file_stamp(folder/'course35.json'),
            file_stamp(folder/'timeline351.json'))


def _remember(cache, folder, value):
    if cache is not None and (len(cache) < 4096 or folder in cache):
        cache[folder] = value


def scan(home, *, cache=None, stop=None):
    entries, skipped, sources = [], 0, None
    root = home/'lessons'
    if stop is not None and stop.is_set():
        return [], 0
    try:
        file_stamp(home, directory=True)
        file_stamp(root, directory=True)
        with os.scandir(root) as paths:
            folders = [root / p.name for p in paths if re.fullmatch('[a-f0-9]{20}', p.name)
                       and p.is_dir(follow_symlinks=False)]
    except FileNotFoundError:
        return [], 0
    except (OSError, ValueError):
        return [], 1
    for folder in folders:
        if stop is not None and stop.is_set():
            return [], 0
        try:
            stamp = _snapshot(folder)
            if stamp[1] is None:
                continue
            old = cache.get(folder) if cache is not None else None
            if old and old[0] == stamp:
                info, first = deepcopy(old[1]), old[2]
            else:
                info, first = _summary(folder, stamp)
                if cache is not None and (not stamp[3] or stamp[3][2] <= 65536):
                    _remember(cache, folder, (stamp, deepcopy(info), first))
            if not info.get('source'):
                if sources is None:
                    sources = previous_sources(home)
                if folder.name in sources:
                    source, clean = sources[folder.name]
                    info.update(source=source, clean=clean)
            if 'title' not in info:
                info['title'] = Path(info.get('source', '')).stem or first or '音频课程'
            info['folder'] = folder
            entries.append(info)
        except (OSError, ValueError, EOFError, wave.Error, TypeError, KeyError, ZeroDivisionError, RecursionError):
            skipped += 1
    return sorted(entries, key=lambda c: c['updated'], reverse=True), skipped


def update_info(folder, changes):
    path = folder/'course35.json'
    info = read(path, {})
    info.update(changes)
    write(path, info)
    return info


def content(entry, with_keys=False):
    folder = entry['folder']
    lines = read(folder/'turbo10.json', [])
    if not valid_lines(lines):
        raise ValueError('台词缓存不可读')
    hints = [''] * len(lines)
    name = entry.get('ocr')
    if name is None:
        name = next((p.name for p in sorted(folder.glob('ocr-*.json'))), '')
    if re.fullmatch(r'ocr-(?:precise-)?[0-9.]+\.json', name):
        found = read(folder/name, [])
        if len(found) == len(lines):
            hints = found
    rows = track(folder, lines, hints)
    if with_keys:
        return rows
    return [r[:4] for r in rows], [r[4] for r in rows]


def examples(entries, query, morphology, cancelled, limit=300):
    """Compatibility adapter for callers using the original five-column result."""
    from examples352 import search
    for hit in search(entries, query, morphology, cancelled, limit=limit):
        yield hit.entry, hit.index, hit.start, hit.text, hit.zh


def audio_signature(folder):
    """Read five short PCM samples from legacy caches that lack a media ID."""
    digest = hashlib.sha256()
    try:
        with wave.open(str(folder/'audio.wav'), 'rb') as sound:
            rate = sound.getframerate()
            size = sound.getnframes()
            if size < 5*rate:
                return None
            distinct = set()
            for i, pos in enumerate((1, 3, 5, 7, 9)):
                sound.setpos((size-rate)*pos//10)
                block = sound.readframes(rate)
                if block.strip(b'\0'):
                    distinct.add(block)
                if len(distinct) + (4 - i) < 3:
                    return None
                digest.update(block)
            if len(distinct) >= 3:
                return size, rate, digest.digest()
    except (OSError, EOFError, wave.Error):
        pass
    return None


def programs(entries, *, cache=None, stop=None):
    """Group only the library view. Every transcript and its progress keep their folder."""
    from collections import Counter
    from media_title import reference

    durations = Counter(e['length'] for e in entries)
    parent = list(range(len(entries)))
    seen = {}

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def link(i, key):
        other = seen.setdefault(key, i)
        parent[root(i)] = root(other)

    for i, entry in enumerate(entries):
        if stop is not None and stop.is_set():
            return []
        source = entry.get('source')
        if source:
            link(i, ('path', os.path.normcase(os.path.normpath(source))))
            ref = reference(Path(source).stem)
            if ref:
                link(i, ('media', ref))
        if durations[entry['length']] > 1:
            folder = entry['folder']
            try:
                stamp = file_stamp(folder/'audio.wav') if cache is not None else None
                old = cache.get(folder) if cache is not None else None
                if old and old[0] == stamp:
                    signature = old[1]
                else:
                    signature = audio_signature(folder)
                    _remember(cache, folder, (stamp, signature))
            except (OSError, ValueError):
                continue
            if signature:
                link(i, ('pcm', signature))

    groups = {}
    for i, entry in enumerate(entries):
        groups.setdefault(root(i), []).append(entry)

    def priority(e):
        source = e.get('source', '')
        video = bool(source and not e.get('audio') and Path(source).suffix.lower() not in
                     ('.mp3', '.wav', '.m4a', '.ogg', '.aac', '.flac'))
        return (video and Path(source).is_file(), video, bool(e.get('updated_by_user')), e['updated'])

    result = []
    for group in groups.values():
        if len(group) == 1:
            result.append(group[0])
            continue
        variants = sorted(group, key=priority, reverse=True)
        card = dict(variants[0], variants=variants, updated=max(e['updated'] for e in variants))
        result.append(card)
    return result
