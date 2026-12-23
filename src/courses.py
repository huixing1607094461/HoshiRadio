"""Local library. Keep the original 3.x cache folders and correction keys intact."""
import hashlib
import json
import os
from pathlib import Path
import re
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
    return bool(lines) and all(isinstance(row, list) and len(row) == 4
        and all(isinstance(t, (int, float)) and 0 <= t < 1e9 for t in row[:2])
        and isinstance(row[2], str) for row in lines)


def scan(home):
    sources = previous_sources(home)
    entries, skipped = [], 0
    for path in (home/'lessons').glob('*/turbo10.json'):
        folder = path.parent
        if not re.fullmatch('[a-f0-9]{20}', folder.name):
            continue
        try:
            info = read(folder/'course35.json', {})
            source, clean = sources.get(folder.name, ('', False))
            if source and not info.get('source'):
                info.update(source=source, clean=clean)
            lines = read(path, [])
            if not valid_lines(lines):
                raise ValueError()
            with wave.open(str(folder/'audio.wav'), 'rb') as f:
                length = int(f.getnframes()*1000/f.getframerate())
            title = Path(info.get('source', '')).stem or lines[0][2][:35] or '音频课程'
            info.setdefault('title', title)
            info.setdefault('updated', path.stat().st_mtime)
            info.update(folder=folder, count=len(lines), length=length)
            if (folder/'timeline351.json').exists():
                rows = timeline(folder)['rows']
                marks = set(info.get('learned', []))
                info.update(count=len(rows), learned=[r[5] for r in rows if r[5] in marks])
            entries.append(info)
        except (OSError, ValueError, EOFError, wave.Error, TypeError, KeyError):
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
    """Search raw/corrected text, Chinese and normalized dictionary forms offline."""
    import unicodedata
    def normalize(s):
        return unicodedata.normalize('NFKC', s).casefold().strip()
    needle = normalize(query)
    if not needle:
        return
    analyzer = None
    if morphology:
        import sudachipy
        analyzer = sudachipy.Dictionary().tokenizer()
    n = 0
    for entry in entries:
        if cancelled.is_set():
            break
        try:
            folder = entry['folder']
            rows = content(entry, with_keys=True)
            edits = read(folder/'edits.json', {})
            notes = read(folder/'notebook35.json', {})
        except (OSError, ValueError):
            continue
        for i, (a, b, raw, _, hint, key) in enumerate(rows):
            if cancelled.is_set():
                return
            text = edits.get(key, raw)
            zh = notes.get(key, {}).get('zh', hint)
            match = needle in normalize(text) or needle in normalize(zh)
            if not match and analyzer:
                match = any(needle in (normalize(w.dictionary_form()), normalize(w.normalized_form()))
                            for w in analyzer.tokenize(text))
            if match:
                yield entry, i, a, text, zh
                n += 1
                if n >= limit:
                    return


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
            for pos in (1, 3, 5, 7, 9):
                sound.setpos((size-rate)*pos//10)
                block = sound.readframes(rate)
                if block.strip(b'\0'):
                    distinct.add(block)
                digest.update(block)
            if len(distinct) >= 3:
                return size, rate, digest.digest()
    except (OSError, EOFError, wave.Error):
        pass
    return None


def programs(entries):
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
        source = entry.get('source')
        if source:
            link(i, ('path', os.path.normcase(os.path.normpath(source))))
            ref = reference(Path(source).stem)
            if ref:
                link(i, ('media', ref))
        if durations[entry['length']] > 1:
            signature = audio_signature(entry['folder'])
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
