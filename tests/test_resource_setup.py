"""Exercise first-run setup in an empty folder, without real model downloads."""
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.request import Request

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import resource_setup as setup


class ReleaseManifest(unittest.TestCase):
    def test_empty_offline_installation(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(setup, '_download') as get:
            root = Path(temp) / '尚未安装'
            report = setup.check(root)
            self.assertFalse(root.exists())
            self.assertFalse(report.warnings)
            self.assertEqual(len(report.asr_issues), 5)
            self.assertEqual(len(report.issues('gpu')), 12)
            self.assertEqual(report.required_bytes, 1621665983)
            self.assertEqual(report.download_bytes, setup.ASR_BYTES)
            self.assertEqual(set(report.missing), set(setup._SIZES))
            get.assert_not_called()

    def test_source_is_pinned_and_redirects_are_restricted(self):
        with patch.object(setup, 'build_opener') as opener:
            setup._download('model/config.json')
            url = opener.return_value.open.call_args.args[0]
            self.assertRegex(url, r'^https://huggingface\.co/dropbox-dash/faster-whisper-large-v3-turbo/'
                                  r'resolve/[0-9a-f]{40}/config\.json$')
        redirect = setup._HubRedirect()
        req = Request(url)
        for bad in ('http://huggingface.co/model', 'https://hf.co.example.invalid/file',
                    'https://example.invalid@cdn.hf.co/file', 'file:///example'):
            with self.subTest(url=bad), self.assertRaises(setup.ResourceError):
                redirect.redirect_request(req, None, 302, '', {}, bad)
        target = 'https://cdn.hf.co/file'
        self.assertEqual(redirect.redirect_request(req, None, 302, '', {}, target).full_url, target)


class LocalSetup(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / '新程序'
        self.old = Path(tmp.name) / '旧程序'
        self.manifests = Path(tmp.name) / 'scripts'
        for folder in (self.root, self.old, self.manifests):
            folder.mkdir()
        self.data = {key: ('mock:' + key).encode() for key in setup._SIZES}
        self.asr = setup._GROUPS['asr']
        self.gpu = setup._GROUPS['gpu']
        for name, gpu in [('models.json', False), ('gpu.json', True)]:
            hashes = {k: hashlib.sha256(v).hexdigest() for k, v in self.data.items()
                      if (k in self.gpu) == gpu}
            (self.manifests / name).write_text(json.dumps(hashes), encoding='ascii')
        self.enterContext(patch.object(setup, '_MANIFESTS', self.manifests))
        self.enterContext(patch.object(setup, '_SIZES', {k: len(v) for k, v in self.data.items()}))
        self.enterContext(patch.object(setup, '_verified', {}))
        self.get = self.enterContext(patch.object(setup, '_download', side_effect=self.stream))

    def stream(self, key):
        return io.BytesIO(self.data[key])

    def place(self, root, keys):
        for key in keys:
            path = root / key
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(self.data[key])

    def test_same_size_damage_requires_hash_check(self):
        self.place(self.root, self.asr)
        key = self.asr[2]
        path = self.root / key
        path.write_bytes(b'X' * len(self.data[key]))
        self.assertTrue(setup.present(self.root))
        report = setup.check(self.root)
        self.get.assert_not_called()
        self.assertEqual(report.invalid, (key,))
        self.assertEqual(report.download_bytes, len(self.data[key]))
        events = []
        report = setup.prepare(self.root, progress=lambda *event: events.append(event))
        self.assertTrue(report.asr_ready)
        self.assertFalse(report.ocr_ready or report.vocal_ready or report.gpu_ready)
        self.assertEqual(report.download_bytes, 0)
        self.get.assert_called_once_with(key)
        self.assertEqual(path.read_bytes(), self.data[key])
        self.assertIn(('下载', key, len(self.data[key]), len(self.data[key])), events)

    def test_transcription_guard_reuses_checks_but_not_changed_files(self):
        self.place(self.root, self.asr)
        key = self.asr[-1]
        path = self.root / key
        with patch.object(setup, '_stream', wraps=setup._stream) as read:
            self.assertTrue(setup.check(self.root).asr_ready)
            self.assertEqual(read.call_count, 5)
            setup.verify_asr(self.root)
            setup.verify_asr(self.root)
            self.assertEqual(read.call_count, 5)
            before = path.stat()
            path.write_bytes(b'X' * len(self.data[key]))
            os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns + 2_000_000_000))
            with self.assertRaisesRegex(setup.ResourceError, 'vocabulary.json.*设置 → 识别资源'):
                setup.verify_asr(self.root)
            self.assertEqual(read.call_count, 6)
            self.place(self.root, [key])
            setup.verify_asr(self.root)
            self.assertEqual(read.call_count, 7)
            setup.check(self.root)
            self.assertEqual(read.call_count, 12)
        self.get.assert_not_called()

    def test_transcription_guard_checks_identity_even_with_identical_timestamp(self):
        self.place(self.root, self.asr)
        setup.verify_asr(self.root)
        key = self.asr[1]
        path = self.root / key
        before = path.stat()
        new = path.with_suffix('.replacement')
        new.write_bytes(b'X' * len(self.data[key]))
        os.utime(new, ns=(before.st_atime_ns, before.st_mtime_ns))
        new.replace(path)
        with self.assertRaisesRegex(setup.ResourceError, 'model.bin.*校验未通过'):
            setup.verify_asr(self.root)
        self.get.assert_not_called()

    def test_transcription_guard_changes_folder_and_requires_tokenizer(self):
        self.place(self.root, self.asr)
        self.place(self.old, self.asr)
        setup.verify_asr(self.root)
        with patch.object(setup, '_stream', wraps=setup._stream) as read:
            setup.verify_asr(self.old)
            self.assertEqual(read.call_count, 5)
        (self.old / 'model/tokenizer.json').unlink()
        with self.assertRaisesRegex(setup.ResourceError, 'tokenizer.json.*缺失.*设置 → 识别资源'):
            setup.verify_asr(self.old)
        self.get.assert_not_called()

    def test_transcription_guard_respects_stop_even_after_a_cached_success(self):
        self.place(self.root, self.asr)
        stop = threading.Event()
        original = setup._stream

        def interrupt(*args):
            stop.set()
            return original(*args)

        with patch.object(setup, '_stream', side_effect=interrupt), self.assertRaises(InterruptedError):
            setup.verify_asr(self.root, stop=stop)
        self.assertFalse(setup._verified)
        stop.clear()
        setup.verify_asr(self.root, stop=stop)
        stop.set()
        with self.assertRaises(InterruptedError):
            setup.verify_asr(self.root, stop=stop)
        self.get.assert_not_called()

    def test_interruption_preserves_completed_files_and_retry_skips_them(self):
        def offline(key):
            if key == self.asr[2]:
                raise OSError('private-test-address')
            return self.stream(key)

        self.get.side_effect = offline
        with self.assertRaises(setup.ResourceError) as exc:
            setup.prepare(self.root)
        self.assertIn(self.asr[2], str(exc.exception))
        self.assertNotIn('private-test-address', str(exc.exception))
        self.assertEqual(setup.check(self.root).asr_issues, self.asr[2:])
        self.get.reset_mock()
        self.get.side_effect = self.stream
        self.assertTrue(setup.prepare(self.root).asr_ready)
        self.assertEqual([c.args[0] for c in self.get.call_args_list], list(self.asr[2:]))
        self.get.reset_mock()
        self.assertTrue(setup.prepare(self.root).asr_ready)
        self.get.assert_not_called()

    def test_bad_download_never_replaces_existing_file(self):
        key = self.asr[0]
        path = self.root / key
        path.parent.mkdir()
        path.write_bytes(b'original')
        for data in (b'', self.data[key] + b'!', b'X' * len(self.data[key])):
            with self.subTest(size=len(data)):
                self.get.side_effect = lambda k: io.BytesIO(data)
                with self.assertRaises(setup.ResourceError):
                    setup.prepare(self.root)
                self.assertEqual(path.read_bytes(), b'original')
                self.assertEqual(list(path.parent.iterdir()), [path])

    def test_cancellation_during_check_and_download(self):
        stop = threading.Event()
        stop.set()
        with self.assertRaises(InterruptedError):
            setup.check(self.root, stop=stop)
        stop.clear()

        def cancel(phase, key, done, total):
            if phase == '下载' and done > 0:
                stop.set()

        with self.assertRaises(InterruptedError):
            setup.prepare(self.root, progress=cancel, stop=stop)
        self.assertFalse(list((self.root / 'model').iterdir()))
        self.assertEqual(self.get.call_count, 1)

    def test_space_is_checked_before_network(self):
        with patch.object(setup.shutil, 'disk_usage', return_value=SimpleNamespace(free=1)):
            with self.assertRaisesRegex(setup.ResourceError, '空间不足'):
                setup.prepare(self.root)
        self.assertFalse(list(self.root.iterdir()))
        self.get.assert_not_called()

    def test_local_import_is_allowlisted_and_gpu_is_opt_in(self):
        self.place(self.old, self.data)
        for name in ('lessons/sample', '自定义词库.tsv', 'gpu/unknown.dll', 'scripts/gpu.json'):
            path = self.old / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(b'ignore')
        report = setup.prepare(self.root, source=self.old)
        self.assertTrue(report.asr_ready and report.ocr_ready and report.vocal_ready)
        self.assertFalse(report.gpu_ready)
        self.assertFalse((self.root / 'gpu').exists())
        report = setup.prepare(self.root, source=self.old, gpu=True)
        self.assertTrue(report.gpu_ready)
        self.assertFalse(report.warnings or report.invalid or report.missing)
        files = {p.relative_to(self.root).as_posix(): p.read_bytes()
                 for p in self.root.rglob('*') if p.is_file()}
        self.assertEqual(files, self.data)
        self.get.assert_not_called()

    def test_incomplete_source_never_triggers_network(self):
        self.place(self.old, self.asr[:2])
        report = setup.prepare(self.root, source=self.old)
        self.assertEqual(report.asr_issues, self.asr[2:])
        with self.assertRaises(setup.ResourceError):
            setup.prepare(self.root, gpu=True)
        self.get.assert_not_called()

    def test_bad_optional_files_do_not_block_transcription(self):
        self.place(self.old, self.data)
        for key in (self.gpu[0], setup._GROUPS['ocr'][0], setup._GROUPS['vocal'][0]):
            (self.old / key).write_bytes(b'X' * len(self.data[key]))
        report = setup.prepare(self.root, source=self.old, gpu=True)
        self.assertTrue(report.asr_ready)
        self.assertFalse(report.ocr_ready or report.gpu_ready or report.vocal_ready)
        self.assertEqual(len(report.warnings), 3)
        self.assertFalse((self.root / self.gpu[0]).exists())
        self.get.assert_not_called()

    def test_missing_gpu_manifest_and_untrusted_model_key(self):
        (self.manifests / 'gpu.json').unlink()
        self.place(self.old, self.data)
        report = setup.prepare(self.root, source=self.old, gpu=True)
        self.assertTrue(report.asr_ready)
        self.assertTrue(report.warnings)
        self.assertFalse((self.root / 'gpu').exists())
        path = self.manifests / 'models.json'
        data = json.loads(path.read_bytes())
        data['../extra'] = '0' * 64
        path.write_text(json.dumps(data), encoding='ascii')
        with self.assertRaises(setup.ResourceError):
            setup.prepare(self.root)
        self.get.assert_not_called()

    def test_redirected_resource_directory_is_not_written(self):
        with patch.object(Path, 'is_junction', lambda p: p.name == 'model'):
            with self.assertRaisesRegex(setup.ResourceError, '目标路径'):
                setup.prepare(self.root)
        self.assertFalse(list(self.root.iterdir()))
        self.get.assert_not_called()


if __name__ == '__main__':
    unittest.main()
