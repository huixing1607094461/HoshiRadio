"""Subtitle files and non-destructive course timelines. All times are seconds."""
import html
import re
import uuid
from pathlib import Path

FORMATS = ('.srt', '.vtt', '.ass')
STAMP = r'(?:\d{1,3}:)?\d{1,2}:\d{2}[.,]\d{1,3}'
ARROW = re.compile(fr'^\s*({STAMP})\s*-->\s*({STAMP})(?:\s.*)?$')
KANA = re.compile('[ぁ-ゟァ-ヿ]')


def seconds(value):
    fields = value.strip().replace(',', '.').split(':')
    return sum(float(part)*60**i for i, part in enumerate(reversed(fields)))


def clean(s):
    s = re.sub(r'<rt\b[^>]*>.*?</rt>', '', s, flags=re.I)
    s = re.sub(r'<[^>]+>|\{\\[^}]*\}', '', s)
    return html.unescape(s).replace(r'\h', ' ').strip()


def cues(text, ass):
    if ass:
        events = False
        fields = 'layer start end style name marginl marginr marginv effect text'.split()
        for line in text.splitlines():
            line = line.strip()
            if line.startswith('['):
                events = line.lower() == '[events]'
            if not events:
                continue
            kind, _, value = line.partition(':')
            if kind.lower() == 'format':
                fields = [s.strip().lower() for s in value.split(',')]
            elif kind.lower() == 'dialogue':
                event = dict(zip(fields, value.split(',', len(fields)-1)))
                try:
                    yield seconds(event['start']), seconds(event['end']), re.split(r'\\[nN]', event['text'])
                except (KeyError, ValueError):
                    continue
    else:
        current = None
        for line in text.splitlines() + ['']:
            match = ARROW.match(line)
            if current and (match or not line.strip()):
                yield current
                current = None
            if match:
                current = (seconds(match[1]), seconds(match[2]), [])
            elif current:
                current[2].append(line)


def parse(path, layout='auto', encoding='utf-8-sig'):
    path = Path(path)
    if path.suffix.lower() not in FORMATS or path.stat().st_size > 16*1024*1024:
        raise ValueError('请使用 16 MB 以内的 SRT、ASS 或 VTT 字幕')
    buf = path.read_bytes()
    if buf.startswith((b'\xff\xfe', b'\xfe\xff')):
        encoding = 'utf-16'
    try:
        text = buf.decode(encoding)
    except UnicodeError:
        raise ValueError('无法解码，请在导入窗口切换字幕编码') from None
    groups = {}
    for a, b, lines in cues(text, path.suffix.lower() == '.ass'):
        parts = [t for t in map(clean, lines) if t]
        if parts and 0 <= a < b < 1e9:
            block = groups.setdefault((a, b), [])
            block.extend(t for t in parts if t not in block)
    rows = []
    for (a, b), parts in sorted(groups.items()):
        japanese, chinese = parts, []
        if layout == 'zh':
            japanese, chinese = [], parts
        elif layout == 'auto':
            if any(KANA.search(p) for p in parts):
                japanese = [p for p in parts if KANA.search(p)]
                chinese = [p for p in parts if not KANA.search(p)]
        elif len(parts) > 1:
            if layout == 'ja-zh':
                japanese, chinese = parts[:1], parts[1:]
            elif layout == 'zh-ja':
                chinese, japanese = parts[:1], parts[1:]
        rows.append([a, b, ' '.join(japanese), False, ' '.join(chinese)])
    if not rows:
        raise ValueError('没有找到带起止时间的有效字幕')
    return rows


def original(lines, hints):
    return [[a, b, text, bool(flag), zh, str(a)+'|'+text]
            for (a, b, text, flag), zh in zip(lines, hints, strict=True)]


def new_key():
    return '351:' + uuid.uuid4().hex


def attach(rows, subtitles):
    if subtitles[0][2]:
        keys = {(r[0], r[2]): r[5] for r in rows}
        return [r + [keys.get((r[0], r[2]), new_key())] for r in subtitles]
    # Assign each Chinese cue to its best overlap. Keep unmatched translations intact.
    matches = {}
    start = 0
    for a, b, _, _, zh in subtitles:
        while start < len(rows) and rows[start][1] < a-.35:
            start += 1
        best, score = None, -.35
        for i in range(start, len(rows)):
            x, y = rows[i][:2]
            if x > b+.35:
                break
            overlap = min(b, y)-max(a, x)
            if overlap > score:
                best, score = i, overlap
        if best is not None:
            matches.setdefault(best, []).append(zh)
    if not matches:
        raise ValueError('中文字幕与本期时间轴没有交集')
    return [r[:4]+[' / '.join(dict.fromkeys(matches[i])), r[5]] if i in matches else r[:]
            for i, r in enumerate(rows)]


def validate(data):
    undo = data.get('undo', [])
    if not isinstance(undo, list) or len(undo) > 12:
        raise ValueError('时间轴历史无效')
    for rows in [data.get('rows'), data.get('original'), *undo]:
        if not isinstance(rows, list) or not rows:
            raise ValueError('时间轴为空')
        prev = 0
        for r in rows:
            if not (isinstance(r, list) and len(r) == 6
                    and all(type(x) in (int, float) for x in r[:2])
                    and prev <= r[0] < r[1] < 1e9 and type(r[3]) is bool
                    and all(isinstance(r[i], str) for i in (2, 4, 5)) and r[5]):
                raise ValueError('请检查字幕顺序和起止时间')
            prev = r[0]


def revision(data, current, action, rows=None):
    undo = data.get('undo', [])[:]
    first = data.get('original', current)
    if action == 'undo':
        if not undo:
            raise ValueError('没有可撤销的时间轴操作')
        rows = undo.pop()
    else:
        if action == 'reset':
            rows = first
        if current == rows:
            return data
        undo.append(current)
    result = dict(original=first, rows=rows, undo=undo[-12:])
    validate(result)
    return result


def edit_rows(rows, i, action, texts, zh, times=None, split=None):
    result = [r[:] for r in rows]
    a, b = rows[i][:2]
    if action == 'merge' and i+1 < len(rows):
        result[i:i+2] = [[a, max(b, rows[i+1][1]), ''.join(texts[i:i+2]), False,
                          ' / '.join(dict.fromkeys(filter(None, zh[i:i+2]))), new_key()]]
    elif action == 'delete' and len(rows) > 1:
        result.pop(i)
    elif action == 'split':
        left, right, mid = split
        if not left.strip() or not right.strip() or not a < mid < b:
            raise ValueError('请将光标放在句中，并选择句内时间')
        result[i:i+1] = [[a, mid, left.strip(), False, zh[i], new_key()],
                         [mid, b, right.strip(), False, '', new_key()]]
    elif action == 'time':
        result[i][:2] = times
    else:
        raise ValueError('当前句无法执行此操作')
    return result
