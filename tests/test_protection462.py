"""Continue working in a temporary library after removing redundant lesson files."""
from pathlib import Path
import shutil
import sys
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import test_library as library
import test_resume_install as offline
import cache462
import courses
import examples352 as examples
from knowledge430 import Index
import listening423 as listening
import resume353 as resume


def duplicate(folder):
    copy = folder / 'ocr-precise-0.7.json'
    shutil.copyfile(folder / 'ocr-0.7.json', copy)
    return copy


def snapshot(home):
    return {p.relative_to(home): (p.stat().st_mtime_ns, p.read_bytes())
            for p in home.rglob('*') if p.is_file()}


class Protection(library.Fixtures):
    def test_legacy_default_ocr_search_and_listening_history(self):
        # Old lessons have no course35.json. The first OCR variant supplies the translation.
        extra = duplicate(self.folder)
        library.write(self.folder / 'notebook35.json', {'4|ご飯を食べた。': {'zh': '吃过饭了。'}})
        (self.folder / 'offset32.txt').write_text('0.25', encoding='ascii')
        index = Index(self.home)
        self.addCleanup(index.clear)
        db = self.home / '收藏.sqlite3'
        host = SimpleNamespace(study_home=self.home, lesson_dir=self.folder)
        item = listening.rate(host, listening.items(host)[0], 1)
        sound = listening.audio(host, item)

        def find(query):
            entries, skipped = courses.scan(self.home)
            self.assertEqual(skipped, 0)
            hit, = examples.search(courses.programs(entries), query, False, Event(), 2,
                                   db_path=db, index=index)
            examples.validate(hit, db, location=True)
            return hit

        first = find('你好')
        preview = examples.clip(first, db)
        pending, = cache462.scan(self.home)
        self.assertEqual(pending.name, extra.name)
        self.assertEqual(cache462.clean(self.home, (pending,)).removed, 1)
        self.assertFalse(extra.exists())
        with self.assertRaises(ValueError):
            examples.clip(first, db)
        hit = find('你好')
        self.assertEqual((hit.text, hit.zh, hit.start), ('こんにちは！', '你好。', .25))
        self.assertEqual(examples.clip(hit, db), preview)
        self.assertEqual(find('吃过饭').index, 1)
        retry, = listening.items(host, retry=True)
        self.assertEqual((retry.text, retry.grade), (item.text, 1))
        self.assertEqual(listening.audio(host, retry), sound)

    def test_partial_work_originals_and_same_lesson_in_other_library_survive(self):
        folder = self.folder
        extra = duplicate(folder)
        other = self.home / 'profiles365' / ('a' * 32)
        shutil.copytree(folder, other / 'lessons' / folder.name)
        src = self.home / '下载视频' / '示例.mp4'
        staging = src.parent / ('.hoshi-part-' + 'b' * 24)
        staging.mkdir(parents=True)
        src.write_bytes(b'original')
        for name in ('video.m4s', 'audio.m4s', 'video.resume', 'audio.resume', 'ready.mp4', 'ready.resume'):
            (staging / name).write_bytes(name.encode())
        library.update_info(folder, dict(source=str(src), ocr='ocr-0.7.json'))
        wav = folder / 'audio.wav'
        shutil.copyfile(wav, folder / 'new.wav')
        shutil.copyfile(wav, src.with_suffix('.wav'))
        (folder / 'stream.m4s').write_bytes(b'original audio')
        library.write(folder / 'ocr-0.5.json', ['你好。', '另一版翻译。'])
        lines = library.read(folder / 'turbo10.json', [])
        library.write(folder / 'lines.json', lines)
        job = resume.Transcript(wav, lambda *_: None, False)
        job.rows = lines
        job.checkpoint(128000, 192000, flush=True)
        key = resume.stamp([str(src.resolve()), src.stat().st_mtime_ns, src.stat().st_size, lines, .7, False])
        library.write(folder / 'ocr353.json', dict(key=key, hints=['你好。']))

        before = snapshot(self.home)
        chosen, = cache462.scan(self.home)
        self.assertEqual(chosen.name, extra.name)
        self.assertEqual(snapshot(self.home), before)
        self.assertEqual(cache462.clean(other, (chosen,)).skipped, 1)
        result = cache462.clean(self.home, (chosen,))
        size = len(before.pop(extra.relative_to(self.home))[1])
        self.assertEqual((result.removed, result.size, result.skipped), (1, size, 0))
        self.assertEqual(snapshot(self.home), before)
        self.assertEqual(cache462.scan(self.home), ())
        job = resume.Transcript(wav, lambda *_: None, False)
        self.assertEqual((job.frame, job.rows), (128000, lines))
        self.assertEqual(resume.restore(folder / 'ocr353.json', key)['hints'], ['你好。'])


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class Continue(library.Fixtures):
    launch = library.Interface.launch
    wait_for = library.Interface.wait_for
    resume = offline.OfflineResume.resume

    def test_unfinished_lesson_without_final_files_resumes_only_missing_work(self):
        import recording
        duplicate(self.folder)
        pending = self.folder.with_name('2' * 20)
        pending.mkdir()
        wav = pending / 'audio.wav'
        shutil.copyfile(self.folder / wav.name, wav)
        lines = library.read(self.folder / 'turbo10.json', [])
        job = resume.Transcript(wav, lambda *_: None, False)
        job.rows = lines[:1]
        job.checkpoint(48000, 192000, flush=True)
        key = resume.stamp([str(wav.resolve()), wav.stat().st_mtime_ns, wav.stat().st_size, lines, .7, False])
        library.write(pending / 'ocr353.json', dict(key=key, hints=['你好。']))
        self.assertEqual(cache462.clean(self.home, cache462.scan(self.home)).removed, 1)
        stop = resume.Control()
        job = resume.Transcript(wav, lambda *_: None, False)
        with patch('recording.load_whisper') as load:
            transcribe = load.return_value.transcribe
            tail = SimpleNamespace(start=1, end=5, text=lines[1][2], avg_logprob=-.1)
            transcribe.return_value = ([tail], None)
            result = recording.analyze(wav, stop, job.emit, 'cpu', job)
            self.assertEqual(len(transcribe.call_args.args[0]), 9 * 16000)
            self.assertEqual(result, lines)
        with patch('study.Reader'), patch('study.subtitles', return_value=['吃饭了。']) as subtitles:
            result = resume.recognize_zh(wav, wav, lines, stop, job.emit, .7, False)
            self.assertEqual(subtitles.call_args.args[1], lines[1:])
            self.assertEqual(result, ['你好。', '吃饭了。'])

    def test_reopen_at_saved_line_with_original_video_and_archived_clip(self):
        from Hasu import QApplication
        self.app = QApplication.instance() or QApplication([])
        for name in ('workspace35.HOME', 'Hasu.HOME', 'recording.HOME'):
            self.enterContext(patch(name, self.home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.home / 'fake.dpapi'))
        self.enterContext(patch('bili_session.data_root', return_value=self.home / 'browser'))
        for name in ('resource_setup._download', 'recording.load_whisper', 'socket.socket.connect'):
            blocked = self.enterContext(patch(name, side_effect=AssertionError('offline playback')))
            self.addCleanup(blocked.assert_not_called)
        source = self.home / '下载视频' / '节目.mp4'
        offline.make_video(source, self.folder / 'audio.wav')
        library.update_info(self.folder, dict(source=str(source), audio=False, ocr='ocr-0.7.json'))
        extra = duplicate(self.folder)
        w = self.resume()
        w.lines.setCurrentRow(1)
        w.seek(5100)
        w.learned.click()
        self.assertTrue(w.bookmark())
        self.assertTrue(w.close())

        before = snapshot(self.home)
        self.assertEqual(cache462.clean(self.home, cache462.scan(self.home)).removed, 1)
        before.pop(extra.relative_to(self.home))
        self.assertEqual(snapshot(self.home), before)
        w = self.resume()
        self.assertEqual(w.lines.currentRow(), 1)
        self.assertTrue(w.learned.isChecked())
        self.assertAlmostEqual(w.player.position(), 5100, delta=250)
        self.assertEqual((w.edit.text(), w.ocrline.text()), ('ご飯を食べた。', '吃饭了。'))
        self.assertEqual(Path(w.player.source().toLocalFile()), source)
        w.nav['review'].click()
        review = w.collection
        review.sound.setMuted(True)
        review.choose_mode(2)
        review.original.click()
        self.wait_for(lambda: review.player.isPlaying() and review.player.position() > 4000)
        self.assertEqual(Path(review.player.source().toLocalFile()), source)
        review.audio.click()
        self.wait_for(lambda: review.player.isPlaying() and review.player.position() > 100)
        self.assertTrue(review.archived)
        self.assertEqual(bytes(review.buffer.data()), review.card['sound'])
