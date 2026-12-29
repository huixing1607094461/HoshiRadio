"""Offline GitHub metadata, redirect and atomic download checks."""
from dataclasses import replace
import hashlib
import io
import json
from pathlib import Path
import stat
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import update_service as updates


DATA = b'launcher fixture'
RELEASE = updates.Release('4.6.6', len(DATA), hashlib.sha256(DATA).hexdigest())
CDN = 'https://release-assets.githubusercontent.com/github-production-release-asset/fixture'


def metadata(version='4.6.6', pre=False):
    build = replace(RELEASE, version=version)
    return dict(tag_name='v' + version, draft=False, prerelease=pre, body='说明',
                assets=[dict(name=build.filename, browser_download_url=build.url,
                             state='uploaded', size=build.size, digest='sha256:' + build.sha256)])


class Response(io.BytesIO):
    def __init__(self, data, url=CDN, status=200, length=None):
        super().__init__(data)
        self.url, self.status = url, status
        self.headers = {} if length is None else {'Content-Length': str(length)}

    def geturl(self):
        return self.url


class Check(unittest.TestCase):
    def check(self, rows, current='4.6.5', **kwargs):
        data = json.dumps(rows).encode()
        with patch.object(updates, '_open', return_value=Response(data, updates._API)) as request:
            result = updates.check(current, **kwargs)
            request.assert_called_once_with('https://api.github.com/repos/huixing1607094461/HoshiRadio/releases?per_page=30')
            return result

    def test_numeric_order_and_channels(self):
        rows = [metadata('4.6.10.1', True), metadata('4.6.9'), metadata('4.6.10'),
                metadata('6.0.1') | {'draft': True}, metadata('5.0.0-beta')]
        result = self.check(rows)
        self.assertEqual(result.version, '4.6.10.1')
        self.assertTrue(result.prerelease)
        self.assertEqual(result.notes, '说明')
        self.assertEqual(result.page, 'https://github.com/huixing1607094461/HoshiRadio/releases/tag/v4.6.10.1')
        self.assertEqual(self.check(rows, include_prereleases=False).version, '4.6.10')
        self.assertIsNone(self.check(rows, current='4.6.10.1'))
        self.assertIsNone(self.check([metadata('4.6.5.0')]))
        self.assertIsNone(self.check([]))

    def test_noncanonical_version(self):
        for version in ('4.6', '４.6.7', '4.6.07', '4.6.0.1.1', '4.6.65536', '4.7.0/..', None):
            with self.subTest(version=version):
                self.assertIsNone(updates.version_key(version))
                with self.assertRaises(updates.UpdateError):
                    self.check([], current=version)
        self.assertEqual(updates.version_key('4.6.7'), (4, 6, 7, 0))

    def test_bad_assets_never_fall_back_to_an_older_release(self):
        for field, value in [('size', True), ('size', 0), ('size', updates._MAX_EXE + 1),
                             ('browser_download_url', RELEASE.url + '?source=other'),
                             ('digest', '0' * 64), ('digest', 'sha256:abc'), ('digest', None),
                             ('state', 'new'), ('name', 'other.exe')]:
            with self.subTest(field=field, value=value):
                row = metadata()
                row['assets'][0][field] = value
                with self.assertRaises(updates.UpdateError):
                    self.check([row, metadata('4.6.5.1')])
        row = metadata()
        row['assets'] *= 2
        with self.assertRaises(updates.UpdateError):
            self.check([row])

    def test_bad_metadata_and_wrong_origin(self):
        for result in (Response(b'[]'), Response(b'{}', updates._API), Response(b'?', updates._API),
                       Response(b'[]', updates._API, 206), Response(b'[]' + b' ' * updates._MAX_JSON, updates._API)):
            with patch.object(updates, '_open', return_value=result), self.assertRaises(updates.UpdateError):
                updates.check('4.6.5')
        with patch.object(updates, '_open', side_effect=HTTPError('private', 429, '', {}, None)):
            with self.assertRaisesRegex(updates.UpdateError, '限制'):
                updates.check('4.6.5')

    def test_restricted_redirects(self):
        handler = updates._Redirect()
        req = Request(RELEASE.url)
        self.assertEqual(handler.redirect_request(req, None, 302, '', {}, CDN).full_url, CDN)
        for target in ('https://github.com/other', 'file:///wrong', 'https://objects.githubusercontent.com:80/a',
                       'http://objects.githubusercontent.com/a', 'https://objects.githubusercontent.com.invalid/a',
                       'https://user@objects.githubusercontent.com/a'):
            with self.subTest(target=target), self.assertRaises(updates.UpdateError):
                handler.redirect_request(req, None, 302, '', {}, target)
        with self.assertRaises(updates.UpdateError):
            handler.redirect_request(Request(updates._API), None, 302, '', {}, CDN)


