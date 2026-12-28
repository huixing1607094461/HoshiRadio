"""Built-in palettes and reading presets. The source image stays user-selected."""
from dataclasses import dataclass, replace
import re


@dataclass(frozen=True)
class Theme:
    name: str
    accent: str
    surface: str
    deep: str
    soft: str
    brightness: int = 0
    mask: int = 0
    blur: int = 0
    font: str = 'auto'
    size: int = 0
    compact: bool = False
    simple: bool = False


THEMES = {
    'rainbow': Theme('虹の羽根', '#625acf', '#f5f6fb', '#4942b2', '#edecff'),
    'sakura': Theme('桜の季節', '#a03462', '#fff5f8', '#782349', '#f9dfe8',
                    brightness=8, mask=5, blur=1, font='serif', size=2),
    'sky': Theme('青空の放送室', '#12669e', '#f2f8ff', '#0a4879', '#dbecfc',
                 brightness=6, font='gothic', compact=True),
    'lotus': Theme('蓮ノ空', '#147064', '#eff9f6', '#094c46', '#d5eee7',
                   brightness=-4, mask=8, blur=2, size=2, simple=True),
    'star': Theme('星空ライブ', '#84419e', '#fbf6ff', '#58276e', '#efdef8',
                  brightness=-9, mask=10, blur=1, font='gothic', size=2, compact=True, simple=True),
    'midnight': Theme('Midnight Radio', '#344c7a', '#eff3fa', '#1c3157', '#dbe4f4',
                      brightness=-18, mask=14, blur=3, size=4, simple=True),
}


def _theme(key):
    if type(key) is not str or key not in THEMES:
        raise ValueError('请选择内置主题。')
    return THEMES[key]


def preset(settings, key):
    t = _theme(key)
    return replace(settings, theme=key, brightness=t.brightness, mask=t.mask, blur=t.blur,
                   font=t.font, size=t.size, compact=t.compact, simple=t.simple)


def stylesheet(key):
    from design import STYLE
    t = _theme(key)
    if key == 'rainbow':
        return STYLE
    # Translate only known base colors, leaving semantic feedback and local styles intact.
    roles = {
        t.surface: 'f5f6fb fdfcff f6f5ff f9f9fe f1f2fa eeeef9',
        t.soft: 'eeedfb edeafd e0dffc cfcbf6 eeedfd eeeefd e9e5ff e5e5fb e9e8ff edecff ececf8 eceaff',
        t.accent: '665bdb 655bd6 6259ce 8079df 6962cb 625acf 7166d7 a09bea 847be4 6861c8 504abf 5146bf',
        t.deep: '4942b2 433bb2 383293 544caf 554fad 3d349a 4940ad 332d82 38309a 40369e 5249b7 232345 9587ef',
    }
    colors = {'#' + code: color for color, codes in roles.items() for code in codes.split()}
    return re.sub(r'#[0-9a-f]{6}\b', lambda match: colors.get(match[0], match[0]), STYLE)
