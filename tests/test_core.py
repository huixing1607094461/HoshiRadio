from pathlib import Path
import unittest,sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from language import ruby_parts,patterns
from lexicon import Lexicon

class Study(unittest.TestCase):
    def test_ruby(self):
        self.assertEqual(ruby_parts('取り戻す','とりもどす'),[('取','と'),('り',''),('戻','もど'),('す','')])
    def test_expression(self):
        tokens=[('書い','','書く','动词','')]+[(w,'','','助词','') for w in ('て','み','て','ください')]
        self.assertIn('てみてください',[x[2] for x in patterns(tokens)])
    def test_dictionary(self):
        lex=Lexicon(ROOT/'assets'/'ja-zh.sqlite3')
        self.addCleanup(lex.db.close)
        self.assertIn('图书馆',str(lex.find('図書館','図書館','図書館','としょかん','名词')))
        self.assertIn('吃',str(lex.find('食べ','食べる','食べる','たべ','动词')))

