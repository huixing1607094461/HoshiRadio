"""Exercise the release audit against a synthetic ZIP with stubbed PE and PYZ readers."""
from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace as Record
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import audit_portable as audit


def digest(data):
    return hashlib.sha256(data).hexdigest()


class Audit(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.root / 'private-test-name.zip'
        bundle = audit.portable
        self.project = bundle.PUBLIC | bundle.OCR | {'notices/extra-LICENSE'}
        names = self.project | bundle.REQUIRED | {'_asyncio.pyd', 'python314.dll'}
        self.contents = {name: name.encode() for name in names}
        self.reference = {n: digest(self.contents[n]) for n in self.project}
        for name in self.project:
            if name.startswith('notices/'):
                path = self.root / name
                path.parent.mkdir(exist_ok=True)
                path.write_bytes(self.contents[name])
        # Use the real ZIP and member checks against a tiny synthetic package environment.
        removal = audit.remove_portable
        self.enterContext(patch.object(removal, 'ROOT', self.root))
        self.enterContext(patch.object(removal, 'sys', Record(prefix=str(self.root / '.venv'))))
        self.enterContext(patch.object(removal, 'wheel_hashes', return_value={
            n.casefold(): digest(b) for n, b in self.contents.items()}))
        self.revision = 'a' * 40
        self.version = '4.0.2'
        self.snapshot = self.enterContext(patch.object(audit, 'subprocess')).run
        self.snapshot.return_value.stdout = json.dumps([self.revision, self.version, self.reference]).encode()

        self.pe = self.enterContext(patch('pefile.PE')).return_value.__enter__.return_value
        self.pe.FILE_HEADER.Machine = 0x8664
        self.pe.DIRECTORY_ENTRY_IMPORT = [Record(dll=b'KERNEL32.dll'), Record(dll=b'KERNEL32.dll')]
        self.pe.DIRECTORY_ENTRY_DELAY_IMPORT = [Record(dll=b'optional.dll')]
        self.pe.VS_FIXEDFILEINFO = [Record(ProductVersionMS=4 << 16, ProductVersionLS=2 << 16,
                                           FileVersionMS=4 << 16, FileVersionLS=2 << 16)]
        self.metadata = {b'OriginalFilename': b'HoshiRadio.exe', b'FileVersion': b'4.0.2',
                         b'ProductVersion': b'4.0.2'}
        self.pe.FileInfo = [[Record(StringTable=[Record(entries=self.metadata)])]]
        self.reader = self.enterContext(patch('PyInstaller.archive.readers.CArchiveReader')).return_value
        self.reader.toc = {'Hasu': (0, 0, 0, 0, 's'), 'struct': (0, 0, 0, 0, 'm'),
                           'PYZ.pyz': (0, 0, 0, 0, 'z'), 'other-data': (0, 0, 0, 0, 'x')}
        self.pyz = self.reader.open_embedded_archive.return_value
        self.pyz.toc = {'portable_ui': (), 'collections.abc': ()}

    def invoke(self, *, sha=None, success=False):
        with zipfile.ZipFile(self.path, 'w', zipfile.ZIP_DEFLATED) as package:
            for name, content in self.contents.items():
                package.writestr('HoshiRadio/' + name, content)
        before = self.path.read_bytes()
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            status = audit.main(['--zip', str(self.path), '--sha256', sha or digest(before)])
        self.assertEqual(before, self.path.read_bytes())
        self.assertNotIn('private-test-name', out.getvalue() + err.getvalue())
        if success:
            self.assertEqual((status, err.getvalue()), (0, ''))
            return json.loads(out.getvalue())
        self.assertEqual((status, out.getvalue()), (2, ''))
        self.assertIn('审计失败', err.getvalue())

    def test_manifest_binary_metadata_and_module_indexes(self):
        result = self.invoke(success=True)
        self.assertEqual(result['snapshot_commit'], self.revision)
        self.assertEqual(result['version'], self.version)
        self.assertEqual(result['zip_sha256'], digest(self.path.read_bytes()))
        self.assertEqual(result['files'], {n: digest(b) for n, b in self.contents.items()})
        self.assertEqual(result['modules'], ['Hasu', 'collections.abc', 'portable_ui', 'struct'])
        self.assertEqual(set(result['pe']), {n for n in self.contents if n.endswith(('.exe', '.dll', '.pyd'))})
        self.assertEqual(result['pe']['HoshiRadio.exe'], {
            'architecture': 'AMD64', 'imports': ['KERNEL32.dll'], 'delay_imports': ['optional.dll']})
        self.snapshot.assert_called_once()
        self.assertTrue(self.snapshot.call_args.kwargs['capture_output'])
        self.reader.extract.assert_not_called()
        self.pyz.extract.assert_not_called()

    def test_invalid_package_never_reaches_inspection(self):
        self.invoke(sha='0' * 64)
        self.contents['profiles365/private-test-name.sqlite3'] = b'private'
        self.invoke()
        self.snapshot.assert_not_called()
        self.pe.parse_data_directories.assert_not_called()

    def test_rejects_modified_assets_ocr_or_missing_notice(self):
        for name in ('assets/terms.json', 'LICENSE', *audit.portable.OCR):
            original = self.contents[name]
            self.contents[name] = b'changed'
            self.invoke()
            self.contents[name] = original
        del self.contents['notices/extra-LICENSE']
        self.invoke()
        self.pe.parse_data_directories.assert_not_called()

    def test_rejects_inconsistent_versions_and_private_diagnostics(self):
        self.metadata[b'ProductVersion'] = b'4.0.3'
        self.invoke()
        self.metadata[b'ProductVersion'] = b'4.0.2'
        self.pe.VS_FIXEDFILEINFO[0].FileVersionLS = 0
        self.invoke()
        self.snapshot.side_effect = OSError(str(self.path))
        self.invoke()

    def test_refuses_paths_in_module_or_dependency_names(self):
        self.pyz.toc['private-test-name/secret'] = ()
        self.invoke()
        self.pyz.toc = {'safe': ()}
        self.pe.DIRECTORY_ENTRY_IMPORT = [Record(dll=b'private-test-name\\bad.dll')]
        self.invoke()


if __name__ == '__main__':
    unittest.main()
