"""Local example search. Never persist search terms, tokenized transcripts or audio clips."""
from contextlib import closing
from dataclasses import dataclass, field
from functools import lru_cache
import io
import sqlite3
import wave

from courses import read
from knowledge430 import CHANGED, Index, lines, norm, owner, source
import knowledge431 as notes
from knowledge432 import parse as parse_contraction
from knowledge433 import Catalog
from language import RULES, patterns
import sentences

SCOPES = ('全部内容', '日语台词', '中文字幕', '语法表达', '声优、角色与歌曲', '我的收藏',
          '生词', '语法', '表达', '台词', notes.SINGLE, notes.PASSAGE, notes.MEMO)
STATES = {
    '已收藏': '#ffedaf', '学习中': '#d8eaff', '待加强': '#ffdbde', '已掌握': '#cdf2de'
}


def read_db(path):
    db = sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True, timeout=1)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA trusted_schema=OFF')
    return closing(db)


def word_key(word, base, pos):
    return norm(word if pos in ('语块', '语法', '表达') else base or word)


def learning_state(days, due):
    if days:
        return '已掌握' if days >= 8 else '学习中'
    return '待加强' if due else '已收藏'


def vocabulary(path):
    result = {}
    if not path.is_file():
        return result
    with read_db(path) as db:
        for word, base, pos, days, due in db.execute(
                "SELECT word,base,pos,days,due FROM cards WHERE word<>''"):
            state = learning_state(days, due)
            key = word_key(word, base, pos)
            if not key:
                continue
            # Multiple examples of the same word keep independent review intervals.
            order = ('已掌握', '学习中', '已收藏', '待加强')
            if key not in result or order.index(state) > order.index(result[key]):
                result[key] = state
    return result


def highlights(words, normalized, saved):
    """Match complete token sequences so a short noun won't tint unrelated compounds."""
    marked = {}
    if not saved:
        return marked
    longest = min(120, max(map(len, saved)))
    for i, (surface, _, base, *_) in enumerate(words):
        state = saved.get(norm(base)) or saved.get(norm(normalized[i]))
        if state:
            marked.setdefault(i, state)
        phrase = ''
        for j in range(i, len(words)):
            phrase += norm(words[j][0])
            if len(phrase) > longest:
                break
            if phrase in saved:
                for k in range(i, j+1):
                    marked.setdefault(k, saved[phrase])
    return marked


@dataclass
class Hit:
    entry: dict
    index: int
    start: float
    end: float
    text: str
    zh: str
    kind: str
    match: str
    before: str = ''
    after: str = ''
    extra: str = ''
    card: int = 0
    sound: bool = True
    note: str = ''
    category: str = '台词'
    key: str = ''
    identity: tuple = field(default=(), repr=False)
    rows: tuple[int, ...] = ()
    anchor: tuple[tuple[str, str], ...] = ()
    depth: str = ''
    relation: str = ''
    reason: str = ''


def grammar_key(s):
    return norm(s).strip('〜~… ')


def surface(raw, normalized, needle, query):
    """Keep the original spelling for a normalized kana or width match."""
    if query in raw:
        return query
    start = normalized.find(needle)
    part = raw.strip()[start:start+len(needle)]
    return part if norm(part) == needle else query


