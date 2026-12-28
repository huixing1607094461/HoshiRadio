"""Listening self-ratings on two synthetic programs, independent of card scheduling."""
from contextlib import closing
import io
import shutil
import sqlite3
import sys
import time
import unittest
from unittest.mock import patch
import wave

import test_library as library
import listening423 as listening
import review354 as review
import rounds413
import today


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class Listening(library.Fixtures):
    launch = library.Interface.launch
    wait_for = library.Interface.wait_for

    def setUp(self):
        super().setUp()
        from Hasu import QApplication
        self.app = QApplication.instance() or QApplication([])
        self.enterContext(patch('workspace35.HOME', self.home))
        self.enterContext(patch('Hasu.HOME', self.home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.home/'fake.dpapi'))
        self.other = self.folder.with_name('2'*20)
        self.other.mkdir()
        # Same first sentence and key in both lessons, different audio samples.
        with wave.open(str(self.other/'audio.wav'), 'wb') as out:
            out.setparams((1, 2, 16000, 0, 'NONE', ''))
            out.writeframes(b'\x01\x00'*(12*16000))
        for folder, title, lines in (
                (self.folder, '练习甲', ['こんにちは。', '駅へ行く。', '切手を買った。', '夕方です。']),
                (self.other, '练习乙', ['こんにちは。', '本を読む。'])):
            library.write(folder/'turbo10.json', [[i*3, i*3+2, line, False] for i, line in enumerate(lines)])
            library.write(folder/'edits.json', {'0|こんにちは。': 'こんにちは！'})
            library.write(folder/'course35.json', {'title': title, 'audio': True})
        self.now = int(time.time())
        self.open_window()

    def open_window(self):
        self.w = w = self.launch()
        self.addCleanup(self.close_dialog, w)
        w.resize(1280, 800)
        self.open_program(self.folder)

    def open_program(self, folder):
        w = self.w
        entries, skipped = library.scan(self.home)
        self.assertEqual(skipped, 0)
        # Exceptions in Qt selection callbacks otherwise bypass unittest when
        # a shorter timeline replaces one with the last row selected.
        with patch('sys.excepthook') as errors:
            w.open_entry(next(e for e in entries if e['folder'] == folder))
            self.wait_for(lambda: w.lesson_dir == folder and w.player.duration() > 0)
            if errors.called:
                raise errors.call_args.args[1]
        self.assertEqual(w.current_page(), 'studio')

    def close_dialog(self, w):
        if w.listening_dialog is not None:
            w.listening_dialog.close()
        self.app.processEvents()

    def start(self, button=None):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QMenu
        w = self.w
        if button is w.listening_button:
            menu = w.player_more.findChild(QMenu)
            menu.setAttribute(Qt.WA_DontShowOnScreen)
            w.player_more.click()
            self.assertTrue(menu.isVisible())
        if button is None:
            w.open_listening()
        else:
            self.assertTrue(button.isVisible() and button.isEnabled())
            QTest.mouseClick(button, Qt.LeftButton)
        d = w.listening_dialog
        self.assertIsNotNone(d)
        if button is w.listening_button:
            self.assertFalse(menu.isVisible())
        self.app.processEvents()
        self.assertIs(d.parentWidget(), w.full_surface or w)
        self.assertIsNot(d.player, w.player)
        self.assertFalse(w.player.isPlaying())
        self.assertEqual(d.reference.toPlainText(), '')
        return d

    def seed_cards(self):
        w = self.w
        self.assertTrue(w.sentences.select((1, 2)))
        self.assertTrue(w.sentences.save('hard'))
        hard, = w.sentences.saved
        self.assertTrue(w.sentences.select((3,)))
        self.assertTrue(w.sentences.save('save'))
        ordinary, = set(w.sentences.saved)-{hard}
        w.save_card(self.folder.name, '', 3, 5, '駅へ行く。', '去车站。', '', b'',
                    ('駅', 'えき', '駅', '名词', '车站'))
        with closing(w.connect_cards()) as db:
            word, = db.execute("SELECT id FROM cards WHERE word='駅'").fetchone()
            review.grade_card(db, word, 3, self.now)
            review.grade_card(db, hard, 2, self.now)
            review.grade_card(db, ordinary, 0, self.now)
            rounds413.prepare(db, self.now, size=7)
        self.assertEqual(today.cards(w.db_path, self.now)['hard'], {hard, ordinary})

    def card_state(self):
        with closing(sqlite3.connect(self.w.db_path)) as db:
            rows = {table: db.execute(f'SELECT * FROM {table} ORDER BY rowid').fetchall()
                    for table in ('cards', 'ranges361', 'reviews354', 'drills361', 'round413')}
        self.assertTrue(all(rows.values()))
        return rows, today.cards(self.w.db_path, self.now)

    def test_four_grades_same_second_history_reopens_without_text_or_paths(self):
        w = self.w
        self.assertEqual(tuple(listening.LABELS), ('没听懂', '听懂一点', '大致听懂', '完全听懂'))
        item = listening.items(w)[0]
        self.assertEqual((item.text, item.grade, listening.history(w, item)), ('こんにちは！', None, ()))
        with patch('listening423.time.time', return_value=self.now):
            for grade in range(4):
                item = listening.rate(w, item, grade)
                self.assertEqual(item.grade, grade)
        for grade in (-1, 4, True, 1.5, '1'):
            with self.subTest(grade=grade), self.assertRaises(ValueError):
                listening.rate(w, item, grade)
        expected = tuple((self.now, g) for g in (3, 2, 1, 0))
        self.assertEqual(listening.history(w, item), expected)
        with closing(sqlite3.connect(self.home/today.FILE)) as db:
            names = [r[1] for r in db.execute('PRAGMA table_info(listening423)')]
            self.assertEqual(names, ['id', 'lesson', 'token', 'at', 'grade'])
            rows = db.execute('SELECT lesson, token, at, grade FROM listening423 ORDER BY id DESC').fetchall()
            self.assertEqual(rows, [(self.folder.name, item.token, at, g) for at, g in expected])
            self.assertRegex(item.token, '^[0-9a-f]{64}$')
        self.assertFalse(w.db_path.exists())
        self.assertTrue(w.close())
        self.open_window()
        item = listening.items(self.w)[0]
        self.assertEqual(item.grade, 3)
        self.assertEqual(listening.history(self.w, item), expected)
        self.assertEqual(listening.items(self.w, retry=True), ())

    def test_manual_ranges_and_recent_low_scores_do_not_change_card_history(self):
        w = self.w
        self.seed_cards()
        before = self.card_state()
        first, second, third, last = listening.items(w)
        self.assertEqual([item.hard for item in (first, second, third, last)], [False, True, True, False])
        self.assertEqual([i.index for i in listening.items(w, retry=True)], [1, 2])
        listening.rate(w, first, 0)
        listening.rate(w, second, 1)
        listening.rate(w, third, 3)
        self.open_program(self.other)
        other = listening.items(w)[0]
        self.assertEqual(other.text, first.text)
        self.assertIsNone(other.grade)
        listening.rate(w, other, 1)
        queue = listening.items(w, retry=True)
        self.assertEqual([(i.lesson, i.index, i.grade, i.hard) for i in queue], [
            (self.folder.name, 0, 0, False), (self.folder.name, 1, 1, True),
            (self.folder.name, 2, 3, True), (self.other.name, 0, 1, False)])
        listening.rate(w, queue[0], 2)
        self.assertEqual([(i.lesson, i.index) for i in listening.items(w, retry=True)],
                         [(self.folder.name, 1), (self.folder.name, 2), (self.other.name, 0)])
        self.assertEqual(self.card_state(), before)

    def test_saved_edit_cannot_inherit_or_append_to_previous_sentence(self):
        w = self.w
        item = listening.rate(w, listening.items(w)[0], 0)
        w.edit.setText('おはよう。')
        w.correct()
        self.assertFalse(listening.valid(w, item))
        with self.assertRaises(ValueError):
            listening.rate(w, item, 2)
        replacement = listening.items(w)[0]
        self.assertIsNone(replacement.grade)
        self.assertEqual(listening.history(w, replacement), ())
        self.assertEqual(listening.items(w, retry=True), ())
        w.edit.setText(item.text)
        w.correct()
        self.assertEqual(listening.items(w)[0].grade, 0)

    def test_identical_lesson_in_another_library_has_independent_history(self):
        from types import SimpleNamespace
        w = self.w
        first = listening.rate(w, listening.items(w)[0], 0)
        home = self.home/'second-library'
        folder = shutil.copytree(self.folder, home/'lessons'/self.folder.name)
        other = SimpleNamespace(study_home=home, lesson_dir=folder, retired=False)
        second = listening.items(other)[0]
        self.assertEqual(first.token, second.token)
        self.assertFalse(listening.valid(other, first))
        self.assertEqual(listening.history(other, second), ())
        self.assertEqual(listening.items(other, retry=True), ())
        listening.rate(other, second, 3)
        self.assertEqual([g for _, g in listening.history(w, first)], [0])
        self.assertEqual([g for _, g in listening.history(other, second)], [3])

    def test_play_reveal_and_switch_without_scoring_preserve_studio(self):
        w = self.w
        w.offset.setValue(-0.5)
        w.seek(3300)
        self.wait_for(lambda: w.lines.currentRow() == 1)
        w.edit.setText('未保存的校正')
        w.context_dialog.set_question('未发出的问题')
        before = w.player.position(), w.lines.currentRow(), w.edit.text(), w.context_dialog.question.toPlainText()
        d = self.start(w.listening_button)
        self.assertEqual(d.item.index, 1)
        self.assertEqual(w.blind_stage(), 0)
        self.assertNotIn(d.item.text, d.list.currentItem().text())
        self.assertIn('暂无自评', d.history.toPlainText())
        w.open_dictation()
        self.assertIsNone(w.dictation_dialog)
        d.replay.click()
        self.wait_for(d.player.isPlaying)
        d.reveal.click()
        self.assertEqual(d.reference.toPlainText(), '駅へ行く。')
        d.list.setCurrentRow(0)
        self.assertFalse(d.player.isPlaying())
        self.assertEqual(d.reference.toPlainText(), '')
        self.assertEqual((d.item.start, d.item.end), (0, 1.5))
        with wave.open(io.BytesIO(listening.audio(w, d.item))) as audio:
            self.assertEqual(audio.getnframes(), 24000)
        d.retry.click()
        self.assertFalse(d.items)
        self.assertFalse(d.replay.isEnabled())
        d.close()
        self.assertFalse(w.blind.isChecked())
        self.assertEqual((w.player.position(), w.lines.currentRow(), w.edit.text(),
                          w.context_dialog.question.toPlainText()), before)
        self.assertTrue(all(i.grade is None and not listening.history(w, i) for i in listening.items(w)))
        self.assertFalse(w.db_path.exists())

    def test_blind_entry_history_repeated_click_and_retry_removal(self):
        w = self.w
        listening.rate(w, listening.items(w)[1], 0)
        w.blind.click()
        w.blind_level.setCurrentIndex(2)
        w.showMaximized()
        self.app.processEvents()
        w.full_button.click()
        self.app.processEvents()
        d = self.start(w.blind_listening)
        self.assertEqual(w.blind_stage(), 0)
        d.grades[1].click()
        d.grades[1].click()
        self.assertEqual([g for _, g in listening.history(w, d.item)], [1])
        self.assertIn(listening.LABELS[1], d.history.toPlainText())
        d.retry.click()
        self.assertEqual([i.index for i in d.items], [0, 1])
        self.wait_for(d.grades[3].isEnabled)
        d.grades[3].click()
        d.grades[3].click()
        self.assertEqual([i.index for i in d.items], [1])
        self.assertEqual([g for _, g in listening.history(w, d.item)], [0])
        self.wait_for(d.grades[3].isEnabled)
        d.grades[3].click()
        self.assertFalse(d.items)
        d.close()
        self.assertTrue(w.playback_full)
        self.assertEqual(w.blind_stage(), 2)
        w.full_button.click()
        self.app.processEvents()
        d = self.start(w.blind_listening)
        history = d.history.toPlainText()
        self.assertLess(history.index(listening.LABELS[3]), history.index(listening.LABELS[1]))
        self.assertEqual([g for _, g in listening.history(w, d.item)], [3, 1])

    def test_retry_from_hard_book_crosses_programs_without_grading_cards(self):
        w = self.w
        self.seed_cards()
        self.open_program(self.other)
        listening.rate(w, listening.items(w)[0], 0)
        self.open_program(self.folder)
        w.sentences.open_book()
        page = w.collection
        self.assertEqual(page.mode, review.HARD)
        before = self.card_state()
        d = self.start(page.listen_retry)
        self.assertTrue(d.retry.isChecked())
        self.assertFalse(d.retry.isEnabled())
        self.assertEqual(len(d.items), 3)
        d.list.setCurrentRow(2)
        self.assertEqual(d.item.lesson, self.other.name)
        d.replay.click()
        self.wait_for(d.player.isPlaying)
        with wave.open(io.BytesIO(bytes(d.player.sourceDevice().data()))) as audio:
            self.assertEqual(audio.readframes(1), b'\x01\x00')
        d.list.setCurrentRow(0)
        self.assertFalse(d.player.isPlaying())
        self.assertTrue(d.item.hard)
        d.grades[3].click()
        self.assertTrue(any(i.hard and i.grade == 3 for i in d.items))
        d.close()
        self.assertEqual((w.current_page(), page.mode, w.lesson_dir), ('review', review.HARD, self.folder))
        self.assertEqual(self.card_state(), before)

    def test_missing_replay_keeps_history_but_cannot_be_rated(self):
        w = self.w
        self.open_program(self.other)
        item = listening.rate(w, listening.items(w)[0], 1)
        self.open_program(self.folder)
        (self.other/'audio.wav').rename(self.other/'missing.wav')
        d = self.start()
        d.retry.click()
        self.assertEqual(d.item.lesson, self.other.name)
        self.assertIn(listening.LABELS[1], d.history.toPlainText())
        self.assertIn('音频', d.message.text())
        self.assertFalse(any(b.isEnabled() for b in d.grades))
        d.replay.click()
        self.assertFalse(d.player.isPlaying())
        with self.assertRaises(ValueError):
            listening.rate(w, d.item, 3)
        self.assertEqual([g for _, g in listening.history(w, item)], [1])

    def test_changed_source_stops_replay_and_rejects_old_grade(self):
        w = self.w
        listening.rate(w, listening.items(w)[0], 1)
        d = self.start()
        self.assertIn(listening.LABELS[1], d.history.toPlainText())
        d.reveal.click()
        d.replay.click()
        self.wait_for(d.player.isPlaying)
        w.edit.setText('変更した文。')
        w.correct()
        self.wait_for(lambda: not d.replay.isEnabled())
        d.grades[0].click()
        self.assertIn('变化', d.message.text())
        self.assertEqual((d.reference.toPlainText(), d.history.toPlainText()), ('', ''))
        self.assertFalse(d.player.isPlaying() or any(b.isEnabled() for b in d.grades))
        self.assertFalse(listening.items(w, retry=True))

    def test_first_line_used_as_title_does_not_reveal_answer(self):
        w = self.w
        w.info['title'] = 'こんにちは。'
        library.update_info(self.folder, {'title': w.info['title']})
        listening.rate(w, listening.items(w)[0], 1)
        d = self.start()
        self.assertNotIn('こんにちは', d.source.text())
        d.retry.click()
        self.assertNotIn('こんにちは', d.source.text())
        self.assertNotIn('こんにちは', d.list.currentItem().text())
        self.assertEqual(d.reference.toPlainText(), '')
        d.reveal.click()
        self.assertEqual(d.reference.toPlainText(), 'こんにちは！')

    def test_locked_database_can_retry_without_phantom_grade(self):
        w = self.w
        d = self.start()
        with closing(sqlite3.connect(self.home/today.FILE)) as lock:
            lock.execute('BEGIN IMMEDIATE')
            d.grades[0].click()
            self.assertIn('未保存', d.message.text())
            self.assertIsNone(d.item.grade)
            lock.rollback()
        self.assertEqual(listening.history(w, d.item), ())
        d.grades[2].click()
        self.assertEqual([g for _, g in listening.history(w, d.item)], [2])
