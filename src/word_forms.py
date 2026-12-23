"""Common modern Japanese forms, using the inflection class of the token in context."""
from lexicon import hira


# a/i/u/e/o rows, then the sound change before て and た.
GODAN = {
    'う': ('わいうえお', 'って'), 'つ': ('たちつてと', 'って'), 'る': ('らりるれろ', 'って'),
    'む': ('まみむめも', 'んで'), 'ぶ': ('ばびぶべぼ', 'んで'), 'ぬ': ('なにぬねの', 'んで'),
    'く': ('かきくけこ', 'いて'), 'ぐ': ('がぎぐげご', 'いで'), 'す': ('さしすせそ', 'して'),
}


def verb(base, kind):
    if kind.startswith('五段') and base[-1:] in GODAN:
        stem = base[:-1]
        (a, i, _, e, o), te = GODAN[base[-1]]
        if base.endswith(('行く', 'いく', 'ゆく', '逝く', '往く')):
            te = 'って'
        if base in ('問う', '請う', '乞う', 'とう', 'こう'):
            te = 'うて'
        if base in ('いらっしゃる', 'なさる', '仰る', 'おっしゃる', '下さる', 'くださる', 'ござる'):
            i = 'い'
        negative = 'ない' if base in ('ある', '有る', '在る') else stem+a+'ない'
        return '五段', stem+i, negative, stem+te, stem+e+'ば', stem+o+'う'
    if '一段' in kind and base.endswith('る'):
        stem = base[:-1]
        return '一段', stem, stem+'ない', stem+'て', stem+'れば', stem+'よう'
    if kind == 'サ行変格' and base.endswith('する'):
        stem = base[:-2]
        return 'サ变', stem+'し', stem+'しない', stem+'して', stem+'すれば', stem+'しよう'
    if kind == 'カ行変格' and base.endswith(('来る', 'くる')):
        stem = base[:-2]
        ki, ko, ku = ('来', '来', '来') if base.endswith('来る') else ('き', 'こ', 'く')
        return 'カ变', stem+ki, stem+ko+'ない', stem+ki+'て', stem+ku+'れば', stem+ko+'よう'


def forms(base, pos):
    """Return a short analysis and labelled forms. Don't guess classes from spelling."""
    if not base or not pos:
        return '', []
    category, kind = pos[0], pos[4]
    if category == '名詞' and pos[2] in ('サ変可能', 'サ変形状詞可能'):
        base, kind = base+'する', 'サ行変格'
    result = verb(base, kind)
    if result:
        group, stem, negative, te, conditional, volitional = result
        past = te[:-1]+('だ' if te.endswith('で') else 'た')
        pairs = [
            ('礼貌', stem+'ます'), ('否定', negative), ('て形', te),
            ('过去', past), ('条件', conditional), ('意向', volitional),
            ('礼貌过去', stem+'ました'), ('否定过去', negative[:-1]+'かった')]
        if group == 'カ变':
            pairs += [('可能 / 被动', negative[:-2]+'られる'), ('使役', negative[:-2]+'させる')]
        elif group == 'サ变':
            pairs += [('可能', base[:-2]+'できる'), ('被动', base[:-2]+'される'),
                      ('使役', base[:-2]+'させる'), ('礼貌否定', stem+'ません')]
        elif group == '一段' and base not in ('できる', '出来る', '見える', '聞こえる', 'いられる'):
            pairs += [('可能 / 被动', stem+'られる'), ('使役', stem+'させる')]
        elif group == '五段' and base not in ('ある', '有る', '在る', 'ござる', '分かる', 'わかる',
                                             'いらっしゃる', 'くださる', '下さる', '要る'):
            pairs += [('可能', conditional[:-1]+'る'), ('被动', negative[:-2]+'れる'),
                      ('使役', negative[:-2]+'せる'), ('礼貌否定', stem+'ません')]
        detail = group+'  ·  ます形词干  '+stem
        if base == '来る':
            detail += '（き）'
        return detail, pairs
    if category == '形容詞' and base.endswith('い'):
        stem = base[:-1]
        if base == 'いい' or base.endswith(('かっこいい', '格好いい', '気持ちいい')):
            stem = base[:-2]+'よ'
        return 'い形容词  ·  活用词干  '+stem, [
            ('否定', stem+'くない'), ('过去', stem+'かった'),
            ('连接', stem+'くて'), ('条件', stem+'ければ')]
    if category == '形状詞' or '形状詞可能' in pos:
        return 'な形容词  ·  词干  '+base, [
            ('修饰', base+'な'), ('副词', base+'に'), ('否定', base+'ではない'), ('过去', base+'だった')]
    aux = {'ます': ('ません', 'ました', 'ませんでした'), 'です': ('ではありません', 'でした', 'ではありませんでした'),
           'だ': ('ではない', 'だった', 'ではなかった'), 'たい': ('たくない', 'たかった', 'たくなかった')}
    if category == '助動詞' and base in aux:
        return '助动词', list(zip(('否定', '过去', '过去否定'), aux[base]))
    if category == '助動詞' and base == 'ない':
        return '否定助动词', [('过去', 'なかった'), ('连接', 'なくて'), ('条件', 'なければ')]
    return ('无活用' if category in ('名詞', '副詞', '助詞', '接続詞', '代名詞') else '暂无可靠的活用表'), []


def selection_key(text, tokens, words, normalized):
    """Keep an inflected surface for the card but look up the lexical head."""
    reading = hira(''.join(w.reading_form() for w in tokens))
    kana = '' if reading == text else reading
    first = words[0]
    pos = tokens[0].part_of_speech()
    if len(words) == 1:
        return first, normalized[0], pos
    tail = tokens[1:]
    if pos[2] in ('サ変可能', 'サ変形状詞可能') and tail[0].dictionary_form() == 'する':
        tail = tail[1:]
    if all(w.part_of_speech()[0] in ('助動詞', '助詞')
           or w.dictionary_form() in ('いる', 'ある', 'ない', 'しまう', 'くださる', 'くれる')
           for w in tail):
        return (text, kana, *first[2:]), normalized[0], pos
    return (text, kana, text, '表达', ''), text, None
