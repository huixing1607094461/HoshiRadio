"""Offline checks for the Windows launcher with synthetic wheels and Git blobs."""
import hashlib
import json
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import build_launcher as builder
import install_runtime as installer

MANIFEST = ROOT / 'scripts/runtime.tsv'


class RuntimePins(unittest.TestCase):
    def test_manifest_matches_windows_dependencies(self):
        rows = MANIFEST.read_text('ascii').splitlines()
        self.assertRegex(rows[0], r'^[0-9a-f]{64}\t[1-9]\d*\thttps://www\.python\.org/ftp/python/'
                                  r'(3\.14\.\d+)/python-\1-embed-amd64\.zip$')
        # The desktop runs on CPU. The build tools and optional GPU stay outside this download.
        excluded = {'altgraph', 'pefile', 'pyinstaller', 'pyinstaller_hooks_contrib',
                    'pywin32_ctypes', 'nvidia_cublas_cu12', 'nvidia_cudnn_cu12'}
        expected = {}
        for line in (ROOT / 'src/requirements.txt').read_text('utf-8').splitlines():
            if line.strip():
                name, version = line.split('==')
                name = name.lower().replace('-', '_')
                if name not in excluded:
                    expected[name] = version
        actual = {}
        for line in rows[1:]:
            self.assertRegex(line, r'^[0-9a-f]{64}\t[1-9]\d*\thttps://files\.pythonhosted\.org/packages/'
                                   r'[0-9a-f]{2}/[0-9a-f]{2}/[0-9a-f]{60}/[\w.+-]+\.whl$')
            name, version, tags = line.rsplit('/', 1)[1].split('-', 2)
            self.assertRegex(tags, r'^(?:(?:py2\.)?py3-none-(?:any|win_amd64)|'
                                   r'(?:cp314-cp314|cp3(?:[7-9]|1[0-4])-abi3)-win_amd64)\.whl$')
            self.assertNotIn(name.lower(), actual)
            actual[name.lower()] = version
        self.assertEqual(actual, expected)
        self.assertEqual(len({row.split('\t')[0] for row in rows}), len(rows))


@unittest.skipUnless(sys.version_info >= (3, 14), 'the embedded installer runs under Python 3.14')
class InstallRuntime(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix='体验 包')))
        self.cache = self.root / 'cache'
        self.cache.mkdir()
        self.rows = [MANIFEST.read_text('ascii').splitlines()[0]]

    def wheel(self, files):
        path = self.cache / f'pkg{len(self.rows)}-1-py3-none-any.whl'
        with zipfile.ZipFile(path, 'x') as archive:
            for name, data in files.items():
                archive.writestr(name, data)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        self.rows.append(f'{digest}\t{path.stat().st_size}\thttps://files.pythonhosted.org/{path.name}')
        return path

    def stage(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=self.root)))
        (root / 'scripts').mkdir()
        (root / 'scripts/runtime.tsv').write_text('\n'.join(self.rows), encoding='ascii')
        (root / 'runtime').mkdir()
        (root / 'runtime/pythonw.exe').write_bytes(b'fixture')
        return root

    def test_private_install(self):
        self.wheel({'pkg-1.data/platlib/a/a.pyd': b'lib', 'pkg-1.data/headers/a.h': b'header'})
        self.wheel({'a/a.pyd': b'lib', 'pkg-1.data/purelib/b.py': b'code'})
        (self.cache / 'unlisted.whl').write_bytes(b'ignored')
        stage = self.stage()
        installer.install(stage, self.cache)
        runtime = stage / 'runtime'
        self.assertEqual((runtime / 'Lib/site-packages/a/a.pyd').read_bytes(), b'lib')
        self.assertEqual((runtime / 'Lib/site-packages/b.py').read_bytes(), b'code')
        self.assertEqual((runtime / 'Include/pkg/a.h').read_bytes(), b'header')
        self.assertEqual((runtime / 'HoshiRadio.exe').read_bytes(), b'fixture')
        self.assertEqual((runtime / 'python314._pth').read_text('ascii').splitlines(),
                         ['python314.zip', '.', 'Lib/site-packages', '../src', '../scripts'])
        with self.assertRaises(FileExistsError):
            installer.install(stage, self.cache)

    def test_wrong_digest_or_size(self):
        path = self.wheel({'a.py': b'one'})
        for damage in (b'x' * path.stat().st_size, b''):
            path.write_bytes(damage)
            with self.assertRaisesRegex(ValueError, 'integrity'):
                installer.install(self.stage(), self.cache)

    def test_untrusted_wheel_source(self):
        self.wheel({'a.py': b'one'})
        self.rows[-1] = self.rows[-1].replace('files.pythonhosted.org', 'files.pythonhosted.org.invalid')
        with self.assertRaisesRegex(ValueError, 'invalid wheel entry'):
            installer.install(self.stage(), self.cache)

    def test_conflicting_files(self):
        self.wheel({'shared.py': b'one'})
        self.wheel({'shared.py': b'two'})
        stage = self.stage()
        with self.assertRaisesRegex(ValueError, 'conflicting'):
            installer.install(stage, self.cache)
        self.assertEqual((stage / 'runtime/Lib/site-packages/shared.py').read_bytes(), b'one')

    def test_unsafe_paths_and_links(self):
        link = zipfile.ZipInfo('link')
        link.external_attr = stat.S_IFLNK << 16
        for entry in ('../x', 'pkg.data/data/../x', 'pkg.data/custom/x', 'C:other', 'x:y',
                      'a/NUL.py', 'a./x', 'a//x', link):
            with self.subTest(entry=entry):
                self.rows = self.rows[:1]
                path = self.wheel({entry: b'bad'})
                with self.assertRaises(ValueError):
                    installer.install(self.stage(), self.cache)
                path.unlink()


