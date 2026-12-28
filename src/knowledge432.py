"""Bidirectional lookup of two spoken contractions in the original Japanese."""
from dataclasses import dataclass
import re

from knowledge430 import norm
from word_forms import verb


_PAIRS = (('てしま', 'ちゃ'), ('でしま', 'じゃ'))
_ENDINGS = {'う': (), 'った': ('た',), 'って': ('て',),
            'います': ('ます',), 'いました': ('ます', 'た')}


def parse(query):
    needle = norm(query).lstrip('~〜 ')
    for full, short in _PAIRS:
        for prefix in (full, short):
            for ending in _ENDINGS:
                suffix = prefix + ending
                if needle.endswith(suffix):
                    stem = needle[:-len(suffix)]
                    if re.fullmatch(r'[ぁ-ゖ一-鿿々ー]*', stem):
                        return Plan(needle, stem, full, short, prefix)
    return None


def _stem_start(jp, parts, i, stem):
    head = parts[i]
    if not stem:
        return head.end()
    if norm(head.surface()) == stem:
        return head.begin()
    # A suru verb such as 勉強し may be split into a noun and し.
    if i and head.dictionary_form() == 'する':
        noun = parts[i-1]
        if (not noun.is_oov() and noun.end() == head.begin()
                and noun.part_of_speech()[2] in ('サ変可能', 'サ変形状詞可能')
                and norm(jp[noun.begin():head.end()]) == stem):
            return noun.begin()
    return None


def _end(jp, parts, auxiliary, start, prefix):
    """Check the whole ending against real token boundaries, including ました."""
    for ending, bases in _ENDINGS.items():
        if not jp.startswith(prefix + ending, start):
            continue
        tail = parts[auxiliary+1:auxiliary+1+len(bases)]
        if len(tail) != len(bases):
            return None
        end = parts[auxiliary].end()
        for part, base in zip(tail, bases):
            expected = '助詞' if base == 'て' else '助動詞'
            if (part.begin() != end or part.is_oov() or part.dictionary_form() != base
                    or part.part_of_speech()[0] != expected):
                return None
            end = part.end()
        if end == start + len(prefix + ending):
            return end
    return None


@dataclass(frozen=True)
class Plan:
    needle: str
    stem: str
    full: str
    short: str
    prefix: str

    def candidates(self, track):
        rows = set()
        for prefix in (self.full, self.short):
            key = self.stem + prefix
            for i in track.candidates(key):
                text, chinese = track.normalized[i]
                if key in text or self.needle in chinese:
                    rows.add(i)
        return sorted(rows)

    def match(self, jp, parts):
        if not parts or self.needle in norm(jp):
            return None
        for i, head in enumerate(parts[:-1]):
            pos = head.part_of_speech()
            if pos[0] != '動詞' or not pos[5].startswith('連用形') or head.is_oov():
                continue
            forms = verb(head.dictionary_form(), pos[4])
            if not forms or forms[3] != head.surface() + self.full[0]:
                continue
            start = _stem_start(jp, parts, i, self.stem)
            following = parts[i+1]
            if start is None or following.begin() != head.end() or following.is_oov():
                continue
            if (following.part_of_speech()[0] == '助動詞'
                    and following.dictionary_form() == self.short + 'う'):
                prefix, auxiliary = self.short, i+1
            elif (following.part_of_speech()[:2] == ('助詞', '接続助詞')
                    and following.surface() == self.full[0] and i+2 < len(parts)):
                part = parts[i+2]
                if (part.begin() != following.end() or part.is_oov()
                        or part.part_of_speech()[0] != '動詞' or part.dictionary_form() != 'しまう'):
                    continue
                prefix, auxiliary = self.full, i+2
            else:
                continue
            end = _end(jp, parts, auxiliary, head.end(), prefix)
            if end is not None:
                term = jp[start:end]
                if prefix == self.prefix:
                    return '词形', term, f'{prefix}う 的活用　·　原句「{term}」'
                return '口语', term, f'{self.full}う ↔ {self.short}う　·　原句「{term}」'
        return None
