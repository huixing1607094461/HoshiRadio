"""Short, local dictation hints. Never score the learner or retain their text."""
from dataclasses import dataclass
from difflib import SequenceMatcher
import re
from unicodedata import normalize

from lexicon import hira


@dataclass(frozen=True)
class Hint:
    kind: str
    typed: str
    expected: str
    tip: str


_IGNORE = re.compile(r'[\s、。,.!?「」『』【】()・…:;]+')
_HAN = re.compile(r'[\u3400-\u4dbf\u4e00-\u9fff]')
_KANA = re.compile(r'[ぁ-ゖー]+')
_MANUAL = '请回听这一处，结合上下文自行核对读音和用字。'
_PARTICLES = {'は': 'わ', 'へ': 'え', 'を': 'お'}
_SMALL = {'ゃ': 'や', 'ゅ': 'ゆ', 'ょ': 'よ'}
_LONG = ('あかがさざただなはばぱまやゃらわ', 'いきぎしじちぢにひびぴみり',
         'うくぐすずつづぬふぶぷむゆゅる', 'えけげせぜてでねへべぺめれ',
         'おこごそぞとどのほぼぽもよょろ')


def _parse(text, tokenizer):
    """Map trustworthy word and particle boundaries back to the displayed spelling."""
    words, particles = {}, set()
    if tokenizer is None:
        return words, particles
    try:
        from sudachipy.errors import SudachiError
    except ImportError:
        return words, particles
    try:
        folded = hira(text)
        for part in tokenizer.tokenize(folded):
            i, j = part.begin(), part.end()
            word = folded[i:j]
            if not word or part.is_oov() or word != part.surface():
                continue
            pos = part.part_of_speech()
            if pos[0] == '助詞':
                particles.add((i, j))
                continue
            # An isolated kanji or a name can have several readings.
            if pos[1] == '固有名詞' or _HAN.fullmatch(word) and pos[0] == '名詞':
                continue
            lemma, reading = part.normalized_form(), hira(part.reading_form())
            if (_HAN.search(lemma) and _KANA.fullmatch(reading)
                    and (_HAN.search(word) or word == reading)):
                words[i] = j, (lemma, reading, pos[0])
    except (ImportError, OSError, RuntimeError, ValueError, SudachiError):
        return {}, set()
    return words, particles


def _units(text, words, common):
    # Only collapse whole words with a matching lemma, reading and POS on both sides.
    # Keep original offsets so the learner sees the exact written difference.
    keys, bounds = [], [0]
    while bounds[-1] < len(text):
        i = bounds[-1]
        j, key = words.get(i, (i + 1, None))
        if key in common:
            keys.append(key)
            bounds.append(j)
        else:
            keys.append(hira(text[i]))
            bounds.append(i + 1)
    return keys, bounds


def _lengthens(text, i, vowel):
    if vowel == 'ー':
        return True
    if vowel not in ('あ', 'い', 'う', 'え', 'お'):
        return False
    # Both copies of a repeated vowel can align to the same position, as in おおきい.
    if hira(text[i+1:i+2]) == vowel:
        return True
    previous = hira(text[i-1]) if i else None
    if not previous:
        return False
    return any(previous in row and vowel in vowels for row, vowels in
               zip(_LONG, ('あ', 'い', 'う', 'えい', 'おう')))


def _hint(left, right, i, j, k, l, typed_particles, expected_particles):
    a, b = left[i:j], right[k:l]
    x, y = hira(a), hira(b)
    if {x, y} in ({'っ', ''}, {'っ', 'つ'}):
        return Hint('促音', a, b, '注意小「っ」占一拍，听下一音前的停顿。')
    if any(s in _SMALL and (not t or t in _SMALL or t == _SMALL[s]) for s, t in ((x, y), (y, x))):
        return Hint('拗音', a, b, '小「ゃ、ゅ、ょ」和前面的假名合读一拍。')
    if (k, l) in expected_particles and (not x or len(x) <= 3 and _KANA.fullmatch(x)):
        tip = (f'助词「{y}」在这里读「{_PARTICLES[y]}」，书写时保留「{y}」。' if y in _PARTICLES
               else '回听参考稿中这个助词，留意它与前后词语的关系。')
        return Hint('助词', a, b, tip)
    if not b and (i, j) in typed_particles:
        return Hint('助词', a, b, '参考稿里没有这个助词，请回听确认。')
    if (not x or _lengthens(left, i, x)) and (not y or _lengthens(right, k, y)):
        return Hint('长音', a, b, '听听前面的元音有没有再延长一拍。')
    return Hint('自行核对', a, b, _MANUAL)


def _changes(left, right, i, j, k, l, ap, bp):
    # A particle may touch an uncertain spelling (みずお / 水を). Split only an
    # exact sound match at a confirmed particle boundary in the reference.
    tail = []
    if (l - k > 1 and j > i and (l-1, l) in bp
            and _PARTICLES.get(hira(right[l-1])) == hira(left[j-1])):
        tail.append(_hint(left, right, j-1, j, l-1, l, ap, bp))
        j, l = j - 1, l - 1
    whole = _hint(left, right, i, j, k, l, ap, bp)
    size = max(j-i, l-k)
    if whole.kind == '自行核对' and 2 <= size <= 4:
        # A single replacement can cover adjacent changes, e.g. ちよと / ちょっと.
        # Only split when every individual change has a concrete explanation.
        parts = [_hint(left, right, min(i+n, j), min(i+n+1, j),
                       min(k+n, l), min(k+n+1, l), ap, bp) for n in range(size)]
        if all(h.kind != '自行核对' for h in parts):
            return parts + tail
    return [whole] + tail


def compare(typed: str, expected: str, tokenizer=None) -> tuple[Hint, ...]:
    if max(len(typed), len(expected)) > 384:
        return (Hint('自行核对', '', '', '句子较长，请分段回听并对照两栏文字。'),)
    a, b = (_IGNORE.sub('', normalize('NFKC', s)) for s in (typed, expected))
    if not a:
        return (Hint('未输入', '', '', '先写下听到的日语，再对照参考稿。'),)
    if not b or max(len(a), len(b)) > 512:
        return (Hint('自行核对', '', '', _MANUAL),)
    if hira(a) == hira(b):
        return (Hint('一致', '', '', '已忽略常用标点、空白、全半角和平片假名的区别。'),)

    aw, ap = _parse(a, tokenizer)
    bw, bp = _parse(b, tokenizer)
    common = {key for _, key in aw.values()} & {key for _, key in bw.values()}
    left, la = _units(a, aw, common)
    right, rb = _units(b, bw, common)
    hints = []
    for tag, i, j, k, l in SequenceMatcher(None, left, right, autojunk=False).get_opcodes():
        if tag == 'equal':
            for p, q in zip(range(i, j), range(k, l)):
                x, y = a[la[p]:la[p+1]], b[rb[q]:rb[q+1]]
                if hira(x) == hira(y):
                    continue
                if _HAN.search(x) and _HAN.search(y):
                    hints.append(Hint('自行核对', x, y, _MANUAL))
                else:
                    hints.append(Hint('合理异写', x, y, '词典读音相同，可以对照假名和汉字记住这个词。'))
        else:
            hints.extend(_changes(a, b, la[i], la[j], rb[k], rb[l], ap, bp))
    if len(hints) > 8:
        hints[8:] = [Hint('自行核对', '', '', '还有其他差异，请继续对照两栏文字。')]
    return tuple(hints)
