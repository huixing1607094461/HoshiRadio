"""Synthetic programs, inflection and selection-to-review tests."""
import shutil
import sys
import unittest
from unittest.mock import patch
import wave

import test_library as library
from courses import programs, scan, update_info
from word_forms import forms


class Library(library.Fixtures):
    def copy_lesson(self, key):
        return shutil.copytree(self.folder, self.folder.with_name(key*20))

    def test_video_first(self):
        other = self.copy_lesson('2')
        source = str(self.home/'a.mp4')
        update_info(self.folder, dict(source=source, audio=False, updated=1, learned=['one']))
        update_info(other, dict(source=source, audio=True, clean=True, updated=2, learned=['two']))
        entries, _ = scan(self.home)
        cards = programs(entries)
        self.assertEqual(len(cards), 1)
        self.assertEqual(cards[0]['folder'], self.folder)
        self.assertEqual([v['learned'] for v in cards[0]['variants']], [['one'], ['two']])
        self.assertEqual(len(scan(self.home)[0]), 2)

    def test_legacy_audio(self):
        other = self.copy_lesson('2')
        for folder in [self.folder, other]:
            update_info(folder, dict(title='同名'))
        self.assertEqual(len(programs(scan(self.home)[0])), 2)  # Same length, all silence.
        with wave.open(str(self.folder/'audio.wav'), 'wb') as f:
            f.setparams((1,2,16000,0,'NONE',''))
            for n in range(12):
                f.writeframes(bytes([n, 0])*16000)
        shutil.copyfile(self.folder/'audio.wav', other/'audio.wav')
        update_info(self.folder, dict(source=str(self.home/'a.mp4')))
        self.assertEqual(len(programs(scan(self.home)[0])), 1)


class Forms(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import sudachipy
        cls.tokenizer = sudachipy.Dictionary().tokenizer()

    def table(self, text):
        token = self.tokenizer.tokenize(text)[0]
        return dict(forms(token.dictionary_form(), token.part_of_speech())[1])

    def test_verbs(self):
        for form, te in [('書く','書いて'), ('泳ぐ','泳いで'), ('遊ぶ','遊んで'), ('待つ','待って'),
                         ('死ぬ','死んで'), ('話す','話して'), ('買う','買って'), ('帰る','帰って'),
                         ('読む','読んで'), ('行く','行って'), ('食べた','食べて'), ('する','して')]:
            with self.subTest(form=form):
                self.assertEqual(self.table(form)['て形'], te)
        self.assertEqual(self.table('来た')['否定'], '来ない')
        self.assertEqual(self.table('くる')['过去'], 'きた')
        self.assertEqual(self.table('ある')['否定'], 'ない')
        self.assertEqual(self.table('勉強')['礼貌'], '勉強します')
        self.assertEqual(self.table('書いた')['被动'], '書かれる')
        self.assertEqual(self.table('見た')['使役'], '見させる')

    def test_adjectives(self):
        self.assertEqual(self.table('いい')['否定'], 'よくない')
        self.assertEqual(self.table('おいしい')['过去'], 'おいしかった')
        self.assertEqual(self.table('静か')['修饰'], '静かな')
        self.assertFalse(self.table('図書館'))


@unittest.skipUnless(sys.platform == 'win32', 'Qt desktop')
class Popup(library.Fixtures):
    launch = library.Interface.launch
    wait_for = library.Interface.wait_for

    def setUp(self):
        super().setUp()
        from Hasu import QApplication
        self.app = QApplication.instance() or QApplication([])
        self.enterContext(patch('workspace35.HOME', self.home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.home/'fake.dpapi'))

    def drag(self, w, text):
        from PySide6.QtTest import QTest
        from PySide6.QtCore import Qt
        notes = w.notes
        notes.setPlainText('【词语】'+text+' 的意思')
        self.app.processEvents()
        def point(index):
            cursor = notes.textCursor()
            cursor.setPosition(index)
            return notes.cursorRect(cursor).center()
        area = notes.viewport()
        QTest.mousePress(area, Qt.LeftButton, pos=point(4))
        QTest.mouseMove(area, point(4+len(text)))
        QTest.mouseRelease(area, Qt.LeftButton, pos=point(4+len(text)))
        return notes.popup

    def test_drag_save_review(self):
        from PySide6.QtTest import QTest
        from PySide6.QtCore import Qt
        w = self.launch()
        w.shelf.continue_top()
        self.wait_for(lambda:w.player.duration()>0)
        w.lines.setCurrentRow(1)
        card = self.drag(w, '食べました')
        self.assertEqual(card.result[0][2], '食べる')
        self.assertIn('吃', card.meaning)
        QTest.mouseClick(card.add, Qt.LeftButton)
        self.assertIsNone(w.notes.popup)
        db = w.connect_cards()
        self.addCleanup(db.close)
        db.execute("UPDATE cards SET days=7, meaning='手动选择的释义'")
        db.commit()
        self.drag(w, '食べました').add.click()
        rows = db.execute('SELECT * FROM cards').fetchall()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['days'], 7)
        self.assertEqual(rows[0]['meaning'], '手动选择的释义')
        self.assertEqual(rows[0]['line'], w.rows[1][1])
        self.assertGreater(len(rows[0]['sound']), 44)
        w.switch('review')
        view = w.collection
        view.filters[1][0].click()
        self.assertEqual(len(view.ids), 1)
        self.assertFalse(view.reveal.isVisible())
        self.assertFalse(view.assess.isVisible())
        self.assertIn('食べる', view.answer.toPlainText())
        w.switch('studio')

    def test_word_and_phrase_actions(self):
        from PySide6.QtWidgets import QDialog, QLabel, QPushButton
        w = self.launch()
        w.shelf.continue_top()
        self.wait_for(lambda:w.player.duration()>0)
        w.lines.setCurrentRow(1)
        seen = []
        def inspect(dialog):
            actions = [b.text() for b in dialog.findChildren(QPushButton)]
            self.assertIn('在其他节目中查例句', actions)
            self.assertIn('回听原句', actions)
            seen.append([item.text() for item in dialog.findChildren(QLabel)])
        with patch.object(QDialog, 'exec', inspect):
            w.lookup(next(i for i, token in enumerate(w.words.data) if token[2]=='食べる'))
            w.explain_range(0, len(w.words.data)-1)
        self.assertEqual(len(seen), 2)
        self.assertIn('食べない', seen[0])

    def test_details_and_dismissal(self):
        w = self.launch()
        w.shelf.continue_top()
        self.wait_for(lambda:w.player.duration()>0)
        popup = self.drag(w, '図書館')
        self.assertIn('图书馆', popup.meaning)
        with patch.object(w, 'show_word') as details:
            popup.details()
            details.assert_called_once()
        self.assertIsNone(w.notes.popup)
        self.drag(w, '行った')
        w.lines.setCurrentRow(1)
        self.assertIsNone(w.notes.popup)
        self.assertIsNone(self.drag(w, 'A B'))
        w.add('手动', '短い文')
        w.lines.setCurrentRow(len(w.rows)-1)
        self.drag(w, '短い').add.click()
        with w.connect_cards() as db:
            self.assertEqual(db.execute('SELECT lesson FROM cards').fetchone()[0], 'manual')
        db.close()
