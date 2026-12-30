"""Only disposable libraries, generated WAVs and fake recognizers are used."""
from pathlib import Path
import shutil
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import test_library as fixtures
import analysis465 as analysis
import recording
import resume_ai465 as ai
from relocate_tasks import adapt_tasks
from resume353 import stamp
import taskstore465 as store


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class MoveTasks(fixtures.Fixtures):
    def setUp(self):
        super().setUp()
        self.new = Path(self.enterContext(tempfile.TemporaryDirectory())) / '新库'
        self.source = self.home / '下载视频' / '测试.wav'
        self.source.parent.mkdir()
        shutil.copyfile(self.folder / 'audio.wav', self.source)
        self.window = SimpleNamespace(study_home=self.new, lesson_dir=None, vocal_available=False)
        self.enterContext(patch('socket.socket.connect', side_effect=AssertionError('offline')))

    def interrupt(self, ocr=False):
        opts = ('cpu', False, False, .7 if ocr else None)
        key, data = analysis.register(self.home, str(self.source), opts, not ocr, False, 0)
        lesson = self.home / 'lessons' / data['lesson']
        lesson.mkdir(parents=True)
        shutil.copyfile(self.source, lesson / 'audio.wav')
        lines = [[0, 1, '一', False], [1, 2, '二', False]]
        if ocr:
            fixtures.write(lesson / 'turbo10.json', lines)
            info = self.source.stat()
            identity = stamp([str(self.source), info.st_mtime_ns, info.st_size, lines, .7, False])
            fixtures.write(lesson / 'ocr353.json', dict(key=identity, hints=['第一']))
        else:
            wav = (lesson / 'audio.wav').stat()
            identity = stamp([wav.st_size, wav.st_mtime_ns, 'turbo10'])
            fixtures.write(lesson / 'asr353.json', dict(key=identity, frame=16000, rows=lines[:1]))
        emit = analysis.observer(self.home, (key, data), lambda *_: None)
        emit('analysis_progress', ('中文字幕' if ocr else '日语识别', 1, 2, 2))
        return lesson

    def move(self):
        before = (self.home / store.FILE).read_bytes()
        shutil.copytree(self.home, self.new)
        adapt_tasks(self.home, self.new)
        self.assertEqual(before, (self.home / store.FILE).read_bytes())
        (pair,) = store.records(self.new).items()
        return pair

    def test_asr_preserves_original_lesson_and_frame(self):
        old = self.interrupt()
        key, data = self.move()
        self.assertNotIn(str(self.home), data['source'])
        self.assertEqual(data['lesson'], old.name)
        self.assertEqual(analysis.describe(self.window, key, data)[2:], (True, True))
        self.assertEqual(analysis.register(self.new, data['source'], ('cpu', False, False, None),
                                          True, False, 0, recovery=('asr', data)), (key, data))
        with patch('recording.decode', side_effect=AssertionError('reuse wav')), \
                patch('recording.analyze', side_effect=lambda *args: args[-1].rows):
            wav, lines, _ = recording.prepare(data['source'], threading.Event(), lambda *_: None,
                                              device='cpu', recovery='asr', home=self.new,
                                              recovery_lesson=data['lesson'])
        self.assertEqual(wav.parent, self.new / 'lessons' / old.name)
        self.assertEqual(lines[0][2], '一')

    def test_ocr_key_changes_and_second_move_still_resumes(self):
        old = self.interrupt(ocr=True)
        draft = (old / 'ocr353.json').read_bytes()
        key, data = self.move()
        self.assertEqual(draft, (old / 'ocr353.json').read_bytes())
        self.assertNotEqual(draft, (self.new / 'lessons' / old.name / 'ocr353.json').read_bytes())
        self.assertEqual(analysis.describe(self.window, key, data)[2:], (True, True))
        another = self.new.parent / '第二处'
        shutil.copytree(self.new, another)
        adapt_tasks(self.new, another)
        (pair,) = store.records(another).items()
        self.window.study_home = another
        self.assertEqual(analysis.describe(self.window, *pair)[2:], (True, True))
        with patch('study.Reader'), patch('study.subtitles', return_value=['第二']) as subtitles:
            recording.run(pair[1]['source'], threading.Event(), lambda *_: None, 'cpu', False,
                          top=.7, home=another, recovery='ocr', recovery_lesson=old.name)
        self.assertEqual(subtitles.call_args.args[1], [[1, 2, '二', False]])

    def test_invalid_checkpoint_cannot_reuse_previous_drive(self):
        old = self.interrupt()
        (old / 'asr353.json').write_bytes(b'{}')
        key, data = self.move()
        self.assertNotIn(str(self.home), data['source'])
        self.assertEqual(analysis.describe(self.window, key, data)[2:], (False, False))

    def test_full_relocation_with_account_and_guest_recovery(self):
        from test_migrate_install import ACCOUNT, migration, put
        from release_old469 import stamp as file_stamp
        from storage_paths import study_root
        put(self.home / 'HoshiRadio.exe')
        folder = self.interrupt(ocr=True)
        fixtures.write(folder / 'course35.json', {'source': str(self.source)})
        guest = self.home
        self.home = guest / ACCOUNT
        self.source = self.home / '下载视频' / '账号.wav'
        self.source.parent.mkdir(parents=True)
        shutil.copyfile(self.folder / 'audio.wav', self.source)
        self.interrupt()
        receipt = {}
        migration.relocate_study(guest, guest, self.new, receipt=receipt)
        self.assertEqual(study_root(guest), self.new)
        for path in (Path(store.FILE), ACCOUNT / store.FILE, folder.relative_to(guest) / 'ocr353.json'):
            self.assertEqual(receipt[path], (file_stamp(guest / path), file_stamp(self.new / path)))
            self.assertNotEqual(receipt[path][0][-1], receipt[path][1][-1])
        for home in (self.new, self.new / ACCOUNT):
            ((key, data),) = store.records(home).items()
            self.assertEqual(Path(data['source']).parent, home / '下载视频')
            self.window.study_home = home
            self.assertEqual(analysis.describe(self.window, key, data)[2:], (True, True))
            self.window.study_home = self.new if home != self.new else self.new / ACCOUNT
            self.assertFalse(analysis.describe(self.window, key, data)[2])

    def test_ai_plan_revalidates_context_and_keeps_the_scope(self):
        from notes355 import DEPTHS
        rows = [('0|こんにちは。', 'こんにちは！', '你好。', False), ('4|ご飯を食べた。', 'ご飯を食べた。', '吃饭了。', False)]
        data = dict(lesson=self.folder.name, feature='单句', depth=next(iter(DEPTHS)), rows='01',
                    params='a' * 64, source=ai._identity(self.folder, rows))
        key = 'ai-' + ai._digest(data)
        self.assertTrue(store.put(self.home, key, data))
        ai._check(SimpleNamespace(study_home=self.home, lesson_dir=None), key, data)
        moved, record = self.move()
        self.assertNotEqual(moved, key)
        self.assertEqual(ai._check(self.window, moved, record)[1], [0])

    def test_unrelated_destination_record_stops(self):
        self.interrupt()
        shutil.copytree(self.home, self.new)
        (self.new / store.FILE).unlink()
        with self.assertRaises(ValueError):
            adapt_tasks(self.home, self.new)
