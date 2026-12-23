"""Local example search. Never persist search terms, tokenized transcripts or audio clips."""
from contextlib import closing
from dataclasses import dataclass
from functools import lru_cache
import io
import sqlite3
import unicodedata
import wave

from courses import content, read
from language import RULES, patterns
from lexicon import hira

SCOPES = ('全部内容', '日语台词', '中文字幕', '语法表达', '声优与角色', '我的收藏')
STATES = {
    '已收藏': '#ffedaf', '学习中': '#d8eaff', '待加强': '#ffdbde', '已掌握': '#cdf2de'
}


def norm(text):
    return hira(unicodedata.normalize('NFKC', text or '').casefold()).strip()


def read_db(path):
    db = sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True, timeout=1)
    db.row_factory = sqlite3.Row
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


def lines(entry):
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
        result.append((start, max(start+.1, b+shift), jp, zh, note))
    return result


def grammar_key(s):
    return norm(s).strip('〜~… ')


class Matcher:
    def __init__(self, query, forms, scope, terms):
        self.scope = scope
        self.query = query.strip()
        self.needle = norm(query)
        self.bases = set()
        self.aliases = []
        self.grammar = set()
        self.analyzer = None
        if scope in (0, 4) and len(self.needle) >= 2:
            for _, kind, name, roman, other in terms:
                if kind not in ('角色', '声优', '用户'):
                    continue
                names = (name, roman, *other.split('|'))
                if any(self.needle == norm(x) for x in names):
                    self.aliases.extend((norm(x), name) for x in names if len(norm(x)) >= 2)
        if scope in (0, 3):
            key = grammar_key(query)
            for _, title, hint, _ in RULES:
                if key and (key in [grammar_key(t) for t in title.split('／')]
                            or (scope == 3 and (key in norm(hint) or key in norm(title)))):
                    self.grammar.add(title)
        if self.grammar or (forms and scope in (0, 1, 5) and self.needle):
            import sudachipy
            self.analyzer = sudachipy.Dictionary().tokenizer()
            if forms and scope in (0, 1, 5):
                parts = list(self.analyzer.tokenize(self.query))
                if parts and all(p.part_of_speech()[0] in ('助動詞', '助詞')
                                 or p.dictionary_form() in ('いる', 'ない', 'しまう') for p in parts[1:]):
                    first = parts[0]
                    if first.part_of_speech()[0] in ('動詞', '形容詞', '形状詞', '名詞'):
                        self.bases = {norm(first.dictionary_form()), norm(first.normalized_form())} - {'', '*'}

    def match(self, jp, zh):
        text, chinese = norm(jp), norm(zh)
        if not self.needle:
            return None
        if self.scope != 2 and self.needle in text and not (self.scope == 3 and self.grammar):
            return '日语', self.query, ''
        if self.scope in (0, 2, 4, 5) and self.needle in chinese:
            return '中文', self.query, ''
        for alias, name in self.aliases:
            if alias in text or alias in chinese:
                return '人名', alias, name
        if self.grammar or self.bases:
            tokens = self.tokens(jp)
            if self.grammar:
                for _, _, part, title, hint, _ in patterns(tokens):
                    if title in self.grammar:
                        return '语法', part, title+'  ·  '+hint
            if self.bases:
                for surface, normalized, base, _ in tokens:
                    if norm(base) in self.bases or norm(normalized) in self.bases:
                        return '词形', surface, '原形  '+base
        return None

    def tokens(self, jp):
        cats = {'動詞':'动词', '形容詞':'形容词', '助動詞':'助动词', '形状詞':'形容动词'}
        return [(w.surface(), w.normalized_form(), w.dictionary_form(),
                 cats.get(w.part_of_speech()[0], '')) for w in self.analyzer.tokenize(jp) if w.surface().strip()]


def cards(path):
    if path and path.is_file():
        with read_db(path) as db:
            return db.execute('SELECT id,lesson,a,b,line,zh,word,kana,base,meaning,note,length(sound) AS size '
                              'FROM cards ORDER BY id DESC').fetchall()
    return []


def search(groups, query, forms, stop, scope=0, terms=(), db_path=None, limit=300, restricted=False):
    """Prefer a program's primary track, keeping unique sentences from its other versions."""
    matcher = Matcher(query, forms, scope, terms)
    if not matcher.needle and scope != 5:
        return
    seen = set()
    count = 0
    by_lesson = {}
    for g, group in enumerate(groups):
        for entry in group.get('variants', [group]):
            by_lesson[entry['folder'].name] = (g, entry, group['title'])

    @lru_cache(maxsize=3)
    def track(lesson):
        return lines(by_lesson[lesson][1])

    if scope != 5:
        for lesson, (g, entry, title) in by_lesson.items():
            if stop.is_set():
                return
            try:
                rows = track(lesson)
            except (OSError, ValueError, TypeError, AttributeError):
                continue
            for i, (a, b, jp, zh, note) in enumerate(rows):
                if stop.is_set():
                    return
                key = (g, round(a, 1), norm(jp))
                if key in seen:
                    continue
                match = matcher.match(jp, zh)
                if not match:
                    continue
                kind, term, extra = match
                seen.add(key)
                yield Hit(dict(entry, display_title=title, program_id=g+1), i, a, b, jp, zh, kind, term,
                          rows[i-1][2] if i else '', rows[i+1][2] if i+1 < len(rows) else '',
                          extra, note=note)
                count += 1
                if count >= limit:
                    return

    if scope not in (0, 5) or stop.is_set():
        return
    for card in cards(db_path):
        if stop.is_set():
            return
        lesson = card['lesson']
        if restricted and lesson not in by_lesson:
            continue
        jp, zh = card['line'], card['zh'] or ''
        fields = [card[k] or '' for k in ('word', 'kana', 'base', 'meaning', 'note')]
        if matcher.needle and not (any(matcher.needle in norm(x) for x in fields) or matcher.match(jp, zh)):
            continue
        g, entry, title = by_lesson.get(lesson, (lesson, {}, '手动讲解' if lesson=='manual' else '收藏存档'))
        a, b = card['a'], card['b']
        if scope == 0 and (g, round(a, 1), norm(jp)) in seen:
            continue
        i = -1
        if entry:
            try:
                i = next((n for n, row in enumerate(track(lesson))
                          if row[2] == jp and abs(row[0]-a) < .15), -1)
            except (OSError, ValueError, TypeError, AttributeError):
                pass
        yield Hit(dict(entry, display_title=title, program_id=g+1 if entry else 0), i, a, b, jp, zh, '收藏', query,
                  extra='  ·  '.join(dict.fromkeys(x for x in fields[:4] if x)),
                  card=card['id'], sound=bool(card['size']), note=fields[-1])
        count += 1
        if count >= limit:
            return


def clip(hit, path, preview=True):
    if hit.card:
        with read_db(path) as db:
            row = db.execute('SELECT sound FROM cards WHERE id=? AND line=? AND a=?',
                             (hit.card, hit.text, hit.start)).fetchone()
        if not row or not row[0]:
            raise ValueError('这份收藏没有可用的音频')
        return row[0]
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
