"""Cross-program listening and disposable indexes, using synthetic libraries only."""
from contextlib import contextmanager
from functools import partial
import hashlib
import json
import shutil
import sys
from threading import Event, current_thread
import unittest
from unittest.mock import Mock, patch

import test_library as library
import test_knowledge430 as unified
import test_playlist424 as clips
from courses import programs, scan, write
import examples352 as examples
import knowledge430
import knowledge434 as compare
import review354
import sentences


class Programs(unified.Catalog):
    def setUp(self):
        super().setUp()
        # Two same-titled episodes. The third transcript shares the first one's source.
        self.variant = shutil.copytree(self.folder, self.folder.with_name('3'*20))
        for i, folder in enumerate((self.folder, self.second, self.variant), 1):
            (folder/'audio.wav').write_bytes(clips.wav((i*100, 12*16000)))
        write(self.variant/'edits.json', {'4|'+unified.LINE: 'ご飯をもう食べた？'})
        write(self.second/'turbo10.json', [[0, 3, 'ご飯ですよ。', False], [4, 8, unified.LINE, False]])
        anchor = json.dumps([['0|こんにちは。', 'こんにちは！'], ['4|'+unified.LINE, unified.LINE]],
                            ensure_ascii=False)
        write(self.folder/'notebook35.json', {
            '0|こんにちは。': {'passage_notes': {anchor: {'深度': '两句讲解'}}},
            '4|'+unified.LINE: {'notes': {unified.LINE: '本句讲解'}}})
        with self.db:
            card = self.db.execute("SELECT id FROM cards WHERE word=''").fetchone()[0]
            sentences.change(self.db, card, memo='个人笔记', toggle=True)
        review354.grade_card(self.db, card, 3, 1700000000)

    def snapshot(self):
        files = [self.db_path, *(self.home/'lessons').glob('*/*')]
        return {p.relative_to(self.home): hashlib.sha256(p.read_bytes()).digest() for p in files}


