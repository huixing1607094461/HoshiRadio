"""Run the Windows launcher's path decisions in an isolated profile without opening a UI."""
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import build_launcher


# Exercise the compiled shipping entry points without fetching components or executing a runtime.
PROBE = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$type = [Reflection.Assembly]::LoadFile($env:TEST_EXE).GetType('Launcher', $true)
$flags = [Reflection.BindingFlags]'Static,NonPublic'
$method = $type.GetMethod($env:TEST_OPERATION, $flags)
try {
    $result = $method.Invoke($null, [object[]]@($env:TEST_PATH))
    if ($null -ne $result) { [Console]::WriteLine($result) }
    [Console]::WriteLine($type.GetField('Base', $flags).GetValue($null))
} catch {
    [Console]::WriteLine($_.Exception.GetBaseException().GetType().Name)
    exit 2
}
"""


@unittest.skipUnless(sys.platform == 'win32', 'Windows launcher')
class LauncherPaths(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        files = {name: (ROOT / name).read_bytes() for name in
                 ('scripts/Launcher.cs', 'assets/HoshiRadio.ico', 'scripts/runtime.tsv')}
        cls.version = re.search(r'const string VersionName = "([\d.]+)"',
                                files['scripts/Launcher.cs'].decode()).group(1)
        cls.exe, _, _ = build_launcher.compile_launcher(work, files)

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.base = self.root / '本地 软件'
        self.settings = self.root / 'user/HoshiRadio'
        self.settings.mkdir(parents=True)
        self.pending = self.settings / f'pending-{self.version}.txt'
        self.record = self.settings / f'install-{self.version}.txt'
        self.cache = self.base / f'downloads-{self.version}'

    def probe(self, command='Restore', path=None, *, refuse=False, source=''):
        env = dict(os.environ, LOCALAPPDATA=str(self.settings.parent), HOSHIRADIO_UPDATE_FROM=str(source),
                   TEST_EXE=str(self.exe), TEST_OPERATION=command, TEST_PATH=str(path or self.exe))
        shell = Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
        proc = subprocess.run([shell, '-NoProfile', '-NonInteractive', '-Command', PROBE],
                              env=env, timeout=20, text=True, encoding='utf8', capture_output=True,
                              creationflags=subprocess.CREATE_NO_WINDOW)
        self.assertEqual(proc.returncode, 2 if refuse else 0, proc.stderr or proc.stdout)
        if refuse:
            self.assertIn(proc.stdout.strip(), ('InvalidDataException', 'IOException', 'UnauthorizedAccessException'))
        return proc.stdout.strip().splitlines()

    def fixture(self, version, identifier):
        folder = self.base / version
        folder.mkdir(parents=True)
        (folder / '.desktop-ready').write_text(version, encoding='ascii')
        (folder / '.installation-id').write_text(identifier, encoding='ascii')
        for name in ('HoshiRadio.exe', 'runtime/HoshiRadio.exe', 'scripts/start_desktop.py'):
            path = folder / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(b'fixture')
        return folder

    def test_interrupt_resume_and_shortcut(self):
        self.assertEqual(self.probe(), ['False', str(self.settings)])
        self.probe('StartInstall', self.base)
        self.assertTrue(self.cache.is_dir())
        self.assertFalse(self.record.exists())
        self.assertEqual(self.probe(), ['False', str(self.base)])
        key, parent = self.pending.read_text('utf8').splitlines()
        self.assertEqual(parent, str(self.base))
        folder = self.fixture(self.version, key)
        self.assertEqual(self.probe(), ['True', str(self.base)])
        self.assertFalse(self.pending.exists())
        self.assertEqual(self.probe(), ['True', str(self.base)])
        self.record.write_text('damaged', encoding='utf8')
        self.probe(refuse=True)
        self.assertEqual(self.probe(path=folder / 'HoshiRadio.exe'), ['True', str(self.base)])

    def test_change_location_before_finish(self):
        self.probe('StartInstall', self.base)
        previous = self.pending.read_bytes()
        other = self.root / '另一个位置'
        self.probe('StartInstall', other)
        self.assertNotEqual(previous, self.pending.read_bytes())
        self.assertTrue(self.cache.is_dir())
        self.assertEqual(self.probe(), ['False', str(other)])

    def test_mismatched_or_missing_install_never_opens(self):
        self.record.write_text('a' * 32 + '\n' + str(self.base), encoding='utf8', newline='\n')
        self.probe(refuse=True)
        self.assertFalse(self.base.exists())
        self.fixture(self.version, 'b' * 32)
        self.probe(refuse=True)
        self.assertFalse(self.pending.exists())

    def test_upgrade_hint_and_previous_choice_must_be_confirmed(self):
        old = self.fixture('4.6.6', 'a' * 32)
        self.assertEqual(self.probe(source=old), ['False', str(self.base)])
        (self.settings / 'install-4.6.6.txt').write_text('a' * 32 + '\n' + str(self.base),
                                                        encoding='utf8', newline='\n')
        self.assertEqual(self.probe(), ['False', str(self.base)])
        self.assertFalse(self.pending.exists())

    def test_reject_conflicts_without_writing_a_record(self):
        self.fixture(self.version, 'a' * 32)
        self.probe('StartInstall', self.base, refuse=True)
        self.probe('StartInstall', self.base / self.version / 'new', refuse=True)
        study = self.root / '学习资料'
        study.mkdir()
        (study / '.study-owner').touch()
        self.probe('StartInstall', study / 'new', refuse=True)
        self.assertFalse((study / 'new').exists())
        self.assertFalse(self.pending.exists())

    def test_invalid_paths_and_unrelated_cache(self):
        for path in (r'\\server\share', r'C:relative', self.root / '..' / 'other', self.root / ('a' * 125)):
            self.probe('ParentFolder', path, refuse=True)
        self.assertEqual(self.probe('ParentFolder', self.root.anchor), [self.root.anchor + 'HoshiRadio'])
        self.cache.mkdir(parents=True)
        keep = self.cache / 'unrelated.dat'
        keep.write_bytes(b'keep')
        self.probe('StartInstall', self.base, refuse=True)
        self.assertEqual(keep.read_bytes(), b'keep')
        self.assertFalse(self.pending.exists())

    def test_cache_hardlink_never_resumes_into_another_file(self):
        self.cache.mkdir(parents=True)
        archive = (ROOT / 'scripts/runtime.tsv').read_text('ascii').splitlines()[0].rsplit('/', 1)[1]
        keep = self.root / 'keep.dat'
        keep.write_bytes(b'keep')
        (self.cache / (archive + '.part')).hardlink_to(keep)
        self.probe('StartInstall', self.base, refuse=True)
        self.assertEqual(keep.read_bytes(), b'keep')
        self.assertFalse(self.pending.exists())
