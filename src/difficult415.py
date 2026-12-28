"""Read-only practice suggestions derived from the current collection."""
import re
from typing import NamedTuple

from examples352 import norm
import review354 as review


class Difficulty(NamedTuple):
    grades: tuple[int, ...]
    low_cards: tuple[int, ...]

    @property
    def card(self):
        return self.low_cards[0]

    @property
    def attempts(self):
        return len(self.grades)

    @property
    def lows(self):
        return sum(grade < 2 for grade in self.grades)


def key(row):
    """Use the same lemma as the vocabulary list, excluding phrases and sentences."""
    if (row['word'] or '').strip() and row['pos'] not in ('语块', '语法', '表达'):
        return review.key(row)
    return ''


def select(db, rows, *, before=None):
    """Group the last five valid ratings by surviving lemma, newest low rating first."""
    if not review.log_exists(db):
        return {}
    words = {row['id']: lemma for row in rows if (lemma := key(row))}
    if not words:
        return {}
    recent, low_cards = {}, {}
    for card, grade in db.execute("""
            SELECT card,grade FROM reviews354
            WHERE card IS NOT NULL AND grade IN (0,1,2,3) AND typeof(grade)='integer'
              AND typeof(at) IN ('integer','real') AND at>=0 AND (:before IS NULL OR at < :before)
            ORDER BY at DESC,rowid DESC""", {'before': before}):
        lemma = words.get(card)
        if not lemma:
            continue
        grades = recent.setdefault(lemma, [])
        if len(grades) == 5:
            continue
        grades.append(grade)
        if grade < 2:
            low_cards.setdefault(lemma, {})[card] = None
    result = {}
    for lemma, cards in low_cards.items():
        item = Difficulty(tuple(recent[lemma]), tuple(cards))
        if item.lows >= 2 and min(item.grades[:2]) < 2:
            result[lemma] = item
    return result


class Detail(NamedTuple):
    other: object | None
    reason: str
    hint: str
    phrase: str


_HAN = re.compile(r'[\u3400-\u4dbf\u4e00-\u9fff]')
_SURFACE = re.compile(r'[ぁ-ゖー々\u3400-\u4dbf\u4e00-\u9fff]{1,18}')
_KANA = re.compile(r'[ぁ-ゖ][ぁ-ゖー]{0,23}')


def _reading(row):
    reading = norm(row['kana'])
    return reading if _KANA.fullmatch(reading) else ''


def _difference(a, b, low, high):
    if len(a) == len(b) and low <= len(a) <= high:
        different = [i for i, char in enumerate(a) if char != b[i]]
        if len(different) == 1:
            return different[0]
    return None


def _compare(word, kana, other):
    # Compare saved surfaces. The reading of an inflection need not match its lemma.
    candidate = norm(other['word'])
    if candidate == word or not _SURFACE.fullmatch(candidate):
        return None
    reading = _reading(other)
    if kana and kana == reading:
        return (0, '假名相同，写法不同', '遮住释义，分别说出两个词的意思，再用本句的上下文核对。')
    i = _difference(kana, reading, 3, 12)
    if i is not None:
        return (1, f'读音只差一处，按平假名比较，第 {i+1} 字是「{kana[i]}」和「{reading[i]}」',
                '先单读不同的假名，再交替读两个词，最后把本词放回原句读一遍。')
    i = _difference(word, candidate, 2, 6)
    if i is not None and (shared := _HAN.search(word[:i] + word[i+1:])):
        return (2, f'都含「{shared[0]}」，写法只差第 {i+1} 字「{word[i]}」和「{candidate[i]}」',
                '遮住两个词，凭记忆分别写出不同的那个字，再对照原句核对。')
    return None


def detail(card, rows, tokenizer=None):
    """Compare this example with one pass over the current library's lightweight rows."""
    lemma = key(card)
    phrase = review.collocation(card, tokenizer) if lemma else ''
    hint = ('遮住搭配中的这个词，读一遍其余部分，再补回原词。' if phrase else
            '先看词形回想意思，再遮住词形写一遍，最后核对。')
    result = Detail(None, '本库暂无可靠对照', hint, phrase)
    word = norm(card['word'])
    if not lemma or not _SURFACE.fullmatch(word):
        return result
    kana = _reading(card)
    best = None
    for row in rows:
        if row['id'] == card['id'] or key(row) in ('', lemma):
            continue
        match = _compare(word, kana, row)
        if match:
            priority, reason, hint = match
            rank = (priority, not (row['meaning'] or '').strip(), row['id'])
            if best is None or rank < best:
                best = rank
                result = Detail(row, reason, hint, phrase)
    return result
