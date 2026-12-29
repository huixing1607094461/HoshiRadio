"""Only generated lesson data in disposable directories is used here."""
from dataclasses import replace
import os
from pathlib import Path
import threading
import unittest

import test_library as library
from courses import content, read, write
import cache462 as cache
from resume353 import stamp


class Cache(library.Fixtures):
    def setUp(self):
        super().setUp()
        self.primary = self.folder / 'ocr-0.7.json'
        self.copy = self.folder / 'ocr-precise-0.7.json'
        self.copy.write_bytes(self.primary.read_bytes())
        self.lines = read(self.folder / 'turbo10.json', [])
        self.hints = read(self.primary, [])
        self.asr = self.folder / 'asr353.json'
        self.ocr = self.folder / 'ocr353.json'
        self.audio = self.folder / 'audio.wav'
        self.source = self.home / '下载视频' / 'example.mp4'
        self.source.parent.mkdir()
        self.source.write_bytes(b'synthetic')
        self.info = {'ocr': self.primary.name, 'title': '示例', 'source': str(self.source)}
        write(self.folder / 'course35.json', self.info)
        audio, source = self.audio.stat(), self.source.stat()
        key = stamp([audio.st_size, audio.st_mtime_ns, 'turbo10'])
        self.transcript = dict(key=key, frame=16000 * 12, rows=self.lines)
        key = stamp([str(self.source.resolve()), source.st_mtime_ns, source.st_size, self.lines, .7, False])
        self.chinese = dict(key=key, hints=self.hints)
        write(self.asr, self.transcript)
        write(self.ocr, self.chinese)

    def test_plan_selection_and_replayable_results(self):
        existing = content(dict(self.info, folder=self.folder))
        before = {p: p.read_bytes() for p in self.home.rglob('*') if p.is_file()}
        items = cache.scan(self.home)
        self.assertEqual({item.name for item in items}, {self.copy.name, self.asr.name, self.ocr.name})
        self.assertEqual(cache.clean(self.home, ()), cache.Result(0, 0, 0))
        self.assertEqual(before, {p: p.read_bytes() for p in self.home.rglob('*') if p.is_file()})
        selected = [item for item in items if item.name != self.ocr.name]
        size = self.asr.stat().st_size + self.copy.stat().st_size
        self.assertEqual(cache.clean(self.home, selected * 2), cache.Result(2, size, 0))
        self.assertEqual(cache.clean(self.home, selected), cache.Result(0, 0, 2))
        self.assertTrue(self.ocr.exists())
        self.assertEqual(cache.clean(self.home, items), cache.Result(1, len(before[self.ocr]), 2))
        self.assertEqual(content(dict(self.info, folder=self.folder)), existing)
        for path, data in before.items():
            if path not in (self.copy, self.asr, self.ocr):
                self.assertEqual(path.read_bytes(), data)

    def test_active_or_ambiguous_work_never_selected(self):
        self.copy.write_bytes(b'["",""]')
        for asr, ocr in (
                (dict(self.transcript, frame=12), dict(self.chinese, hints=self.hints[:1])),
                (dict(self.transcript, key='0' * 64), dict(self.chinese, key='1' * 64)),
                (dict(self.transcript, extra='note'), dict(self.chinese, extra='note')),
                (dict(self.transcript, rows=self.lines[:1]), dict(self.chinese, hints=['one', 'two']))):
            write(self.asr, asr)
            write(self.ocr, ocr)
            self.assertEqual(cache.scan(self.home), ())
        for name in ('new.wav', 'stream.m4s', 'lines.json', 'other.json', 'ocr-2.0.json'):
            (self.folder / name).write_bytes(self.primary.read_bytes())
        self.assertEqual(cache.scan(self.home), ())

    def test_recheck_changes_under_same_name_and_same_length(self):
        items = cache.scan(self.home)
        replacement = self.folder / 'other.json'
        replacement.write_bytes(self.copy.read_bytes())
        stat = self.copy.stat()
        os.utime(replacement, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        replacement.replace(self.copy)
        self.source.write_bytes(b'replaced')
        stat = self.asr.stat()
        self.asr.write_bytes(self.asr.read_bytes().replace(b'192000', b'191999'))
        os.utime(self.asr, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        self.assertEqual(cache.clean(self.home, items), cache.Result(0, 0, 3))
        self.assertTrue(self.asr.exists() and self.ocr.exists() and self.copy.exists())

    def test_another_lesson_reference_and_different_profile(self):
        items = cache.scan(self.home)
        other = self.home / 'lessons' / ('a' * 20)
        other.mkdir()
        write(other / 'course35.json', {'source': str(self.copy)})
        self.assertNotIn(self.copy.name, [item.name for item in cache.scan(self.home)])
        profile = self.home / 'profiles365' / ('b' * 32)
        profile.mkdir(parents=True)
        self.assertEqual(cache.clean(profile, items), cache.Result(0, 0, 3))
        forged = replace(items[0], name='../course35.json')
        self.assertEqual(cache.clean(self.home, [forged]), cache.Result(0, 0, 1))
        self.assertEqual(cache.clean(self.home, items).skipped, 1)
        self.assertTrue(self.copy.exists())

    def test_reject_missing_main_and_linked_files(self):
        items = cache.scan(self.home)
        os.link(self.asr, self.folder / 'other.json')
        self.primary.unlink()
        self.assertEqual(cache.scan(self.home), ())
        self.assertEqual(cache.clean(self.home, items), cache.Result(0, 0, 3))
        event = threading.Event()
        event.set()
        with self.assertRaises(InterruptedError):
            cache.scan(self.home, event)
        self.assertTrue(self.copy.exists())

    @unittest.skipUnless(os.name == 'nt', 'Windows file streams')
    def test_additional_stream_blocks_cleanup(self):
        items = cache.scan(self.home)
        sidecar = Path(str(self.copy) + ':extra')
        sidecar.write_bytes(b'preserve this')
        self.assertNotIn(self.copy.name, [item.name for item in cache.scan(self.home)])
        self.assertEqual(cache.clean(self.home, items).skipped, 1)
        self.assertEqual(sidecar.read_bytes(), b'preserve this')
