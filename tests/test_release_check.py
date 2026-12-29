"""Release checks run in temporary, offline Git repositories."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / 'scripts' / 'check-release.py'


class DistributionFiles(unittest.TestCase):
    def test_resource_export_keeps_licenses_and_existing_user_dictionary(self):
        repo = SCRIPT.parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / 'source'
            out = Path(tmp) / 'release'
            (source / 'scripts').mkdir(parents=True)
            shutil.copyfile(SCRIPT.with_name('resources.py'), source / 'scripts/resources.py')
            (source / 'scripts/models.json').write_text('{}', encoding='ascii')
            for name in ('assets/terms.json', 'assets/日中词典.txt', 'assets/ja-zh.sqlite3', '词库模板.tsv'):
                (source / name).parent.mkdir(exist_ok=True)
                (source / name).write_bytes(b'fixture')
            licenses = ('LICENSE', 'notices/HoshiRadio.txt', 'src/RoseSI-LICENSE.txt',
                        'assets/LICENSE-DATA', 'notices/日汉词典-CC-BY-SA-4.0.txt',
                        'notices/ctranslate2-LICENSE', 'notices/tokenizers-LICENSE',
                        'notices/tqdm-LICENCE', 'notices/RapidOCR-models-LICENSE.txt',
                        'notices/silero-vad-LICENSE', 'notices/faster-whisper-LICENSE')
            for name in licenses:
                (source / name).parent.mkdir(exist_ok=True)
                shutil.copyfile(repo / name, source / name)
            out.mkdir()
            personal = out / '自定义词库.tsv'
            personal.write_bytes(b'existing words')
            subprocess.run([sys.executable, '-I', '-B', str(source / 'scripts/resources.py'),
                            '--cpu', '--from-dir', str(source), '--out', str(out)], check=True)
            for name in licenses:
                self.assertEqual((out / name).read_bytes(), (repo / name).read_bytes(), name)
            self.assertEqual((out / 'assets/terms.json').read_bytes(), b'fixture')
            self.assertEqual(personal.read_bytes(), b'existing words')


class ReleaseCheck(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        # Never inherit a developer's index, repository or commit hooks.
        self.env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
        self.env.update(GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull)
        self.git('init', '-q')
        self.git('config', 'user.name', 'Test')
        self.git('config', 'user.email', 'test@example.invalid')

    def git(self, *args):
        return subprocess.check_output(['git', *args], cwd=self.root, env=self.env)

    def write(self, name, data):
        path = self.root / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(data.encode() if isinstance(data, str) else data)

    def commit(self, *names):
        self.git('add', '--', *names)
        self.git('commit', '-qm', 'fixture')

    def check(self, expected, *args):
        proc = subprocess.run([sys.executable, '-I', '-B', str(SCRIPT), *args], env=self.env,
                              cwd=self.root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.assertEqual(proc.returncode, expected)
        self.assertTrue(proc.stdout.isascii())
        return proc.stdout.decode('ascii')

    def test_update_preferences_stay_local(self):
        self.write('README.md', 'fixture')
        self.commit('README.md')
        self.write('.updates/settings.json', '{"auto":true}')
        self.git('add', '--', '.updates/settings.json')
        self.assertIn('private-path', self.check(1, '--index'))

    def test_install_and_library_locations_are_private(self):
        self.write('README.md', 'fixture')
        self.commit('README.md')
        for name in ('.study-location.json', '.study-owner', '.study-external', '.installation-id',
                     '.study-relocate.lock', '.study-session.lock', '.study-location-123.tmp',
                     '.study-abc.tmp/library/fixture.txt',
                     'install-4.6.7.txt', 'pending-4.6.7.txt'):
            self.write(name, 'fixture')
            self.git('add', '--', name)
            self.assertIn('private-path', self.check(1, '--index'))
            self.git('restore', '--staged', '--', name)

    def test_background_settings_are_private_even_without_images(self):
        self.write('README.md', 'fixture')
        self.commit('README.md')
        self.write('appearance450.json', '{"name":"synthetic.jpg"}')
        self.git('add', '--', 'appearance450.json')
        report = self.check(1, '--index')
        self.assertIn('private-path', report)
        self.assertNotIn('synthetic.jpg', report)

    def test_tracked_links_and_public_dictionary(self):
        self.write('README.md', '[本地](docs/测试%20文档.md#12-测试标题) [目录](docs/)\n'
                               '[站点](https://example.invalid/)\n~~~\n[示例](absent)\n~~~')
        self.write('docs/测试 文档.md', '## 1.2 测试、标题\n[返回](../README.md)')
        self.write('assets/ja-zh.sqlite3', b'\x00')
        self.write('example.ts', 'const obj = { ALIYUN_ACCESS_KEY_SECRET: crypto.randomUUID() }')
        self.commit('README.md', 'docs/测试 文档.md', 'assets/ja-zh.sqlite3', 'example.ts')
        self.assertIn('links=3 findings=0', self.check(0))

    def test_untracked_file_cannot_repair_snapshot_or_leak_its_name(self):
        self.write('README.md', '[a](private-title.md) [b](absent.md) [c](#unknown)')
        self.commit('README.md')
        self.write('private-title.md', 'untracked')
        report = self.check(1)
        self.assertIn('findings=3', report)
        self.assertIn('missing-heading', report)
        self.assertNotIn('private-title', report)
        self.write('README.md', '[a](private-title.md)')
        self.git('add', '--', 'README.md', 'private-title.md')
        self.assertIn('links=1 findings=0', self.check(0, '--index'))

    def test_deleted_history_and_new_path_for_previously_scanned_blob(self):
        self.write('public.txt', 'same content')
        self.commit('public.txt')
        self.write('lessons/private-title.txt', 'same content')
        self.write('deleted.bin', b'\0' * (1024 * 1024 - 4) + b'sb_secret_' + b'Z' * 32)
        self.commit('lessons/private-title.txt', 'deleted.bin')
        self.git('rm', '--cached', '--', 'lessons/private-title.txt', 'deleted.bin')
        self.git('commit', '-qm', 'removed')
        report = self.check(1)
        self.assertIn('commits=3 blobs=2', report)
        self.assertIn('private-path', report)
        self.assertIn('credential-or-local-path', report)
        self.assertNotIn('private-title', report)
        self.assertNotIn('Z' * 16, report)

    def test_off_branch_commit_and_staged_only_credential(self):
        self.write('README.md', 'base')
        self.commit('README.md')
        original = self.git('branch', '--show-current').decode().strip()
        self.git('checkout', '-qb', 'other')
        self.write('example.txt', 'non-sensitive')
        self.git('add', '--', 'example.txt')
        self.git('commit', '-qm', 'api_key=' + 'Y' * 24)
        self.git('checkout', '-q', original)
        self.write('new.txt', 'token = "ghp_' + 'X' * 24 + '"')
        self.git('add', '--', 'new.txt')
        self.assertIn('findings=1', self.check(1))
        report = self.check(1, '--index')
        self.assertIn('findings=2', report)
        self.assertNotIn('X' * 16, report)
        self.assertNotIn('Y' * 16, report)

    def test_shallow_repository_does_not_pass(self):
        self.write('README.md', 'base')
        self.commit('README.md')
        self.write('.git/shallow', self.git('rev-parse', 'HEAD'))
        self.assertIn('Incomplete', self.check(2))
