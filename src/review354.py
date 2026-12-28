"""Per-example scheduling and local review history for existing collection databases."""
from random import shuffle
import io
import re
import sentences
import sqlite3
import struct
import wave
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from functools import lru_cache
from typing import TYPE_CHECKING, NamedTuple
from examples352 import norm, word_key

if TYPE_CHECKING:
    from rounds413 import Round

GRADES = ('忘记了', '有点难', '记住了', '很简单')
FILTERS = ('全部收藏', '生词本', '收藏句子', '今日复习', '待加强', '已掌握', '学习', '难句本')
STUDY = FILTERS.index('学习')
HARD = FILTERS.index('难句本')
QUESTION_TYPES = ('默认练习', '日译中', '中译日', '读音', '听音辨义', '挖空', '混合练习')
LISTENING, CLOZE, MIXED = 4, 5, 6
_HAN = re.compile(r'[\u3400-\u4dbf\u4e00-\u9fff]')
_KANA = re.compile(r'[\u3041-\u30ff\u31f0-\u31ff]')


# Expanding practice intervals, measured from the latest answer.
STEPS = (1, 2, 4, 7, 15, 30, 60, 90)
RETRY = 10*60
HARD_RETRY = 30*60


class Question(NamedTuple):
    """Front only. Kind 0 delegates to the original word/sentence/audio prompt."""
    kind: int
    prompt: str
    hint: str


def _field(card, key):
    try:
        value = card[key]
    except (KeyError, IndexError, TypeError):
        return ''
    return value.strip() if isinstance(value, str) else ''


def _letters(text):
    # Compare width/kana variants even when the answer is split by spaces or punctuation.
    return ''.join(c for c in norm(text) if c.isalnum())


def has_audio(card):
    """Check only the current card's in-memory PCM archive, never a source path."""
    try:
        blob = card['sound']
    except (KeyError, IndexError, TypeError):
        return False
    if (not isinstance(blob, (bytes, bytearray)) or len(blob) < 44
            or int.from_bytes(blob[4:8], 'little') + 8 != len(blob)):
        return False
    try:
        with io.BytesIO(blob) as stream, wave.open(stream, 'rb') as clip:
            count = clip.getnframes()
            width = clip.getsampwidth() * clip.getnchannels()
            if (not count or not 0 < clip.getframerate() <= 384000
                    or count * width > len(blob) - stream.tell()):
                return False
            clip.setpos(count - 1)
            return len(clip.readframes(1)) == width
    except (EOFError, OSError, RuntimeError, ValueError, struct.error, wave.Error):
        return False


def listening_answer(card):
    # Archived sound is a sentence clip, even when the bookmark targets just one word.
    word, line = _field(card, 'word'), _field(card, 'line')
    fields = ('zh', 'meaning') if word and line.rstrip('。！？!?').strip() == word else ('zh',)
    for field in fields:
        text = _field(card, field)
        key = _letters(text)
        if (_HAN.search(key) and not _KANA.search(key) and key != _letters(line)
                and key not in ('待核对', '未翻译', '暂无中文释义', '暂无中文字幕', '等待讲解')):
            return text
    return ''


