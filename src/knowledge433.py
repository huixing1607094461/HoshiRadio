"""Exact name lookups for the vocabulary of one study window."""
import re
import unicodedata

from knowledge430 import norm


class Catalog:
    def __init__(self, terms):
        self.names = {}
        self.owners = {}
        for group, kind, name, reading, aliases in terms:
            if kind not in ('声优', '角色', '歌曲', '用户') or not name.strip():
                continue
            key = group, kind, name
            forms = self.names.setdefault(key, {})
            for i, spelling in enumerate((name, reading, *aliases.split('|'))):
                word = norm(spelling)
                if len(word) < (3 if kind == '歌曲' else 2):
                    continue
                label = ('正名', '读音或罗马字', '别名')[min(i, 2)]
                forms.setdefault(word, label)
                self.owners.setdefault(word, {})[key] = forms[word]

    def choices(self, query):
        return tuple(self.owners.get(norm(query), ()))

    def lookup(self, query, selected=None):
        choices = self.choices(query)
        if selected is None and not choices:
            return None
        if selected is not None:
            choices = tuple(key for key in choices if key == selected)
        return Plan(self, query, choices, selected is not None)


def _surface(raw, start, word):
    """Preserve the original spelling, including half-width kana + voicing marks."""
    end = start + len(word)
    if norm(raw[start:end]) == word:
        return raw[start:end]
    offset = 0
    first = None
    for m in re.finditer(r'.[\uff9e\uff9f\u3099\u309a]*', raw, re.S):
        if offset == start:
            first = m.start()
        offset += len(unicodedata.normalize('NFKC', m[0]).casefold())
        if offset >= end:
            if first is not None and norm(raw[first:m.end()]) == word:
                return raw[first:m.end()]
            break
    return ''


def _find(text, word, longer):
    start = text.find(word)
    while start >= 0:
        end = start + len(word)
        # Reject only the covered occurrence. The same short name may recur separately.
        if not any(text.find(other, max(0, end-len(other)), start+len(other)) >= 0 for other in longer):
            return start
        start = text.find(word, start+1)
    return -1


class Plan:
    def __init__(self, catalog, query, choices, filtered):
        self.query = query.strip()
        self.needle = norm(query)
        self.catalog = catalog
        self.choices = choices
        words = dict.fromkeys(word for key in choices for word in catalog.names[key])
        self.words = []
        for word in words:
            shared = len(catalog.owners[word]) > 1
            if filtered and shared:
                continue
            # Include names outside the query to protect 希実 inside either full name
            # and original song titles inside the names of other editions.
            longer = tuple(other for other in catalog.owners if word != other and word in other)
            self.words.append((shared, word, longer))
        self.words.sort(key=lambda item: (item[0], self.needle not in item[1], -len(item[1])))

    def match(self, jp, zh):
        if not self.words:
            return None
        fields = (('日语', jp.strip(), norm(jp)), ('中文', zh.strip(), norm(zh)))
        for shared, word, longer in self.words:
            for kind, raw, text in fields:
                start = _find(text, word, longer)
                if start < 0 or not (term := _surface(raw, start, word)):
                    continue
                owners = self.catalog.owners[word]
                key = next(k for k in self.choices if k in owners)
                if self.needle not in word:
                    kind = '歌曲' if key[1] == '歌曲' else '人名'
                if shared:
                    names = '、'.join(' · '.join(k) for k in tuple(owners)[:3])
                    if len(owners) > 3:
                        names += f'等 {len(owners)} 项'
                    reason = f'共用写法「{term}」　·　{names}'
                else:
                    via = self.catalog.names[key][self.needle]
                    detail = f'{owners[key]}「{term}」'
                    if word != self.needle:
                        detail = f'{via}「{self.query}」 → {detail}'
                    reason = ' · '.join(key) + '　·　' + detail
                return kind, term, reason
        return None
