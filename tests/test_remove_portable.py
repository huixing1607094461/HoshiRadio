"""Only synthetic portable packages and temporary copies, never a real install."""
from contextlib import redirect_stderr, redirect_stdout
import hashlib
import importlib.util
import io
import os
from pathlib import Path
import stat
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile


script = Path(__file__).resolve().parents[1] / 'scripts/remove_portable.py'
spec = importlib.util.spec_from_file_location('remove_portable', script)
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)
windows = unittest.skipUnless(os.name == 'nt', 'Windows file handles')


class PortableRemoval(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        # Exercise real locks inside the fixture. Sandboxes can deny handles on
        # ancestors of the system temp directory, where no test files are written.
        pin = tool.directory
        self.enterContext(patch.object(tool, 'directory', side_effect=lambda stack, folder, apply:
                          pin(stack, folder, apply and folder.is_relative_to(self.root))))
        self.app = self.root / '便携'
        self.archive = self.root / 'HoshiRadio-4.0.2-portable.zip'
        self.recovery = self.root / '可恢复'
        self.payload = {name: name.encode() for name in
                        tool.PUBLIC | tool.REQUIRED | tool.OCR | {'python314.dll', 'av/_bundle.pyd'}}
        self.private = {'profiles365/test/收藏.sqlite3', 'lessons/demo/edits.json', '学习备份/demo.zip',
                        'asr353.json', 'gpu/cudnn64_9.dll', 'model/config.json', 'assets/Kim_Vocal_2.onnx',
                        'assets/个人词库.txt', 'notes.txt', 'PySide6/preferences.json', 'notices/private.txt'}
        for name in self.private | self.payload.keys():
            self.write(self.app / name, name.encode())
        self.payload['notices/HoshiRadio.txt'] = b'public\n'
        self.write(self.app / 'notices/HoshiRadio.txt', self.payload['notices/HoshiRadio.txt'])
        self.write(self.root / 'notices/HoshiRadio.txt', b'public\r\n')
        self.package()
        self.enterContext(patch.object(tool, 'ROOT', self.root))
        self.enterContext(patch.object(tool, 'sys', SimpleNamespace(prefix=str(self.root / '.venv'))))
        self.enterContext(patch.object(tool, 'local_disk'))
        self.stopped = self.enterContext(patch.object(tool, 'stopped'))
        self.identity = self.enterContext(patch.object(tool, 'check_exe'))
        self.wheels = {n.casefold(): hashlib.sha256(b).hexdigest() for n, b in self.payload.items()}
        self.enterContext(patch.object(tool, 'wheel_hashes', return_value=self.wheels))

    @staticmethod
    def write(path, data):
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(data)

    def package(self, extra=None):
        with zipfile.ZipFile(self.archive, 'w', zipfile.ZIP_DEFLATED) as archive:
            for name, value in sorted(self.payload.items()):
                archive.writestr('HoshiRadio/' + name, value)
            if extra is not None:
                archive.writestr(extra, b'foreign')

    @staticmethod
    def snapshot(folder):
        return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob('*') if p.is_file()}

    def invoke(self, *flags, recovery=None, sha=None, install=None):
        self.output = io.StringIO()
        with redirect_stdout(self.output), redirect_stderr(self.output):
            return tool.main(['--install', str(install or self.app), '--zip', str(self.archive),
                              '--sha256', sha or hashlib.sha256(self.archive.read_bytes()).hexdigest(),
                              '--recovery', str(recovery or self.recovery), *flags])

    def test_preview_never_creates_target_and_does_not_list_unknown_files(self):
        before = self.snapshot(self.root)
        self.assertEqual(self.invoke(), 0)
        self.assertIn('HoshiRadio.exe', self.output.getvalue())
        self.assertNotIn('notes.txt', self.output.getvalue())
        self.identity.assert_called_once_with(self.app / tool.EXE, '4.0.2')
        with self.assertRaises(SystemExit):
            self.invoke('--app')
        self.assertFalse(self.recovery.exists())
        self.assertEqual(self.snapshot(self.root), before)

    @windows
    def test_only_matches_move_to_fresh_directory(self):
        modified = 'assets/terms.json'
        missing = 'PySide6/Qt6Core.dll'
        (self.app / modified).write_bytes(b'x' * len(self.payload[modified]))
        (self.app / missing).unlink()
        before = self.snapshot(self.app)
        self.assertEqual(self.invoke('--apply'), 0, self.output.getvalue())
        self.assertEqual(self.snapshot(self.app), {n: before[n] for n in self.private | {modified}})
        self.assertEqual(self.snapshot(self.recovery), {n: v for n, v in self.payload.items()
                                                       if n not in (modified, missing)})
        self.assertTrue(self.archive.is_file())

    def test_bad_digest_wrong_package_or_modified_executable(self):
        for bad in ('0' * 64, '00', 'zz' * 32):
            self.assertEqual(self.invoke(sha=bad), 2)
        del self.wheels['av/_bundle.pyd']
        self.assertEqual(self.invoke(), 2)
        self.payload.pop('av/_bundle.pyd')
        self.package()
        self.assertEqual(self.invoke(), 0)
        (self.app / tool.EXE).write_bytes(b'other')
        self.assertEqual(self.invoke(), 2)
        self.assertFalse(self.recovery.exists())

    def test_invalid_paths_and_existing_recovery(self):
        for target in (self.app, self.root, self.app / 'sub', Path('relative'), self.root / '..' / 'out',
                       self.root / 'new' / 'missing-parent', self.root / 'folder.', self.root / 'a:b'):
            self.assertEqual(self.invoke(recovery=target), 2, target)
        self.recovery.mkdir()
        self.assertEqual(self.invoke(), 2)
        self.assertEqual(self.invoke(install=Path('.')), 2)
        self.archive = self.archive.rename(self.app / self.archive.name)
        self.assertEqual(self.invoke(recovery=self.root / 'new'), 2)

    def test_malicious_paths_and_private_files_even_if_archive_digest_matches(self):
        before = self.snapshot(self.app)
        for name in self.private | {'assets/../LICENSE', 'src/test.py', 'assets/terms.json:stream',
                                    'nul.pyd', 'playwright/driver/extra.txt', 'foo~1.dll',
                                    'ctranslate2/cudnn64_9.dll', 'assets/TERMS.json', 'assets./a',
                                    'gpu/extra.dll', 'a\\b', 'C:/python314.dll'}:
            with self.subTest(name=name):
                self.package('HoshiRadio/' + name)
                self.assertEqual(self.invoke(), 2)
        link = zipfile.ZipInfo('HoshiRadio/_uuid.pyd')
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        for name in (link, 'other/_extra.pyd', '/_extra.pyd'):
            self.package(name)
            self.assertEqual(self.invoke(), 2)
        self.assertEqual(self.snapshot(self.app), before)

    @windows
    def test_extra_stream_prevents_any_move(self):
        Path(str(self.app / 'LICENSE') + ':extra').write_bytes(b'private')
        self.assertEqual(self.invoke('--apply'), 2)
        self.assertFalse(self.recovery.exists())
        self.assertTrue((self.app / tool.EXE).exists())

    @windows
    def test_running_or_locked_or_linked_file_aborts_before_first_move(self):
        self.stopped.side_effect = [None, ValueError('busy')]
        self.assertEqual(self.invoke('--apply'), 2)
        self.stopped.side_effect = None
        path = self.app / 'assets/terms.json'
        with path.open('rb'):
            self.assertEqual(self.invoke('--apply'), 2)
        os.link(path, self.root / 'another')
        self.assertEqual(self.invoke('--apply'), 2)
        self.assertFalse(self.recovery.exists())
        self.assertTrue((self.app / tool.EXE).exists())

    @windows
    def test_destination_conflict_rolls_back_prior_moves_without_overwriting(self):
        before = self.snapshot(self.app)
        conflict = self.recovery / 'LICENSE'
        original = tool.move
        calls = []

        def collide(stream, destination):
            calls.append(destination)
            if destination == conflict:
                destination.write_bytes(b'new')
            original(stream, destination)

        with patch.object(tool, 'move', collide):
            self.assertEqual(self.invoke('--apply'), 2)
        self.assertEqual(calls, [self.recovery / tool.EXE, conflict, self.app / tool.EXE])
        self.assertEqual(self.snapshot(self.app), before)
        self.assertEqual(self.snapshot(self.recovery), {'LICENSE': b'new'})


if __name__ == '__main__':
    unittest.main()
