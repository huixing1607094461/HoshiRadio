"""Check the bundled project vocabulary without opening a personal library."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from examples352 import Matcher
from study import Terms, norm


class ProjectTerms(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.terms = Terms(Path(tmp.name))

    def test_bundled_rows(self):
        rows = self.terms.rows
        self.assertEqual(rows, json.loads((ROOT / 'assets/terms.json').read_bytes()))
        seen = set()
        for row in rows:
            self.assertEqual(len(row), 5)
            group, kind, name, reading, aliases = row
            self.assertTrue(all(isinstance(v, str) for v in row))
            if group not in ('BanG Dream!', '偶像大师'):
                continue
            self.assertNotIn((group, name), seen)
            seen.add((group, name))
            self.assertIn(kind, ('企划', '小队', '学校', '角色', '声优'))
            self.assertTrue(name and reading)
            keys = aliases.split('|') if aliases else []
            self.assertEqual(len(keys), len(set(keys)))
            self.assertTrue(all(len(norm(key)) >= 2 for key in keys))
            self.assertIn(row, self.terms.match(name, '', group))

    def test_group_filters_and_shared_cast(self):
        for group, query, name in (
            ('BanG Dream!', 'bang dream', 'BanG Dream!'),
            ('BanG Dream!', 'アヴェムジカ', 'Ave Mujica'),
            ('偶像大师', 'idol master', 'アイドルマスター'),
            ('偶像大师', '学マス', '学園アイドルマスター'),
            ('虹咲', '小侑', '高咲侑'),
            ('虹咲', 'やのひなき', '矢野妃菜喜'),
        ):
            with self.subTest(query=query):
                self.assertIn(name, [r[2] for r in self.terms.match('', query, group)])
        for name, groups in [('林鼓子', {'虹咲', 'BanG Dream!'}),
                             ('大橋彩香', {'BanG Dream!', '偶像大师'})]:
            for scope in groups | {'全部'}:
                actual = {r[0] for r in self.terms.match(name, '', scope) if r[2] == name}
                self.assertEqual(actual, groups if scope == '全部' else {scope})
        self.assertFalse(self.terms.match('天海春香', '', 'BanG Dream!'))
        self.assertFalse(self.terms.match('千早愛音', '', '偶像大师'))

    def test_rival_group_readings(self):
        for group, name, reading in (
            ('Saint Snow', '鹿角聖良', 'かづのせいら'),
            ('Saint Snow', '田野アサミ', 'たのあさみ'),
            ('Saint Snow', '鹿角理亞', 'かづのりあ'),
            ('Saint Snow', '佐藤日向', 'さとうひなた'),
            ('Sunny Passion', '柊摩央', 'ひいらぎまお'),
            ('Sunny Passion', '結木ゆな', 'ゆうきゆな'),
            ('Sunny Passion', '聖澤悠奈', 'ひじりさわゆうな'),
            ('Sunny Passion', '吉武千颯', 'よしたけちはや'),
            ('μ’s', '綺羅ツバサ', 'きらつばさ'),
            ('μ’s', '桜川めぐ', 'さくらがわめぐ'),
            ('μ’s', '統堂英玲奈', 'とうどうえれな'),
            ('μ’s', '松永真穂', 'まつながまほ'),
            ('μ’s', '優木あんじゅ', 'ゆうきあんじゅ'),
            ('μ’s', '大橋歩夕', 'おおはしあゆる'),
        ):
            with self.subTest(group=group, name=name):
                matches = self.terms.match(reading, '', group)
                self.assertIn((name, reading), [(r[2], r[3]) for r in matches])
                for query, target in ((reading, name), (name, reading)):
                    hit = Matcher(query, False, 4, self.terms.rows).match(target, '')
                    self.assertIsNotNone(hit)
                    self.assertEqual(hit[0], '人名')

    def test_person_aliases_in_both_directions(self):
        for query, canonical in (
            ('ゆうちゃん', '高咲侑'), ('ひなきちゃん', '矢野妃菜喜'),
            ('鹿角圣良', '鹿角聖良'), ('鹿角理亚', '鹿角理亞'),
            ('圣泽悠奈', '聖澤悠奈'), ('绮罗ツバサ', '綺羅ツバサ'),
            ('高松灯', '高松燈'), ('オブリビオニス', '豊川祥子'),
            ('あまみはるか', '天海春香'), ('岛村卯月', '島村卯月'),
            ('もがみしずか', '最上静香'), ('天道辉', '天道輝'),
            ('樱木真乃', '櫻木真乃'), ('篠泽广', '篠澤広'),
        ):
            with self.subTest(query=query):
                self.assertEqual(Matcher(query, False, 4, self.terms.rows).match(canonical, '')[0], '人名')
                self.assertEqual(Matcher(canonical, False, 4, self.terms.rows).match('', query)[0], '人名')
        self.assertFalse(Matcher('秀', False, 4, self.terms.rows).aliases)

    def test_custom_terms_stay_in_their_library(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / '自定义词库.tsv'
            original = '架空名\tかくうめい\t示例代称\n'.encode('utf-8-sig')
            path.write_bytes(original)
            for group in ('BanG Dream!', '偶像大师', '虹咲'):
                self.assertEqual(Terms(path.parent).match('', '示例代称', group)[0][2], '架空名')
                self.assertFalse(self.terms.match('', '示例代称', group))
            self.assertEqual(path.read_bytes(), original)


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class TermsDialog(unittest.TestCase):
    def test_switch_and_search(self):
        from Hasu import QApplication, QLineEdit, QTableWidget, Window
        from design import Choice

        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            with patch('workspace35.HOME', home), patch('teaching_settings.settings_path',
                                                       return_value=home / 'fake.dpapi'):
                window = Window(home, startup=False)
                try:
                    window.group.setCurrentText('BanG Dream!')

                    def check_dialog(dialog):
                        self.assertEqual(dialog.windowTitle(), '企划词库')
                        scope = dialog.findChild(Choice)
                        field = dialog.findChild(QLineEdit)
                        table = dialog.findChild(QTableWidget)
                        self.assertEqual(scope.currentText(), 'BanG Dream!')
                        field.setText('高松灯')
                        self.assertEqual(table.item(0, 2).text(), '高松燈')
                        scope.setCurrentText('偶像大师')
                        self.assertEqual(table.rowCount(), 0)
                        field.setText('あまみはるか')
                        self.assertEqual(table.item(0, 2).text(), '天海春香')

                    with patch('studio.QDialog.exec', check_dialog):
                        window.dictionary()
                    self.assertEqual(window.group.currentText(), 'BanG Dream!')
                finally:
                    window.close()
                    app.processEvents()