def question(card, kind=0, tokenizer=None) -> Question:
    """Use only the saved pair of fields. Never substitute a sentence for a missing word gloss."""
    if type(kind) is not int or kind not in range(len(QUESTION_TYPES)):
        return Question(0, '', '未知题型')
    if not kind:
        return Question(0, '', '')
    if kind == MIXED:
        # The UI selects and holds a kind for each card. Keep direct calls deterministic.
        kinds = available_kinds(card, tokenizer)
        return question(card, kinds[0], tokenizer) if kinds else Question(0, '', '本卡暂无适用题型')
    if kind == LISTENING:
        if not has_audio(card):
            return Question(0, '', '缺少可播放的收藏录音')
        if not listening_answer(card):
            return Question(0, '', '缺少整句中文意思')
        return Question(LISTENING, '听一句原声', '按空格播放或暂停，回想整句意思')
    if kind == CLOZE:
        prompt = _cloze(card, tokenizer)
        if not prompt:
            return Question(0, '', '无法在原句中可靠挖空')
        return Question(CLOZE, prompt, '回想空白处的词形')
    word = _field(card, 'word')
    if kind == 3:
        kana = norm(_field(card, 'kana'))
        surface = norm(word)
        if (not _HAN.search(surface) or not re.fullmatch(r'[々ぁ-ゖー]*', _HAN.sub('', surface))
                or not re.fullmatch(r'[ぁ-ゖ][ぁ-ゖー]*', kana) or kana in surface):
            return Question(0, '', '缺少可靠读音或词面已含答案')
        return Question(3, word, '试着读出这个词')

    japanese = word or _field(card, 'line')
    chinese = _field(card, 'meaning' if word else 'zh')
    jp, zh = _letters(japanese), _letters(chinese)
    if not (_HAN.search(jp) or _KANA.search(jp)):
        return Question(0, '', '缺少日语原文')
    if not _HAN.search(zh) or zh in ('待核对', '未翻译', '暂无中文释义', '等待讲解'):
        return Question(0, '', '缺少中文释义' if word else '缺少中文字幕')
    if kind == 1:
        if zh in jp:
            return Question(0, '', '原文已含中文答案')
        return Question(1, japanese, '回想中文意思')

    base = _letters(_field(card, 'base')) if word else ''
    if _KANA.search(zh) or jp in zh or (base and base in zh):
        return Question(0, '', '中文提示含日语或答案')
    return Question(2, chinese, '回想收藏时的词形' if word else '回想日语原句')


def available(card, kind, tokenizer=None):
    if type(kind) is int and kind == 0:
        return bool(_field(card, 'word') or _field(card, 'line'))
    if type(kind) is int and kind == MIXED:
        return bool(available_kinds(card, tokenizer))
    return type(kind) is int and question(card, kind, tokenizer).kind == kind


def available_kinds(card, tokenizer=None):
    return tuple(k for k in range(1, MIXED) if available(card, k, tokenizer))


def study_order(rows, now, previous):
    """Keep the current question stable when more cards become due."""
    due = {r['id'] for r in rows if r['due'] <= now}
    remaining = [card for card in previous if card in due]
    added = list(due.difference(remaining))
    if not added:
        return remaining
    if not remaining:
        shuffle(added)
        return added
    tail = remaining[1:] + added
    shuffle(tail)
    return remaining[:1] + tail


def schedule(days, grade):
    """Words and sentences share the same expanding intervals."""
    if grade not in range(4):
        raise ValueError('未知复习评价')
    if grade == 0:
        return 0, RETRY
    old = max(0, days)
    if grade == 1:
        if not old:
            return 0, HARD_RETRY
        index = max(0, bisect_left(STEPS,old)-1)
    else:
        # Legacy intervals need not be exact members of the new sequence.
        index = bisect_right(STEPS,old) + (grade == 3)
    interval = STEPS[min(index,len(STEPS)-1)]
    return interval, interval*86400


def delay_text(days, seconds):
    return f'{days} 天' if days else f'{seconds//60} 分钟'


def when(due, now):
    if due <= now:
        return '现在可复习'
    return datetime.fromtimestamp(due).strftime('%m 月 %d 日  %H:%M')