class Matcher:
    def __init__(self, query, forms, scope, terms, *, entity=None):
        self.scope = scope
        self.query = query.strip()
        self.needle = norm(query)
        self.bases = set()
        self.aliases = None
        self.names_only = entity is not None or scope == 4
        self.grammar = set()
        self.analyzer = None
        expanded = forms and scope not in (2, 3, 4, 7)
        self.contraction = None
        if (scope == 4 or scope == 0 and expanded) and len(self.needle) >= 2 and terms:
            catalog = terms if isinstance(terms, Catalog) else Catalog(terms)
            self.aliases = catalog.lookup(query, entity)
            if self.names_only and self.aliases:
                # A selected name must constrain every source before the result limit.
                return
        self.contraction = parse_contraction(query) if expanded else None
        if self.contraction:
            self.needle = self.contraction.needle
            self.query = self.query.lstrip('～~〜').strip()
        if scope in (3, 7) or scope == 0 and expanded and not self.contraction:
            key = grammar_key(query)
            for _, title, hint, _ in RULES:
                if ((scope == 7 and not self.needle)
                        or key and (key in [grammar_key(t) for t in title.split('／')]
                                    or scope in (3, 7) and (key in norm(hint) or key in norm(title)))):
                    self.grammar.add(title)
        forms = forms and scope not in (2, 3, 4) and self.needle
        if self.grammar or forms:
            try:
                from sudachipy import Dictionary
                from sudachipy.errors import SudachiError
            except ImportError:
                self.grammar.clear()
                return
            try:
                self.analyzer = Dictionary().tokenizer()
            except (ImportError, OSError, RuntimeError, ValueError, SudachiError):
                self.grammar.clear()
                return
            if forms and not self.contraction:
                parts = self._parts(self.query)
                if parts and all(p.part_of_speech()[0] in ('助動詞', '助詞')
                                 or p.dictionary_form() in ('いる', 'ない', 'しまう') for p in parts[1:]):
                    first = parts[0]
                    if first.part_of_speech()[0] in ('動詞', '形容詞', '形状詞', '名詞'):
                        self.bases = {norm(first.dictionary_form()), norm(first.normalized_form())} - {'', '*'}

    def match(self, jp, zh, normalized=None):
        if self.aliases:
            result = self.aliases.match(jp, zh)
            if result or self.names_only:
                return result
        return self.ordinary(jp, zh, normalized)

    def ordinary(self, jp, zh, normalized=None):
        text, chinese = normalized or (norm(jp), norm(zh))
        if not self.needle:
            return None
        if self.scope != 2 and self.needle in text and not (self.scope == 3 and self.grammar):
            return '日语', surface(jp, text, self.needle, self.query), ''
        if self.scope not in (1, 3) and self.needle in chinese:
            return '中文', surface(zh, chinese, self.needle, self.query), ''
        if self.contraction:
            # Do not broaden a specific auxiliary query to every use of the verb.
            if self.analyzer:
                return self.contraction.match(jp, self._parts(jp))
            return None
        if self.grammar or self.bases:
            tokens = self.tokens(jp)
            if self.grammar and (rule := self.rule(tokens)):
                return rule
            if self.bases:
                for spelling, lemma, base, _ in tokens:
                    if norm(base) in self.bases or norm(lemma) in self.bases:
                        return '词形', spelling, '原形  '+base
        return None

    def record(self, jp, zh, fields, kind):
        if self.aliases:
            result = self.aliases.match(jp, '\n'.join((zh, *fields)))
            if result or self.names_only:
                return result
        if not self.needle or any(self.needle in norm(x) for x in fields):
            return kind, self.query, ''
        return self.ordinary(jp, zh)

    def evidence(self, kind, term, extra=''):
        if not self.needle:
            return {}
        if self.aliases and kind in ('日语', '中文', '人名', '歌曲'):
            label = '原文命中' if kind in ('日语', '中文') else '别名关联'
            return dict(relation=label, reason=extra)
        label = {'词形': '词形关联', '口语': '口语关联', '语法': '语法关联'}.get(kind)
        if not label or self.needle in norm(term):
            return dict(relation='原文命中')
        return dict(relation=label, reason=extra)

    def rule(self, tokens):
        for _, _, part, title, hint, _ in patterns(tokens):
            if title in self.grammar:
                return '语法', part, title+'  ·  '+hint

    def _parts(self, text):
        from sudachipy.errors import SudachiError
        try:
            return list(self.analyzer.tokenize(text))
        except (ValueError, SudachiError):
            return []  # Oversized inputs can still match as literal text.

    def tokens(self, jp):
        cats = {'動詞':'动词', '形容詞':'形容词', '助動詞':'助动词', '形状詞':'形容动词'}
        return [(w.surface(), w.normalized_form(), w.dictionary_form(),
                 cats.get(w.part_of_speech()[0], '')) for w in self._parts(jp) if w.surface().strip()]


_FIELDS = 'id,lesson,a,b,line,zh,word,kana,base,pos,meaning,note,length(sound) AS size,source'


def cards(path, *, memos=None):
    if path and path.is_file():
        with read_db(path) as db:
            if memos is not None:
                db.execute('BEGIN')
                memos.update(notes.memos(db))
            return db.execute(f'SELECT {_FIELDS} FROM cards ORDER BY id DESC').fetchall()
    return []


def _category(card):
    if not card['word']:
        return '收藏句子'
    if card['pos'] == '语法':
        return '语法'
    return '表达' if card['pos'] in ('表达', '语块') else '生词'


def _transcripts(entries, track, matcher, stop):
    seen = set()
    scope = matcher.scope
    if scope == 7 and not matcher.grammar:
        return
    literal = not (matcher.bases or matcher.aliases or matcher.grammar)
    for lesson, entry in entries.items():
        if stop.is_set():
            return
        data = track(lesson)
        if not data:
            continue
        rows = data.rows
        candidates = (matcher.contraction.candidates(data)
                      if matcher.contraction and matcher.analyzer and not matcher.aliases
                      else data.candidates(matcher.needle if literal else ''))
        for i in candidates:
            if stop.is_set():
                return
            a, b, jp, zh, note, key = rows[i]
            if scope == 7:
                match = matcher.rule(matcher.tokens(jp))
            elif not matcher.needle:
                match = ('日语', '', '')
            else:
                match = matcher.match(jp, zh, data.normalized[i])
            if not match:
                continue
            matches = [match]
            if scope == 0 and matcher.grammar and match[0] != '语法':
                if rule := matcher.rule(matcher.tokens(jp)):
                    matches.append(rule)
            for kind, term, extra in matches:
                category = '语法' if kind == '语法' else '台词'
                duplicate = entry['program_id'], round(a, 1), data.normalized[i][0], category
                if duplicate in seen:
                    continue
                seen.add(duplicate)
                yield Hit(entry, i, a, b, jp, zh, kind, term,
                          rows[i-1][2] if i else '', rows[i+1][2] if i+1 < len(rows) else '',
                          extra, note=note, category=category, key=key, identity=(data.stamp,),
                          **matcher.evidence(kind, term, extra))


