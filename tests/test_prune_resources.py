"""Only temporary synthetic installations are ever passed to the maintenance tool."""
from contextlib import redirect_stderr, redirect_stdout
import hashlib
import importlib.util
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


script = Path(__file__).resolve().parents[1] / 'scripts' / 'prune_resources.py'
spec = importlib.util.spec_from_file_location('prune_resources', script)
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)


class ResourceRetention(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.current, self.previous, self.old = '3.10.0', '3.9.1.10', '3.9.1.9'
        self.args = ['--root', str(self.root), '--current', self.current, '--previous', self.previous]
        self.apply = ['--apply', '--confirm-handoff']
        self.expected = tool.manifests()
        self.assertEqual({k: len(v) for k, v in self.expected.items()}, {'model': 5, 'gpu': 12})
        for group in self.expected.values():
            for name in group:
                group[name] = hashlib.sha256(name.encode()).hexdigest()
        for version in (self.current, self.previous, self.old):
            self.install(version)
        self.enterContext(patch.object(tool, 'manifests', return_value=self.expected))
        self.enterContext(patch.object(tool, 'local_disk'))
        self.stopped = self.enterContext(patch.object(tool, 'stopped'))
        self.enterContext(patch.object(tool, 'check_exe', self.fixture_exe))

    def folder(self, version):
        return self.root / ('HoshiRadio-' + version)

    def install(self, version):
        folder = self.folder(version)
        folder.mkdir()
        (folder / 'HoshiRadio.exe').write_text(version, encoding='ascii')
        for group, hashes in self.expected.items():
            (folder / group).mkdir()
            for name in hashes:
                (folder / group / name).write_bytes(name.encode())
        return folder

    @staticmethod
    def fixture_exe(path, version):
        if path.read_text('ascii') != version:
            raise ValueError('fixture version')

    def invoke(self, *flags, args=None):
        self.output = io.StringIO()
        with redirect_stdout(self.output), redirect_stderr(self.output):
            return tool.main([*(args or self.args), *flags])

    def snapshot(self):
        return {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob('*') if p.is_file()}

    def test_preview_is_read_only_and_confirmation_needs_both_flags(self):
        before = self.snapshot()
        self.assertEqual(self.invoke(), 0)
        self.assertIn(self.old + ' gpu 可清理', self.output.getvalue())
        for flag in self.apply + ['--app']:
            with self.assertRaises(SystemExit):
                self.invoke(flag)
        self.assertEqual(self.snapshot(), before)

    def test_wrong_order_ambiguous_versions_and_wrong_root_refused(self):
        for current, previous in [(self.previous, self.current), (self.current, self.old),
                                  (self.current, self.current), ('../3.10.0', self.previous)]:
            args = self.args[:3] + [current, '--previous', previous]
            self.assertEqual(self.invoke(args=args), 2)
        for root in ('.', self.root.anchor, self.root / '..' / self.root.name):
            self.assertEqual(self.invoke(args=['--root', str(root), *self.args[2:]]), 2)
        self.install('3.10.0.0')
        self.assertEqual(self.invoke(), 2)

    def test_no_plan_when_either_release_is_untrusted(self):
        for version, key in [(self.previous, 'model/model.bin'), (self.current, 'gpu/cudnn64_9.dll'),
                             (self.current, 'HoshiRadio.exe')]:
            path = self.folder(version) / key
            original = path.read_bytes()
            path.write_bytes(b'bad')
            self.assertEqual(self.invoke(), 2)
            self.assertNotIn('可清理', self.output.getvalue())
            path.write_bytes(original)

    def test_unexpected_files_mismatch_and_hard_links_skip_whole_group(self):
        old = self.folder(self.old)
        (old / 'model/note.txt').write_bytes(b'private')
        (old / 'gpu/cudnn64_9.dll').write_bytes(b'other build')
        self.assertEqual(self.invoke(), 1)
        self.assertNotIn('可清理', self.output.getvalue())
        self.assertNotIn('note.txt', self.output.getvalue())
        (old / 'model/note.txt').unlink()
        os.link(old / 'model/model.bin', old / 'copy.bin')
        self.assertEqual(self.invoke(), 1)
        self.assertNotIn('可清理', self.output.getvalue())

    def test_linked_directory_rejected(self):
        old = self.folder(self.old)
        (old / 'model').rename(old / 'private')
        try:
            (old / 'model').symlink_to(old / 'private', target_is_directory=True)
        except OSError:
            # Creating a symlink can require Windows Developer Mode.
            if os.name != 'nt':
                raise
            import _winapi
            _winapi.CreateJunction(str(old / 'private'), str(old / 'model'))
        self.assertEqual(self.invoke(), 1)
        self.assertNotIn(self.old + ' model 可清理', self.output.getvalue())
        self.assertTrue((old / 'private/model.bin').is_file())

    def test_running_or_unknown_process_state_never_modifies_files(self):
        before = self.snapshot()
        self.stopped.side_effect = OSError()
        self.assertEqual(self.invoke(*self.apply), 2)
        self.assertEqual(self.snapshot(), before)

    def test_absent_and_empty_old_folders_are_idempotent_but_exe_is_required(self):
        old = self.folder(self.old)
        for group in ('model', 'gpu'):
            for file in (old / group).iterdir():
                file.unlink()
            (old / group).rmdir()
        for _ in range(2):
            self.assertEqual(self.invoke(), 0)
            self.assertNotIn('可清理', self.output.getvalue())
        (old / 'model').mkdir()
        self.assertEqual(self.invoke(), 0)
        self.assertNotIn('可清理', self.output.getvalue())
        (old / 'HoshiRadio.exe').unlink()
        self.assertEqual(self.invoke(), 1)

    @unittest.skipUnless(os.name == 'nt', 'Windows file disposition')
    def test_apply_repeated_preserves_all_other_data_and_installations(self):
        for version in ('3.9.1.1-backup', '03.9.1', '3.9.1.1.0'):
            self.install(version)
        old = self.folder(self.old)
        for item in ('lessons/a/audio.wav', 'profiles365/a/test', 'assets/model.bin',
                     '收藏.sqlite3', '自定义词库.tsv', 'credentials', 'model-copy/model.bin'):
            (old / item).parent.mkdir(parents=True, exist_ok=True)
            (old / item).write_bytes(b'fixture')
        expected = {p: b for p, b in self.snapshot().items() if (self.root / p).parent not in
                    (old / 'model', old / 'gpu')}
        for _ in range(2):
            self.assertEqual(self.invoke(*self.apply), 0, self.output.getvalue())
            self.assertEqual(self.snapshot(), expected)
            self.assertTrue((old / 'model').is_dir())
            self.assertTrue((old / 'gpu').is_dir())

    @unittest.skipUnless(os.name == 'nt', 'Windows file disposition')
    def test_busy_group_and_extra_stream_stay_untouched(self):
        old = self.folder(self.old)
        stream = old / 'model/model.bin:private'
        stream.write_bytes(b'fixture')
        before = self.snapshot()
        with (old / 'gpu/cudnn64_9.dll').open('rb'):
            self.assertEqual(self.invoke(*self.apply), 1)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(stream.read_bytes(), b'fixture')

    @unittest.skipUnless(os.name == 'nt', 'Windows file disposition')
    def test_error_cancels_pending_group_deletion(self):
        before = self.snapshot()
        mark = tool.mark
        attempts = []

        def fail_second(file, delete):
            attempts.append(delete)
            if len(attempts) == 2:
                raise OSError()
            mark(file, delete)

        with patch.object(tool, 'mark', fail_second):
            self.assertEqual(self.invoke(*self.apply), 2)
        self.assertEqual(attempts, [True, True, False])
        self.assertEqual(self.snapshot(), before)