def log_exists(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='reviews354'").fetchone()


def hard_cards(db):
    result = sentences.manual(db)
    if log_exists(db):
        result.update(card for card, in db.execute(
            "SELECT id FROM cards WHERE word='' AND (SELECT grade FROM reviews354 "
            "WHERE card=cards.id ORDER BY at DESC,rowid DESC LIMIT 1) IN (0,1)"))
    return result


@dataclass
class _Receipt:
    """One in-memory undo step. Never hold a card's text, media or personal notes."""
    db: sqlite3.Connection
    version: int
    changes: int
    revision: int
    saved: 'Round'
    round_state: 'Round | None'
    entry: tuple
    old_due: int
    new_due: int
    drill: str | None

    @property
    def card(self):
        return self.entry[1]


def _version(db):
    return db.execute('PRAGMA data_version').fetchone()[0]


def can_undo(db, receipt):
    """Other writers advance data_version. This connection advances total_changes."""
    try:
        return (receipt is not None and receipt.db is db and receipt.changes == db.total_changes
                and receipt.version == _version(db))
    except sqlite3.Error:
        return False


def grade_card(db, card_id, grade, now, *, round_state=None):
    return grade_with_undo(db, card_id, grade, now, round_state=round_state)[0]


def grade_with_undo(db, card_id, grade, now, *, round_state=None):
    import rounds413
    with db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT days,due FROM cards WHERE id=?', (card_id,)).fetchone()
        if row is None or round_state is not None and row[1] > now:
            raise ValueError('收藏已变更，请刷新')
        saved, revision = rounds413.on_grade(db, card_id, round_state)
        days, delay = schedule(row[0], grade)
        due = now+delay
        if days:
            target = date.fromtimestamp(now)+timedelta(days=days)
            due = int(datetime.combine(target,datetime.min.time()).timestamp())
        db.execute("""CREATE TABLE IF NOT EXISTS reviews354(
            card INTEGER, at INTEGER NOT NULL, grade INTEGER NOT NULL,
            previous INTEGER NOT NULL, days INTEGER NOT NULL)""")
        db.execute('CREATE INDEX IF NOT EXISTS history354 ON reviews354(card,at)')
        entry = (card_id, now, grade, row[0], days)
        log = db.execute('INSERT INTO reviews354 VALUES(?,?,?,?,?)', entry)
        drill = None
        if sentences.details(db,card_id)[2]:
            day = date.fromtimestamp(now).isoformat()
            if db.execute('INSERT OR IGNORE INTO drills361 VALUES(?,?)', (card_id, day)).rowcount:
                drill = day
        card = db.execute('UPDATE cards SET days=?,due=? WHERE id=?', (days, due, card_id))
        if log.rowcount != 1 or card.rowcount != 1:
            raise ValueError('无法保存复习进度')
        receipt = _Receipt(db, _version(db), db.total_changes, revision, saved, round_state,
                           (log.lastrowid, *entry), row[1], due, drill)
    return delay_text(days, delay), receipt


def undo_grade(db, receipt):
    """Revert exactly one insertion, even for two identical answers in the same second."""
    import rounds413
    stale = '复习进度已变化，无法撤销本次评分'
    if not can_undo(db, receipt) or db.in_transaction:
        raise ValueError(stale)
    with db:
        db.execute('BEGIN IMMEDIATE')
        if not can_undo(db, receipt):
            raise ValueError(stale)
        latest = db.execute("""SELECT rowid,card,at,grade,previous,days FROM reviews354
                               ORDER BY rowid DESC LIMIT 1""").fetchone()
        if latest is None or tuple(latest) != receipt.entry:
            raise ValueError(stale)
        rowid, card, _, _, previous, days = latest
        changed = db.execute("""UPDATE cards SET days=?,due=? WHERE id=? AND days=? AND due=?""",
                             (previous, receipt.old_due, card, days, receipt.new_due))
        if changed.rowcount != 1:
            raise ValueError(stale)
        if db.execute('DELETE FROM reviews354 WHERE rowid=?', (rowid,)).rowcount != 1:
            raise ValueError(stale)
        if receipt.drill is not None:
            drill = db.execute('DELETE FROM drills361 WHERE card=? AND day=?', (card, receipt.drill))
            if drill.rowcount != 1:
                raise ValueError(stale)
        rounds413.restore_grade(db, receipt.saved, receipt.revision)


def remove_card(db, card_id):
    import rounds413
    with db:
        if log_exists(db):
            # Keep anonymous activity counts. A reused SQLite id must not inherit old reviews.
            db.execute('UPDATE reviews354 SET card=NULL WHERE card=?', (card_id,))
        if sentences.exists(db):
            db.execute('DELETE FROM ranges361 WHERE card=?',(card_id,))
            db.execute('DELETE FROM drills361 WHERE card=?',(card_id,))
        db.execute('DELETE FROM cards WHERE id=?', (card_id,))
        rounds413.on_remove(db, card_id)


def history(db, card_id):
    if not log_exists(db):
        return []
    return db.execute('SELECT at,grade,days FROM reviews354 WHERE card=? ORDER BY at DESC,rowid DESC LIMIT 5',
                      (card_id,)).fetchall()


def stats(db, today=None):
    today = today or date.today()
    counts = {}
    if log_exists(db):
        for day, count in db.execute("""SELECT date(at,'unixepoch','localtime'),count(*)
                FROM reviews354 GROUP BY 1"""):
            counts[date.fromisoformat(day)] = count
    week = [counts.get(today-timedelta(days=i), 0) for i in range(6,-1,-1)]
    streak = 0
    while today-timedelta(days=streak) in counts:
        streak += 1
    return week, streak, sum(counts.values())


def entries(db):
    # Avoid loading audio blobs or long explanations into the list.
    return db.execute("""SELECT id,lesson,source,a,line,zh,word,kana,base,pos,meaning,days,due
        FROM cards ORDER BY due,id DESC""").fetchall()


def key(card):
    return word_key(card['word'], card['base'], card['pos']) if card['word'] else ''


@lru_cache(maxsize=1)
def _dictionary():
    # Cache only the local dictionary, never a transcript or a card.
    import sudachipy
    return sudachipy.Dictionary()


def _predicate_end(parts, index):
    """Include inflections and short て/で auxiliaries, excluding sentence-final particles."""
    end = index + 1
    while end < len(parts):
        part = parts[end]
        if part.part_of_speech()[0] == '助動詞' or part.dictionary_form() == 'ない':
            end += 1
        elif (part.surface() in ('て', 'で') and end + 1 < len(parts)
              and parts[end + 1].dictionary_form() in ('いる', 'ある', 'くれる', 'しまう', 'みる', 'おく', 'くださる')):
            end += 2
        else:
            break
    return end


def _selection(card, tokenizer):
    """Locate one exact saved surface with known token boundaries and matching metadata."""
    try:
        word, line = card['word'], card['line']
    except (KeyError, IndexError, TypeError):
        return None
    if not isinstance(word, str) or not isinstance(line, str) or not 0 < len(word) < 18 or len(line) > 256:
        return None
    start = line.find(word)
    if start < 0 or line.find(word, start + 1) >= 0:
        return None
    try:
        from sudachipy.errors import SudachiError
    except ImportError:
        return None
    try:
        if tokenizer is None:
            tokenizer = _dictionary().tokenizer()
        parts = list(tokenizer.tokenize(line))
    except (ImportError, OSError, RuntimeError, ValueError, SudachiError):
        return None
    selected = [i for i, p in enumerate(parts) if p.begin() < start + len(word) and p.end() > start]
    if not selected:
        return None
    first, last = selected[0], selected[-1]
    head = parts[first]
    if head.begin() != start or parts[last].end() != start + len(word):
        return None
    base = card['base'] if 'base' in card.keys() else ''
    kana = card['kana'] if 'kana' in card.keys() else ''
    label = card['pos'] if 'pos' in card.keys() else ''
    expected = {'名词': '名詞', '代词': '代名詞', '动词': '動詞', '形容词': '形容詞',
                '形容动词词干': '形状詞', '连体词': '連体詞', '副词': '副詞'}
    if label and (not isinstance(label, str) or expected.get(label.split(' · ')[0]) != head.part_of_speech()[0]):
        return None
    if base and base not in (word, head.dictionary_form(), head.normalized_form()):
        return None
    if kana and (not isinstance(kana, str) or norm(kana) != norm(''.join(parts[k].reading_form() for k in selected))):
        return None
    return parts, first, last


_CONTENT = ('名詞', '代名詞', '動詞', '形容詞', '形状詞', '副詞', '連体詞')


def _context(parts):
    for part in parts:
        kind = part.part_of_speech()[0]
        if kind in ('補助記号', '記号') or '\n' in part.surface() or '\r' in part.surface():
            break
        if kind in _CONTENT and not part.is_oov():
            return True
    return False


def _cloze(card, tokenizer):
    selected = _selection(card, tokenizer)
    if not selected:
        return ''
    parts, first, last = selected
    head, line, word = parts[first], card['line'], card['word']
    chosen = parts[first:last + 1]
    end = _predicate_end(parts, first)
    if (head.part_of_speech()[0] not in _CONTENT or last >= end or any(p.is_oov() for p in chosen)
            or not (_context(reversed(parts[:first])) or _context(parts[end:]))
            or not (_HAN.search(word) or _KANA.search(word)) or '＿＿＿' in line):
        return ''
    left, right = line[:head.begin()], line[parts[last].end():]
    if left + word + right != line or ''.join(p.surface() for p in chosen) != word:
        return ''

    # Fold spellings only to reject clues. Always mask the original, unnormalized span.
    def spellings(part):
        return {_letters(t) for t in (part.surface(), part.dictionary_form(),
                                      part.normalized_form(), part.reading_form())} - {''}

    forms = spellings(head) | {_letters(word), _letters(''.join(p.reading_form() for p in chosen))}
    if any(form in side for side in (_letters(left), _letters(right)) for form in forms if form):
        return ''
    if any(forms & spellings(p) for p in parts[:first] + parts[last + 1:]):
        return ''
    return left + '＿＿＿' + right


def collocation(card, tokenizer=None) -> str:
    """Return one short, verbatim phrase anchored to the saved surface, or nothing."""
    selected = _selection(card, tokenizer)
    if not selected:
        return ''
    parts, first, last = selected
    line = card['line']

    # Require two lexical heads, joined directly or by a single case/topic particle.
    pos = [p.part_of_speech() for p in parts]
    nouns = ('名詞', '代名詞')
    predicates = ('動詞', '形容詞', '形状詞')
    found = set()
    for i in range(max(0, first - 2), min(first + 1, len(parts) - 1)):
        j = i + 1
        if (pos[i][0] in nouns and pos[j][0] == '助詞' and j + 1 < len(parts)
                and parts[j].surface() in ('を', 'が', 'に', 'へ', 'で', 'と', 'から', 'まで', 'は', 'も', 'の')):
            link = parts[j].surface()
            j += 1
            if pos[j][0] not in (nouns if link == 'の' else predicates):
                continue
        elif not ((pos[i][0] in ('形容詞', '連体詞') and pos[j][0] in nouns)
                  or ((pos[i][0] == '副詞' or pos[i][0] == '形容詞' and pos[i][-1].startswith('連用形'))
                      and pos[j][0] in predicates)):
            continue
        if first not in (i, j) or first == i and first != last:
            continue
        left = i - 1 if i and pos[i - 1][0] == '接頭辞' else i
        end = _predicate_end(parts, j) if pos[j][0] in predicates else j + 1
        if last >= end or end - j > 6 or pos[end - 1][-1].startswith(('連用形', '未然形', '仮定形')):
            continue
        phrase = line[parts[left].begin():parts[end - 1].end()]
        if (len(phrase) <= 18 and not any(p.is_oov() for p in parts[left:end])
                and phrase == ''.join(p.surface() for p in parts[left:end])):
            found.add(phrase)
    return found.pop() if len(found) == 1 else ''


def groups(rows):
    result = {}
    for row in rows:
        lemma = key(row)
        if lemma:
            result.setdefault(lemma, []).append(row)
    return result


def matches(rows, mode, query, now, words_only=False):
    needle = norm(query)
    seen = set()
    for row in rows:
        if mode == 1 and not row['word'] or mode == 2 and row['word']:
            continue
        if mode == 3 and (row['due'] > now or (words_only and not row['word'])):
            continue
        if mode == 4 and (row['days'] or not row['due']):
            continue
        if mode == 5 and row['days'] < 8:
            continue
        if needle and needle not in norm(' '.join(row[x] or '' for x in (
                'word','kana','base','meaning','line','zh'))):
            continue
        if mode == 1:
            lemma = key(row)
            if lemma in seen:
                continue
            seen.add(lemma)
        yield row
