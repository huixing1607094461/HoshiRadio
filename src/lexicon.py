"""Read-only Tomoshi/JMdict lookup, kept separate from the user's review database."""
from functools import lru_cache
import sqlite3
import re

def hira(text):
    return ''.join(chr(ord(c)-96) if 'ァ'<=c<='ヶ' else c for c in text)

class Lexicon:
    def __init__(self,path):
        self.db=sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)
        self.db.execute('PRAGMA query_only=ON')

    @lru_cache(maxsize=2048)
    def find(self,surface,base,normalized,reading,pos):
        # Do not search the reading of an unknown kanji word as a homophone.
        keys=[base,normalized]
        if base==surface or not base:keys.append(surface)
        if re.fullmatch('[ァ-ヶー]+',base):keys.append(hira(base))
        if re.fullmatch('[ぁ-ゖー]+',base) and len(base)>1:
            keys.append(''.join(chr(ord(c)+96) if 'ぁ'<=c<='ゖ' else c for c in base))
        found=[]
        for key in dict.fromkeys(keys):
            if not key or key=='*':continue
            for idx,head,kana,common,defs,tags in self.db.execute(
                'SELECT e.*,t.tags FROM form f JOIN entry e ON e.id=f.id JOIN tags t on e.id=t.id WHERE f.word=?',(key,)):
                match=hira(reading) in hira(kana).split('、')
                if base==surface and not match and re.search('[一-龥]',key) and reading!='读音待核':
                    continue
                category=pos.split(' · ')[0]
                compatible=category in tags.split(',')
                if category in ('助词','助动词','前缀','后缀') and not compatible:continue
                rank=(match,compatible,common,head==key,-idx)
                found.append((rank,head,kana,defs))
            if found:break
        return tuple((h,k,d) for _,h,k,d in sorted(found,reverse=True))