class Download(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory())) / '待 更新'
        self.target = self.directory / RELEASE.filename
        self.request = self.enterContext(patch.object(updates, '_open'))
        self.request.return_value = Response(DATA, length=len(DATA))

    def test_success_reuse_and_revalidate_after_change(self):
        progress = []
        path = updates.download(RELEASE, self.directory, progress=lambda n, total: progress.append((n, total)))
        self.assertEqual(path, self.target)
        self.assertEqual(progress, [(0, len(DATA)), (len(DATA), len(DATA))])
        self.assertTrue(updates.verify(RELEASE, path))
        self.assertEqual(updates.download(RELEASE, self.directory), path)
        self.request.assert_called_once_with(RELEASE.url)
        path.write_bytes(b'x' * len(DATA))
        self.assertFalse(updates.verify(RELEASE, path))
        self.request.return_value = Response(DATA)
        self.assertEqual(updates.download(RELEASE, self.directory).read_bytes(), DATA)
        self.assertEqual(self.request.call_count, 2)

    def test_failed_download_preserves_previous_file(self):
        self.directory.mkdir()
        self.target.write_bytes(b'old')
        for result in (Response(DATA + b'x'), Response(DATA[:-1]), Response(b'x' * len(DATA)),
                       Response(DATA, status=206), Response(DATA, length=1), Response(DATA, url='https://invalid/')):
            self.request.return_value = result
            with self.assertRaises(updates.UpdateError):
                updates.download(RELEASE, self.directory)
            self.assertEqual(self.target.read_bytes(), b'old')
            self.assertEqual(list(self.directory.iterdir()), [self.target])

    def test_cancel_before_connection_and_during_stream(self):
        stop = threading.Event()
        stop.set()
        with self.assertRaises(InterruptedError):
            updates.check('4.6.5', stop=stop)
        with self.assertRaises(InterruptedError):
            updates.download(RELEASE, self.directory, stop=stop)
        self.request.assert_not_called()
        stop.clear()
        with patch.object(updates, '_BLOCK', 4), self.assertRaises(InterruptedError):
            updates.download(RELEASE, self.directory, progress=lambda n, total: n and stop.set(), stop=stop)
        self.assertFalse(list(self.directory.iterdir()))

    def test_unsafe_paths(self):
        with self.assertRaises(updates.UpdateError):
            updates.download(replace(RELEASE, version='../../other'), self.directory)
        attributes = SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
        with patch.object(Path, 'lstat', return_value=attributes):
            self.assertFalse(updates.safe_path(self.target))
            with self.assertRaises(updates.UpdateError):
                updates.download(RELEASE, self.directory)
        self.request.assert_not_called()

    def test_failure_does_not_expose_paths_or_query_arguments(self):
        self.request.side_effect = OSError('private-path-or-download-query')
        with self.assertRaises(updates.UpdateError) as error:
            updates.download(RELEASE, self.directory)
        self.assertNotIn('private', str(error.exception))
        self.assertFalse(list(self.directory.iterdir()))