class LauncherInputs(unittest.TestCase):
    def setUp(self):
        self.ocr = Path(self.enterContext(tempfile.TemporaryDirectory()))
        models = {}
        for name in builder.OCR:
            (self.ocr / Path(name).name).write_bytes(b'ocr')
            models[name] = builder.sha(b'ocr')
        self.public = builder.REQUIRED | {'src/recording.py', 'notices/component.txt'}
        self.files = dict.fromkeys(self.public, b'public')
        self.files['src/Hasu.py'] = b"APP_VERSION = '4.6.5'\n"
        self.files['scripts/models.json'] = json.dumps(models).encode()

    def snapshot(self, mode='100644'):
        blobs = {}
        tree = bytearray()
        for i, (name, data) in enumerate(self.files.items()):
            oid = f'{i:040x}'.encode()
            tree.extend(mode.encode() + b' blob ' + oid + b'\t' + name.encode() + b'\0')
            blobs[oid] = oid + f' blob {len(data)}\n'.encode() + data + b'\n'

        def output(args, *, input, env):
            if args[3] == 'rev-parse':
                return b'a' * 40
            if args[3] == 'ls-tree':
                return bytes(tree)
            self.assertEqual(args[3:], ['cat-file', '--batch'])
            return b''.join(blobs[oid] for oid in input.splitlines())

        with patch.object(builder.subprocess, 'check_output', output):
            return builder.snapshot(self.ocr, self.ocr)

    def test_only_public_inputs(self):
        for name in ('model/model.bin', 'assets/Kim_Vocal_2.onnx', 'gpu/runtime.dll', 'account-service.json',
                     'src/extra.txt', 'src/archive/helper.py', 'scripts/dev.py', 'lessons/demo/audio.wav'):
            self.files[name] = b'private'
        _, version, files = self.snapshot()
        self.assertEqual(version, '4.6.5')
        self.assertEqual(set(files), self.public | builder.OCR)
        self.assertNotIn(b'private', files.values())

    def test_reject_links_and_mismatched_ocr(self):
        with self.assertRaises(ValueError):
            self.snapshot('120000')
        next(self.ocr.iterdir()).write_bytes(b'wrong')
        with self.assertRaisesRegex(ValueError, 'OCR'):
            self.snapshot()

    def test_missing_runtime_and_case_collision(self):
        self.files['src/hasu.py'] = b'other'
        with self.assertRaises(ValueError):
            self.snapshot()
        del self.files['src/hasu.py'], self.files['scripts/runtime.tsv']
        with self.assertRaises(ValueError):
            self.snapshot()
