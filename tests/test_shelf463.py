"""Visible program cards, navigation and search on a disposable large library."""
import sys
import unittest
from unittest.mock import patch
import wave

import test_library as library


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class ShelfWindow(library.Fixtures):
    launch = library.Interface.launch
    wait_for = library.Interface.wait_for

    def setUp(self):
        super().setUp()
        from Hasu import QApplication
        self.app = QApplication.instance() or QApplication([])
        self.enterContext(patch('workspace35.HOME', self.home))
        self.enterContext(patch('Hasu.HOME', self.home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.home/'fake.dpapi'))
        for n in range(73):
            folder = self.folder.with_name(f'{n:020x}')
            folder.mkdir()
            library.write(folder/'course35.json', dict(title=f'番組 {n:03d}', updated=n+1,
                                                      tag='朝' if n % 2 else '夜'))
            library.write(folder/'turbo10.json', [[0, .9, f'星空の第{n}回。', False]])
            with wave.open(str(folder/'audio.wav'), 'wb') as out:
                out.setparams((1, 2, 16000, 0, 'NONE', ''))
                out.writeframes(bytes(32000 + n * 32))
        self.w = self.launch()
        self.w.resize(1120, 670)
        self.s = self.w.shelf
        self.bar = self.s.scroll.verticalScrollBar()
        self.assertEqual(len(self.w.today.entries), 74)
        self.assertEqual(self.s.cards.count(), 0)
        self.w.nav['library'].click()
        self.wait_for(lambda: self.bar.maximum() and not self.s.resize_delay.isActive())

    def visible(self, i):
        v = self.s.scroll.viewport()
        tile = self.s.tiles.get(i)
        return tile and tile.isVisible() and v.rect().contains(tile.mapTo(v, tile.rect().center()))

    def test_large_jumps_keep_scroll_range_and_actions_match_visible_titles(self):
        s, bar = self.s, self.bar
        height = bar.maximum()
        self.assertEqual(s.count.text(), '74')
        for value, index in [(height, 73), (height//2, 36), (0, 0), (height, 73)]:
            bar.setValue(value)
            self.wait_for(lambda: self.visible(index))
            self.assertEqual(bar.maximum(), height)
            self.assertLessEqual(s.cards.count(), 6 * s.columns)
            self.assertEqual(s.tiles[index].buttons[0].toolTip(), s.filtered[index]['title'])
        s.tiles[73].cover.action.click()
        self.wait_for(lambda: self.w.player.duration() > 0)
        self.assertEqual(self.w.lesson_dir, s.filtered[73]['folder'])
        self.w.nav['home'].click()
        self.assertFalse(self.w.player.isPlaying())

    def test_keyboard_focus_survives_row_changes_and_enter_opens_current_program(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        s = self.s
        s.tiles[0].buttons[0].setFocus()
        for key, i in [(Qt.Key_End, 73), (Qt.Key_Up, 73-s.columns),
                       (Qt.Key_Home, 0), (Qt.Key_Down, s.columns), (Qt.Key_Right, s.columns+1)]:
            QTest.keyClick(self.w.focusWidget(), key)
            self.wait_for(lambda: self.visible(i))
            self.assertIs(self.w.focusWidget(), s.tiles[i].buttons[0])
        with patch.object(self.w, 'open_entry') as opened:
            QTest.keyClick(self.w.focusWidget(), Qt.Key_Return)
            opened.assert_called_once_with(s.filtered[i])

    def test_filter_then_rename_reopen_and_reject_late_thumbnail(self):
        from PySide6.QtGui import QImage
        s = self.s
        serial = s.serial
        self.bar.setValue(self.bar.maximum())
        s.query.setText('番組 033')
        self.wait_for(lambda: self.visible(0))
        self.assertEqual(s.count.text(), '1')
        self.assertEqual(s.tiles[0].buttons[0].toolTip(), '番組 033')
        s.thumbnail(serial, 'old', QImage(16, 16, QImage.Format_RGB32))
        self.assertNotIn('old', s.covers)
        folder = s.filtered[0]['folder']
        library.update_info(folder, dict(title='変更した名前', renamed=True))
        s.refresh()
        self.assertTrue(s.empty.isVisible())
        self.assertFalse(s.tiles)
        s.query.setText('変更')
        self.wait_for(lambda: self.visible(0))
        self.assertEqual(s.tiles[0].buttons[0].toolTip(), '変更した名前')

    def test_resize_reflows_around_the_focused_program(self):
        s = self.s
        self.bar.setValue(self.bar.maximum() // 2)
        self.wait_for(lambda: self.visible(36))
        button = s.tiles[36].buttons[0]
        button.setFocus()
        for width in (1450, 1120):
            self.w.resize(width, 670)
            self.wait_for(lambda: s.ncols() == s.columns and not s.resize_delay.isActive()
                          and not s.repaint_delay.isActive() and self.visible(36))
            self.assertIs(self.w.focusWidget(), button)

    def test_last_program_keeps_focus_when_the_scroll_range_grows(self):
        s = self.s
        self.bar.setValue(self.bar.maximum())
        self.wait_for(lambda: self.visible(73))
        button = s.tiles[73].buttons[0]
        button.setFocus()
        for width in (1520, 1120, 1410, 1120):
            self.w.resize(width, 670)
            self.wait_for(lambda: s.ncols() == s.columns and not s.resize_delay.isActive()
                          and not s.repaint_delay.isActive() and self.visible(73))
            self.assertIs(self.w.focusWidget(), button)

    def test_renamed_search_result_remains_current_after_leaving_search(self):
        s = self.s
        folder = self.folder.with_name(f'{33:020x}')
        library.update_info(folder, dict(title='変更した名前', renamed=True))
        self.w.nav['search'].click()
        self.assertGreater(s.program.findText('変更した名前'), 0)
        s.forms.setChecked(False)
        s.text.setText('第33回。')
        s.search()
        self.wait_for(lambda: s.stop_btn.isHidden())
        self.assertEqual([hit.entry['folder'] for hit in s.result_set], [folder])
        s.listen.click()
        self.w.nav['library'].click()
        self.assertTrue(s.sample.source().isEmpty())
        s.query.setText('変更')
        self.wait_for(lambda: self.visible(0))
        self.assertEqual(s.tiles[0].buttons[0].toolTip(), '変更した名前')