def _explanations(category, entries, track, notebook, positions, matcher, stop):
    for lesson, entry in entries.items():
        if stop.is_set():
            return
        for key, record in notebook(lesson).items():
            if stop.is_set():
                return
            for item in notes.explanations(key, record, category):
                if stop.is_set():
                    return
                data = track(lesson)
                rows = positions(lesson).locate(item.anchor) if key == item.anchor[0][0] else ()
                i = rows[0] if rows else -1
                jp = notes.original(item.anchor)
                zh = data.rows[i][3] if rows and category == notes.SINGLE else item.translation
                matched = matcher.record(jp, zh, (item.note,), '讲解')
                if not matched:
                    continue
                kind, term, reason = matched
                a, b = (data.rows[i][0], data.rows[rows[-1]][1]) if rows else (0, 0)
                version = ''
                if category == notes.SINGLE:
                    version = '当前' if item.active and rows else '历史'
                extra = '  ·  '.join(filter(None, (version, item.depth, item.at)))
                yield Hit(entry, i, a, b, jp, zh, kind, term, extra=extra, sound=bool(rows),
                          category=category, key=key, rows=rows, anchor=item.anchor,
                          note=item.note, depth=item.depth, identity=(data.stamp, item),
                          **matcher.evidence(kind, term, reason))


def _saved(records, entries, track, matcher, stop, database, positions, memos=None):
    for card in records:
        if stop.is_set():
            return
        lesson = card['lesson']
        a, b, jp, zh = card['a'], card['b'], card['line'], card['zh'] or ''
        fields = [card[k] or '' for k in ('word', 'kana', 'base', 'meaning', 'note')]
        if memos is not None:
            fields[-1] = memos[card['id']][1]
        if not (isinstance(a, (int, float)) and isinstance(b, (int, float)) and 0 <= a <= b < 1e9
                and isinstance(card['id'], int) and card['id'] > 0
                and all(isinstance(x, str) for x in (jp, zh, *fields))):
            continue
        matched = matcher.record(jp, zh, fields, '收藏')
        if not matched:
            continue
        kind, term, reason = matched
        evidence = matcher.evidence(kind, term, reason)
        entry = entries.get(lesson)
        data = track(lesson) if entry else None
        i = data.locations.get((a, b, jp), -1) if data else -1
        if not entry:
            entry = dict(display_title='手动讲解' if lesson == 'manual' else '收藏存档', program_id=0)
        if memos is not None:
            raw, memo = memos[card['id']]
            anchor = notes.memo_anchor(raw, data, a, b, jp)
            rows = positions(lesson).locate(anchor) if data and notes.original(anchor) == jp else ()
            i = rows[0] if rows else -1
            if rows:
                a, b = data.rows[i][0], data.rows[rows[-1]][1]
            yield Hit(entry, i, a, b, jp, zh, '笔记', term, card=card['id'],
                      sound=bool(card['size']), note=memo, category=notes.MEMO,
                      key=anchor[0][0] if anchor else '', rows=rows, anchor=anchor,
                      identity=(data.stamp if rows else None, database, tuple(card), (raw, memo)), **evidence)
            continue
        yield Hit(entry, i, a, b, jp, zh, '收藏', term,
                  extra='  ·  '.join(dict.fromkeys(x for x in fields[:4] if x)),
                  card=card['id'], sound=bool(card['size']), note=fields[-1],
                  category=_category(card), key=data.rows[i][5] if i >= 0 else '',
                  identity=(data.stamp if i >= 0 else None, database, tuple(card)), **evidence)


