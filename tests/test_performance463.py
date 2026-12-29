"""Cache operation counts and invariants, not wall-clock thresholds."""
from concurrent.futures import ThreadPoolExecutor
import os
import shutil
from threading import Event
from unittest.mock import patch

import test_library as library
import courses
import examples352 as examples
import knowledge430 as knowledge


class Catalog(library.Fixtures):
    def setUp(self):
        super().setUp()
        self.second = self.folder.with_name('2' * 20)
        shutil.copytree(self.folder, self.second)
        for i, folder in enumerate((self.folder, self.second)):
            courses.write(folder / 'course35.json', dict(title='节目', updated=i, learned=['a']))
        self.index = knowledge.Index(self.home)
        self.stop = Event()

    def results(self, query='ご飯', scope=9):
        entries, skipped = self.index.scan(self.stop)
        self.assertEqual(skipped, 0)
        groups = self.index.programs(entries, self.stop)
        return list(examples.search(groups, query, False, self.stop, scope, index=self.index))

    def test_repeat_scans_skip_json_audio_and_signature_reads(self):
        expected = courses.programs(courses.scan(self.home)[0])
        first = self.results()
        self.assertEqual([h.entry['folder'] for h in first], [self.second, self.folder])
        with patch('courses.read', wraps=courses.read) as read, \
                patch('courses.audio_signature', wraps=courses.audio_signature) as sample, \
                patch('courses.wave.open', wraps=courses.wave.open) as header:
            entries, _ = self.index.scan()
            self.assertEqual(self.index.programs(entries), expected)
            entries[0]['learned'].append('not persisted')
            self.assertEqual(self.results(), first)
            self.assertEqual(self.index.scan()[0][0]['learned'], ['a'])
            read.assert_not_called()
            sample.assert_not_called()
            header.assert_not_called()
            courses.update_info(self.folder, {'title': '修改标题', 'updated': 3})
            read.reset_mock()
            newer = self.results()
            self.assertEqual(newer[0].entry['display_title'], '修改标题')
            self.assertEqual(read.call_count, 2)
            self.assertEqual(header.call_count, 1)
            sample.assert_not_called()
            self.index.clear()
            self.assertEqual(self.results(), newer)
            self.assertEqual(sample.call_count, 2)

    def test_new_file_identity_even_with_same_size_and_mtime(self):
        first, _ = self.results()
        path = self.second / 'turbo10.json'
        st = path.stat()
        courses.write(path, [[0, 3, 'こんにちは。', False], [4, 8, 'ご飯を食べる。', False]])
        self.assertEqual(path.stat().st_size, st.st_size)
        os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
        newer, _ = self.results()
        self.assertEqual(newer.text, 'ご飯を食べる。')
        with self.assertRaises(ValueError):
            examples.validate(first, None, location=True)
        path = self.second / 'audio.wav'
        temp = path.with_name('other.wav')
        shutil.copy2(path, temp)
        temp.replace(path)
        with patch('courses.audio_signature', wraps=courses.audio_signature) as sample:
            self.assertEqual(len(self.results()), 2)
            sample.assert_called_once_with(self.second)
        with self.assertRaises(ValueError):
            examples.validate(newer, None, location=True)

    def test_selector_notes_and_timeline_invalidate_independently(self):
        old, _ = self.results('饭', 2)
        courses.write(self.second / 'ocr-precise-0.7.json', ['您好。', '中餐。'])
        before, _ = self.results('饭', 2)
        courses.update_info(self.second, {'ocr': 'ocr-precise-0.7.json'})
        for stale in (old, before):
            with self.assertRaises(ValueError):
                examples.validate(stale, None, location=True)
        hit, = self.results('中餐', 2)
        self.assertEqual(hit.entry['folder'], self.second)
        courses.write(self.second / 'notebook35.json', {hit.key: {'notes': {hit.text: '之前的讲解'}}})
        previous, = self.results('之前', 10)
        with patch('knowledge430.read', wraps=knowledge.read) as read:
            self.assertEqual(self.results('之前', 10), [previous])
            read.assert_not_called()
        courses.write(self.second / 'notebook35.json', {hit.key: {'notes': {hit.text: '新版讲解'}}})
        self.assertFalse(self.results('之前', 10))
        self.assertEqual(len(self.results('新版', 10)), 1)
        rows = [[1, 2, '講座', False, '课', '1|講座']]
        timeline = self.second / 'timeline351.json'
        courses.write(timeline, dict(rows=rows, original=rows, undo=[]))
        self.assertEqual(self.index.scan()[0][0]['count'], 1)
        self.assertEqual(len(self.results('講座')), 1)
        timeline.unlink()
        self.assertEqual(self.index.scan()[0][0]['count'], 2)
        self.assertFalse(self.results('講座'))

    def test_cancellation_isolation_and_missing_directories(self):
        entries, _ = self.index.scan()
        foreign = knowledge.Index(self.home / 'other')
        self.assertEqual(foreign.scan(), ([], 0))
        self.assertFalse(foreign.programs(entries))
        self.assertIsNone(foreign.track(entries[0], self.stop))
        with patch('courses.os.scandir', side_effect=PermissionError):
            self.assertEqual(self.index.scan(), ([], 1))
        self.stop.set()
        self.assertEqual(self.index.scan(self.stop), ([], 0))
        self.assertFalse(self.index.programs(entries, self.stop))
        (self.second / 'audio.wav').unlink()
        self.assertEqual(self.index.scan(), ([entries[1]], 1))

    def test_one_invalid_summary_never_breaks_grouping_or_resurfaces_from_cache(self):
        self.assertEqual(len(self.results()), 2)
        path = self.second / 'course35.json'
        for key, bad in (('source', 4), ('source', ['bad']), ('title', 0), ('tag', {}),
                         ('position', None), ('row', []), ('learned', 0), ('updated', 'today')):
            with self.subTest(key=key):
                courses.write(path, {'title': '节目', key: bad})
                entries, skipped = self.index.scan()
                self.assertEqual(skipped, 1)
                only, = self.index.programs(entries)
                self.assertEqual(only['folder'], self.folder)
        courses.write(path, {'title': '修复'})
        self.assertEqual(len(self.results()), 2)

    def test_clear_while_worker_reads_does_not_restore_old_index(self):
        entry = self.index.scan()[0][0]
        started, release = Event(), Event()
        lines = knowledge.lines

        def delayed(*args, **kwargs):
            started.set()
            self.assertTrue(release.wait(5))
            return lines(*args, **kwargs)

        with ThreadPoolExecutor(1) as pool, patch('knowledge430.lines', side_effect=delayed):
            task = pool.submit(self.index.track, entry, self.stop)
            try:
                self.assertTrue(started.wait(5))
                self.index.clear()
            finally:
                release.set()
            self.assertIsNone(task.result(5))
        self.assertFalse(self.index._tracks)
        self.assertEqual(len(self.results()), 2)