class Maintenance(Programs):
    find = unified.Knowledge.find

    def setUp(self):
        super().setUp()
        self.index = knowledge430.Index(self.home)

    def test_two_episodes_exclude_own_variants_and_prefer_transcripts_to_repeat_cards(self):
        hits = self.find('ご飯')
        self.assertTrue({'生词', '个人笔记', '单句讲解', '选段讲解'} <= {h.category for h in hits})
        left = next(h for h in hits if h.entry['folder'] == self.variant)
        others = compare.alternatives(left, hits[::-1])
        self.assertCountEqual([h.index for h in others], [0, 1])
        self.assertTrue(all(h.category == '台词' and h.entry['folder'] == self.second for h in others))
        reverse = compare.alternatives(others[0], hits[::-1])
        self.assertCountEqual([h.category for h in reverse], ['台词', '台词', '选段讲解'])
        self.assertEqual({h.entry['folder'] for h in reverse}, {self.folder, self.variant})
        passage = next(h for h in reverse if h.category == '选段讲解')
        self.assertEqual(passage.rows, (0, 1))
        examples.validate(passage, self.db_path, location=True)
        self.assertFalse(compare.alternatives(left, self.find('ご飯', folder=self.folder)))

    def test_foreign_folder_and_detached_snapshot_are_not_comparison_sources(self):
        left = next(h for h in self.find('ご飯', 9) if h.entry['folder'] == self.second)
        foreign = self.home/'other'
        shutil.copytree(self.folder, foreign/'lessons'/self.folder.name)
        other, = examples.search(programs(scan(foreign)[0]), 'ご飯', False, Event(), 9)
        other.entry['program_id'] = left.entry['program_id'] + 1
        write(self.folder/'edits.json', {'4|'+unified.LINE: '変更後。'})
        detached, = self.find('个人笔记', 12)
        self.assertEqual(detached.index, -1)
        self.assertEqual(examples.clip(detached, self.db_path), self.audio)
        self.assertFalse(compare.alternatives(left, [other, detached]))
        self.assertFalse(compare.alternatives(detached, [left]))

    def test_clear_and_rebuild_every_version_preserves_notes_audio_history_and_schedule(self):
        before = self.snapshot()
        hits = self.find('ご飯')
        self.index.clear()
        progress = []
        report = compare.rebuild(self.home, Event(), lambda n, total: progress.append((n, total)))
        self.assertEqual((report.count, report.lines, report.skipped), (3, 6, 0))
        self.assertEqual(progress, [(1, 3), (2, 3), (3, 3)])
        self.index = report.index
        with patch('knowledge430.lines', wraps=knowledge430.lines) as read:
            self.assertEqual(self.find('ご飯'), hits)
            read.assert_not_called()
        self.assertEqual(self.snapshot(), before)

    def test_cancellation_and_skipped_invalid_versions_do_not_change_the_library(self):
        write(self.variant/'turbo10.json', [])
        write(self.second/'edits.json', [])
        before = self.snapshot()
        report = compare.rebuild(self.home, Event(), lambda *_: None)
        self.assertEqual((report.count, report.lines, report.skipped), (1, 2, 2))
        stop = Event()
        self.assertIsNone(compare.rebuild(self.home, stop, lambda *_: stop.set()))
        self.assertIsNone(compare.rebuild(self.home, stop, self.fail))
        self.assertEqual(self.snapshot(), before)


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class ComparisonWindow(Programs):
    wait_for = library.Interface.wait_for
    lookup = unified.SearchWindow.lookup

    def setUp(self):
        super().setUp()
        import test_profiles365 as profiles
        from Hasu import QApplication
        self.app = QApplication.instance() or QApplication([])
        self.enterContext(patch('workspace35.HOME', self.home))
        self.enterContext(patch('Hasu.HOME', self.home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.home/'fake.dpapi'))
        self.enterContext(patch('profiles365.protect', side_effect=profiles.fake_protect))
        self.enterContext(patch('auth365.HTTPSConnection', side_effect=AssertionError('offline test')))
        service = Mock(spec=profiles.AuthService, host=profiles.HOST)
        service.logout.return_value = None
        self.enterContext(patch.object(profiles.AuthService, 'load', return_value=service))
        self.addCleanup(clips.Playlist.check_callbacks, self, self.enterContext(patch('sys.excepthook')))
        self.w = profiles.Handoff.launch(self)
        self.w.audio.setMuted(True)
        self.w.switch('search')
        self.s = self.w.shelf

    def dialog(self):
        s = self.s
        if not s.result_set:
            self.lookup('ご飯', 9)
        s.hits.setCurrentRow(next(i for i, h in enumerate(s.result_set) if h.entry['folder'] == self.variant))
        s.compare_btn.click()
        d = s.comparison
        self.assertTrue(d and d.isVisible())
        self.assertEqual(d.left.entry['folder'], self.variant)
        self.assertEqual(d.right.entry['folder'], self.second)
        self.assertNotEqual(d.left.entry['display_title'], d.right.entry['display_title'])
        self.assertEqual(d.other.count(), 2)
        for view, hit in zip(d.views, (d.left, d.right)):
            self.assertTrue(view.isReadOnly())
            self.assertIn(hit.text, view.toPlainText())
        return d

    def test_switch_sources_with_one_click_then_stop_on_selection_and_close(self):
        s = self.s
        d = self.dialog()
        expected = [examples.clip(hit, self.db_path) for hit in (d.left, d.right)]
        self.assertNotEqual(*expected)
        for side in (0, 1):
            d.listen[side].click()
            self.wait_for(s.sample.isPlaying)
            self.assertEqual(bytes(s.buffer.data()), expected[side])
            self.assertFalse(self.w.player.isPlaying())
        first = d.right
        d.other.setCurrentIndex(1-d.other.currentIndex())
        self.assertNotEqual(d.right, first)
        self.assertFalse(s.sample.isPlaying() or s.buffer.isOpen())
        d.listen[1].click()
        self.wait_for(s.sample.isPlaying)
        self.assertEqual(bytes(s.buffer.data()), examples.clip(d.right, self.db_path))
        d.reject()
        self.assertIsNone(s.comparison)
        self.assertFalse(s.sample.isPlaying() or s.buffer.isOpen())

    def test_each_side_opens_the_matching_version_and_original_line(self):
        for side in (0, 1):
            d = self.dialog()
            if side and d.right.index:
                d.other.setCurrentIndex(1-d.other.currentIndex())
            hit = (d.left, d.right)[side]
            d.enter[side].click()
            self.wait_for(self.w.player.isPlaying)
            self.assertIsNone(self.s.comparison)
            self.assertEqual(self.w.current_page(), 'studio')
            self.assertEqual(self.w.lesson_dir, hit.entry['folder'])
            self.assertEqual((self.w.lines.currentRow(), self.w.edit.text()), (hit.index, hit.text))
            self.assertEqual(self.w.program_name.text(), '同名节目')
            self.w.switch('search')
            self.assertTrue(self.s.result_set)

    def test_right_side_can_restore_a_passage_instead_of_only_the_first_row(self):
        s = self.s
        hits = self.lookup('ご飯')
        s.hits.setCurrentRow(next(i for i, h in enumerate(hits) if h.entry['folder'] == self.second))
        s.compare_btn.click()
        d = s.comparison
        d.other.setCurrentIndex(next(i for i in range(d.other.count())
                                     if d.other.itemData(i).category == '选段讲解'))
        self.assertEqual(d.right.rows, (0, 1))
        d.enter[1].click()
        self.wait_for(self.w.player.isPlaying)
        self.assertIsNone(s.comparison)
        self.assertEqual(self.w.lesson_dir, self.folder)
        self.assertEqual(self.w.passage.selected(), (0, 1))
        self.assertEqual(self.w.passage.notes.toPlainText(), '两句讲解')

    def test_stale_side_cannot_play_or_jump_but_other_side_still_works(self):
        d = self.dialog()
        write(self.second/'edits.json', {'0|ご飯ですよ。': '変更後。', '4|'+unified.LINE: '別の文。'})
        for button in (d.listen[1], d.enter[1]):
            button.click()
            self.assertIn('重新搜索', d.message.text())
            self.assertEqual(self.w.current_page(), 'search')
            self.assertFalse(self.s.sample.isPlaying() or self.w.player.isPlaying())
            self.assertIs(self.s.comparison, d)
        d.listen[0].click()
        self.wait_for(self.s.sample.isPlaying)
        d.reject()

    def test_browsing_and_same_program_alternate_versions_cannot_form_a_pair(self):
        s = self.s
        self.assertTrue(self.lookup('', 9))
        s.compare_btn.click()
        self.assertIsNone(s.comparison)
        s.program.setCurrentIndex(max(s.program.findData(p.name) for p in (self.folder, self.variant)))
        self.assertEqual({h.entry['folder'] for h in self.lookup('ご飯', 9)}, {self.folder, self.variant})
        s.compare_btn.click()
        self.assertIsNone(s.comparison)

    def test_clear_then_rebuild_swaps_only_the_index_and_keeps_both_episodes(self):
        s = self.s
        before = self.snapshot()
        hits = tuple(self.lookup('ご飯', 9))
        old = s.search_index
        s.clear_index_btn.click()
        self.assertFalse(s.result_set)
        with patch('knowledge430.lines', wraps=knowledge430.lines) as read:
            s.rebuild_btn.click()
            self.wait_for(lambda: not s.rebuilding)
            self.assertIsNot(s.search_index, old)
            self.assertEqual(read.call_count, 3)
            self.assertEqual(tuple(self.lookup('ご飯', 9)), hits)
            self.assertEqual(read.call_count, 3)
        self.assertEqual(self.snapshot(), before)

    def test_failure_and_unusable_reports_retain_the_previous_index(self):
        s = self.s
        saved = tuple(self.lookup('ご飯', 9))
        old = s.search_index
        for result in (OSError('private detail'), compare.Report(knowledge430.Index(self.home), 0, 0, 3),
                       compare.Report(knowledge430.Index(self.home/'other'), 1, 2, 0)):
            with patch('knowledge434.rebuild', side_effect=[result]):
                s.rebuild_btn.click()
                self.wait_for(lambda: not s.rebuilding)
            self.assertIs(s.search_index, old)
            self.assertIn('保留', s.message.text())
            self.assertNotIn('private detail', s.message.text())
            with patch('knowledge430.lines', wraps=knowledge430.lines) as read:
                self.assertEqual(tuple(self.lookup('ご飯', 9)), saved)
                read.assert_not_called()

    @contextmanager
    def delayed_build(self):
        s = self.s
        started, release = Event(), Event()
        workers = []
        report = compare.rebuild(self.home, Event(), lambda *_: None)

        def delayed(home, stop, progress):
            workers.append(current_thread())
            progress(1, 3)
            started.set()
            release.wait(10)
            return report

        with patch('threading.excepthook') as errors, patch('knowledge434.rebuild', side_effect=delayed):
            s.rebuild_btn.click()
            try:
                self.wait_for(started.is_set)
                self.assertTrue(s.rebuilding)
                stop = s.stopped
                yield (s.run_id, s.search_index, -1, 0, report)
                self.assertTrue(stop.is_set())
            finally:
                release.set()
                self.wait_for(lambda: not any(worker.is_alive() for worker in workers))
                self.app.processEvents()
            if errors.called:
                raise errors.call_args.args[0].exc_value

    def test_stop_clear_and_leave_discard_a_late_rebuild(self):
        s = self.s
        old = s.search_index
        for button, reads in ((s.stop_btn, 0), (s.clear_index_btn, 3), (self.w.nav['home'], 0)):
            self.lookup('ご飯', 9)
            with self.delayed_build() as late:
                button.click()
                s.index_update(*late)
            self.assertFalse(s.rebuilding)
            self.assertIs(s.search_index, old)
            self.w.switch('search')
            with patch('knowledge430.lines', wraps=knowledge430.lines) as read:
                self.assertEqual(len(self.lookup('ご飯', 9)), 4)
                self.assertEqual(read.call_count, reads)

    def test_cancelled_completion_cannot_finish_a_new_build_with_the_same_index(self):
        s = self.s
        with self.delayed_build() as late:
            s.stop_btn.click()
        with self.delayed_build() as current:
            s.index_update(*late)
            self.assertTrue(s.rebuilding)
            self.assertIs(s.search_index, late[1])
            s.index_update(*current)
        self.assertFalse(s.rebuilding)
        self.assertIs(s.search_index, current[-1].index)

    def test_switch_account_while_rebuilding_rejects_the_old_library(self):
        import test_profiles365 as profiles
        self.follow_switch = partial(profiles.Handoff.follow_switch, self)
        self.page = self.w.account_page
        with self.delayed_build() as late:
            self.w.switch('account')
            profiles.Handoff.enter(self, profiles.session())
            self.w.switch('search')
            self.s = self.w.shelf
            self.s.index_update(*late)
        self.assertNotEqual(self.s.search_index.home, self.home)
        self.assertEqual(self.s.search_index.home, self.w.study_home)
        self.assertFalse(self.lookup('ご飯', 9))
