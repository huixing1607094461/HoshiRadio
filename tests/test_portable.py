"""A tiny local Git tree, wheel RECORD and simulated PyInstaller onedir output."""
import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import portable


def put(path, data=b'public'):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


class Portable(unittest.TestCase):
    def setUp(self):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root, self.out = tmp / 'repo', tmp / 'out'
        self.site = tmp / 'env/Lib/site-packages'
        self.enterContext(patch.object(sys, 'prefix', str(tmp / 'env')))
        self.enterContext(patch.dict(os.environ, SystemRoot=str(tmp / 'system')))
        self.exe = self.enterContext(patch.object(portable, 'check_exe'))
        self.compile_command = portable.compile_app
        self.compile = self.enterContext(patch.object(portable, 'compile_app', side_effect=self.build))
        self.public = portable.PUBLIC | {'notices/extra-LICENSE'}
        for name in self.public | {'HoshiRadio.spec', 'scripts/windows-version.txt'}:
            put(self.root / name)
        put(self.root / 'scripts/migrate_install.py', b'# embedded helper')
        put(self.root / 'src/Hasu.py', b"APP_VERSION = '4.0.2'\n")
        models = {name: hashlib.sha256(b'ocr').hexdigest() for name in portable.OCR}
        put(self.root / 'scripts/models.json', json.dumps(models).encode())
        env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
        env.update(GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull)

        def git(*args):
            return subprocess.check_output(['git', '-C', str(self.root), *args], env=env).strip()

        git('init', '-q')
        git('add', 'LICENSE', 'notices', 'src', 'assets', 'scripts', 'HoshiRadio.spec')
        git('-c', 'user.name=Test', '-c', 'user.email=test@example.org', 'commit', '-qm', 'fixture')
        self.revision = git('rev-parse', 'HEAD').decode()
        for name in portable.OCR:
            put(self.root / name, b'ocr')
        put(self.root / 'src/Hasu.py', b"APP_VERSION = '9.9.9'\n")
        put(self.root / 'scripts/migrate_install.py', b'# changed in working tree')
        git('add', 'src/Hasu.py')
        for name in ('notices/local.txt', 'account-service.json', 'model/model.bin', 'gpu/cublas.dll',
                     'assets/Kim_Vocal_2.onnx', 'lessons/test/audio.wav', 'dist/HoshiRadio/HoshiRadio.exe'):
            put(self.root / name, b'private')

    def build(self, work):
        source = work / 'source'
        self.assertEqual((source / 'scripts/migrate_install.py').read_bytes(), b'# embedded helper')
        self.assertEqual((source / 'src/Hasu.py').read_bytes(), b"APP_VERSION = '4.0.2'\n")
        self.assertFalse((source / 'notices/local.txt').exists())
        self.assertFalse((source / 'assets/Kim_Vocal_2.onnx').exists())
        self.app, self.obj = work / 'dist/HoshiRadio', work / 'obj/HoshiRadio'
        self.toc, records = [], []
        for name in sorted(self.public | portable.OCR | portable.REQUIRED | {'ctranslate2/cudnn64_9.dll'}):
            if name in portable.GENERATED:
                original = put(self.obj / name, b'generated')
            elif (source / name).is_file():
                original = source / name
            else:
                original = put(self.site / name, b'dependency')
                digest = base64.urlsafe_b64encode(hashlib.sha256(original.read_bytes()).digest()).rstrip(b'=')
                records.append(f'{name},sha256={digest.decode()},{original.stat().st_size}\n')
            put(self.app / name, original.read_bytes())
            kind = 'EXECUTABLE' if name == 'HoshiRadio.exe' else 'DATA'
            self.toc.append((name.replace('/', '\\'), str(original), kind))
        put(self.site / 'fixture-1.dist-info/RECORD', ''.join(records).encode())
        self.change()
        put(self.obj / 'COLLECT-00.toc', repr((self.toc,)).encode())

    def change(self):
        pass

    def test_compiler_uses_only_isolated_paths(self):
        with patch.dict(os.environ, PATH='untrusted-tools'), patch('subprocess.run') as run:
            self.compile_command(self.out)
        args, options = run.call_args.args[0], run.call_args.kwargs
        self.assertEqual(options['cwd'], self.out / 'source')
        self.assertNotIn('untrusted-tools', options['env']['PATH'])
        self.assertEqual(args[args.index('--workpath') + 1], str(self.out / 'obj'))
        self.assertEqual(args[args.index('--distpath') + 1], str(self.out / 'dist'))
        self.assertIn('-I', args)
        self.assertEqual(args[-1], 'HoshiRadio.spec')

    def test_committed_snapshot_only_and_no_overwrite(self):
        revision, name, digest, count = portable.portable(self.root, self.out)
        self.assertEqual((revision, name), (self.revision, 'HoshiRadio-4.0.2-portable.zip'))
        target = self.out / name
        with zipfile.ZipFile(target) as files:
            expected = {'HoshiRadio/' + key for key in self.public | portable.OCR | portable.REQUIRED}
            self.assertEqual(set(files.namelist()), expected)
            self.assertEqual(count, len(expected))
            self.assertEqual(files.read('HoshiRadio/HoshiRadio.exe'), b'generated')
            self.assertFalse(any(b'private' in files.read(key) for key in expected))
        self.exe.assert_called_once_with(self.app / 'HoshiRadio.exe', '4.0.2')
        self.assertEqual(hashlib.sha256(target.read_bytes()).hexdigest(), digest)
        sidecar = self.out / (name + '.sha256')
        self.assertEqual(sidecar.read_bytes(), f'{digest}  {name}\n'.encode())
        for item in (target, sidecar):
            with self.assertRaises(FileExistsError):
                portable.portable(self.root, self.out)
            self.assertTrue(item.exists())
            item.unlink()
        self.compile.assert_called_once()

    def test_bad_ocr_aborts_before_compilation(self):
        put(self.root / sorted(portable.OCR)[0], b'wrong')
        with self.assertRaisesRegex(ValueError, 'OCR'):
            portable.portable(self.root, self.out)
        self.compile.assert_not_called()
        self.assertEqual(list(self.out.iterdir()), [])

    def test_missing_changed_or_extra_files_fail_closed(self):
        for change in (lambda: (self.app / 'scripts/gpu.json').unlink(),
                       lambda: put(self.app / 'assets/terms.json', b'changed'),
                       lambda: put(self.app / portable.NODE, b'tampered'),
                       lambda: put(self.app / 'profiles365/guest/account365.dpapi'),
                       lambda: put(self.app / 'unlisted.dll'),
                       lambda: (self.app / 'lessons').mkdir()):
            self.change = change
            with self.subTest(change=change), self.assertRaises(ValueError):
                portable.portable(self.root, self.out)
            self.assertEqual(list(self.out.iterdir()), [])

    def test_unsafe_or_untrusted_toc_entries(self):
        for name in ('../outside', 'account-service.json', '收藏.sqlite3', 'gpu/cudnn.dll',
                     'model/model.bin', 'assets/Kim_Vocal_2.onnx', 'other.dll', 'HoshiRadio.exe'):
            self.change = lambda: self.toc.append((name, str(self.root / name), 'DATA'))
            with self.subTest(name=name), self.assertRaises(ValueError):
                portable.portable(self.root, self.out)
            self.assertEqual(list(self.out.iterdir()), [])


if __name__ == '__main__':
    unittest.main()