def search(groups, query, forms, stop, scope=0, terms=(), db_path=None, limit=300, restricted=False,
           *, index=None, warnings=None, entity=None):
    """Apply the program filter to every source, then interleave distinct kinds of results."""
    if stop.is_set() or limit <= 0 or not norm(query) and scope < 5:
        return
    if db_path:
        index = index or Index(db_path.parent)
        if db_path.parent != index.home:
            return
    entries = {}
    for g, group in enumerate(groups, 1):
        for entry in group.get('variants') or [group]:
            folder = entry['folder']
            index = index or Index(folder.parent.parent)
            if folder.parent == index.home / 'lessons':
                entries[folder.name] = dict(entry, display_title=group['title'], program_id=g)

    @lru_cache(maxsize=128)
    def track(lesson):
        return index.track(entries[lesson], stop)

    @lru_cache(maxsize=128)
    def positions(lesson):
        return notes.Positions(track(lesson).rows)

    @lru_cache(maxsize=128)
    def notebook(lesson):
        entry = entries[lesson]
        try:
            if (entry['folder'] / 'notebook35.json').is_file() and (data := track(lesson)):
                if source(entry) == data.stamp:
                    return data.book
        except (OSError, ValueError, RecursionError):
            pass
        return {}

    matcher = Matcher(query, forms, scope, terms, entity=entity)
    if entity is not None and not matcher.aliases:
        return
    streams = []
    if scope in (0, 1, 2, 3, 4, 7, 9):
        streams.append(_transcripts(entries, track, matcher, stop))
    if scope in (0, 5, 6, 7, 8, 12) and db_path:
        memos = {} if scope in (0, 12) else None
        try:
            database = owner(db_path) if db_path.is_file() else None
            records = cards(db_path, memos=memos) if database else []
            if database and database != owner(db_path):
                raise ValueError(CHANGED)
        except (sqlite3.Error, OSError, ValueError):
            if warnings is not None:
                warnings.append('收藏暂时无法读取')
            records = []
        buckets = {}
        for card in records:
            if stop.is_set():
                return
            if restricted and card['lesson'] not in entries:
                continue
            category = _category(card)
            if memos and category == '收藏句子' and card['id'] in memos:
                buckets.setdefault(notes.MEMO, []).append(card)
            if scope >= 6 and category != SCOPES[scope]:
                continue
            buckets.setdefault(category if scope == 0 else '', []).append(card)
        for category, records in buckets.items():
            streams.append(_saved(records, entries, track, matcher, stop, database, positions,
                                  memos if category == notes.MEMO else None))
    for kind in (10, 11):
        if scope in (0, kind):
            streams.append(_explanations(SCOPES[kind], entries, track, notebook, positions, matcher, stop))

    while streams and not stop.is_set():
        for stream in streams.copy():
            hit = next(stream, None)
            if hit is None:
                streams.remove(stream)
                continue
            if stop.is_set():
                return
            yield hit
            limit -= 1
            if not limit:
                return


def validate(hit, path, *, location=False, sound=False):
    """A moved or edited lesson can still have an independent, playable saved copy."""
    if hit.card:
        if owner(path) != hit.identity[1]:
            raise ValueError(CHANGED)
        columns = _FIELDS + (',sound' if sound else '')
        with read_db(path) as db:
            if hit.category == notes.MEMO:
                db.execute('BEGIN')
                if sentences.details(db, hit.card)[:2] != hit.identity[3]:
                    raise ValueError(CHANGED)
            row = db.execute(f'SELECT {columns} FROM cards WHERE id=?', (hit.card,)).fetchone()
        if not row or (row[:-1] if sound else tuple(row)) != hit.identity[2] or owner(path) != hit.identity[1]:
            raise ValueError(CHANGED)
        if not location:
            return row['sound'] if sound else None
    if (hit.index < 0 or path and path.parent != hit.entry['folder'].parent.parent
            or source(hit.entry) != hit.identity[0]
            or read(hit.entry['folder'] / 'course35.json', {}).get('ocr') != hit.entry.get('ocr')):
        raise ValueError(CHANGED)
    rows = lines(hit.entry, with_keys=True)
    if hit.category in SCOPES[10:]:
        notes.validate(hit, rows)
        return
    if hit.index >= len(rows):
        raise ValueError(CHANGED)
    a, b, jp, _, _, key = rows[hit.index]
    if (a, b, jp, key) != (hit.start, hit.end, hit.text, hit.key):
        raise ValueError(CHANGED)


def clip(hit, path, preview=True):
    sound = validate(hit, path, sound=True)
    if hit.card:
        from review354 import has_audio
        if not has_audio({'sound': sound}):
            raise ValueError('这份收藏没有可用的音频')
        return sound
    with wave.open(str(hit.entry['folder']/'audio.wav'), 'rb') as src:
        rate = src.getframerate()
        start = int(max(0, hit.start-.18)*rate)
        if start >= src.getnframes():
            raise ValueError('例句已超出音轨范围，请检查字幕偏移')
        src.setpos(start)
        buf = io.BytesIO()
        with wave.open(buf, 'wb') as output:
            output.setparams(src.getparams())
            size = int((hit.end+.16)*rate)-start
            output.writeframes(src.readframes(min(size, rate*120) if preview else size))
        return buf.getvalue()
