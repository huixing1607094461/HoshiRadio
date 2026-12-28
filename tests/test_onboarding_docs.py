"""Offline checks for the two README paths and the privacy prompts in Issue Forms."""
import codecs
from pathlib import Path
import unittest

import yaml


ROOT = Path(__file__).resolve().parents[1]
FORMS = ROOT / '.github' / 'ISSUE_TEMPLATE'


class OnboardingDocs(unittest.TestCase):
    def test_windows_powershell_reads_non_ascii_scripts_as_utf8(self):
        for name in ('setup.ps1', 'run.ps1', 'test.ps1'):
            with self.subTest(script=name):
                content = (ROOT / 'scripts' / name).read_bytes()
                self.assertTrue(content.isascii() or content.startswith(codecs.BOM_UTF8))
                content.decode('utf-8-sig')

    def test_entry_points(self):
        readme = (ROOT / 'README.md').read_text('utf-8')
        self.assertIn('(docs/first-program.md)', readme)
        self.assertIn('(#从源码运行)', readme)
        self.assertIn(r'.\scripts\run.ps1', readme)
        for route in ('issues/new/choose', 'releases'):
            self.assertIn(f'https://github.com/huixing1607094461/HoshiRadio/{route})', readme)
        guide = (ROOT / 'docs/first-program.md').read_text('utf-8')
        for action in ('暂时跳过', '应用字幕', '下载转写模型', '从旧版导入', '继续学习'):
            self.assertIn(action, guide)

    def test_forms_require_privacy_check_and_use_fictional_examples(self):
        readme = (ROOT / 'README.md').read_text('utf-8')
        for form, fields in [('bug_report', {'environment', 'steps', 'expected', 'actual'}),
                             ('feature_request', {'scenario', 'outcome'})]:
            with self.subTest(form=form):
                path = FORMS / (form + '.yml')
                self.assertIn(f'({path.relative_to(ROOT).as_posix()})', readme)
                data = yaml.safe_load(path.read_text('utf-8'))
                self.assertTrue(data['name'] and data['description'])
                intro, *questions, check = data['body']
                self.assertEqual(intro['type'], 'markdown')
                for topic in ('虚构', '真实路径', '账号', '密钥', '学习资料', '附件'):
                    self.assertIn(topic, intro['attributes']['value'])
                self.assertCountEqual([q['id'] for q in questions], fields)
                for q in questions:
                    self.assertIs(q['validations']['required'], True)
                    if q['type'] == 'textarea':
                        self.assertEqual(q['attributes']['render'], 'text')
                self.assertTrue(any('示例课' in q['attributes']['placeholder'] for q in questions))
                self.assertEqual((check['id'], check['type']), ('privacy', 'checkboxes'))
                self.assertIs(check['attributes']['options'][0]['required'], True)
