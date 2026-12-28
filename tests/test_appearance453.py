"""Reading preferences and real player controls in a disposable bilingual lesson."""
from dataclasses import replace
import json
from unittest.mock import patch

import test_appearance450 as local
import test_library as library
import test_playlist424 as clips


JP = 'きょうは駅でちょっと待って、みんなで喫茶店に行って、温かいコーヒーを飲みながら旅行の話をしました。'
ZH = '今天我在车站稍等了一会儿，和大家一起去了咖啡馆，一边喝着热咖啡，一边聊起了旅行的事。'


class Choices(local.Images):
    def test_previous_schema_and_layout_choices_survive_rotation(self):
        old = dict(v=1, folder=self.first.folder, name=self.first.name, shuffle=False,
                   startup=True, minutes=10, brightness=-15, mask=30, blur=4)
        self.config.write_text(json.dumps(old), encoding='utf8')
        previous = replace(self.first, startup=True, minutes=10, brightness=-15, mask=30, blur=4)
        self.assertEqual(self.files.load(self.home), previous)
        for font, size in (('auto', 0), ('gothic', 2), ('serif', 4)):
            settings = replace(previous, font=font, size=size, compact=True, simple=True)
            self.files.save(self.home, settings)
            self.assertEqual(self.files.load(self.home), settings)
            self.assertEqual(self.files.next_slide(settings).settings, replace(settings, name=self.blue.name))

    def test_unknown_values_are_rejected_without_replacing_the_saved_layout(self):
        self.files.save(self.home, self.first)
        for change in (dict(font='unknown'), dict(size=3), dict(size=2.), dict(size=False),
                       dict(compact='on'), dict(simple=1)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.files.save(self.home, replace(self.default, **change))
        self.assertEqual(self.files.load(self.home), self.first)


class ReadingWindow(local.Images):
    launch = local.Picker.launch
    wait_for = local.Picker.wait_for
    start = local.Picker.start
    dialog = local.Picker.dialog

    def setUp(self):
        super().setUp()
        self.enterContext(patch('workspace35.HOME', self.home))
        self.enterContext(patch('Hasu.HOME', self.home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.home/'fake.dpapi'))
        self.addCleanup(clips.Playlist.check_callbacks, self, self.enterContext(patch('sys.excepthook')))
        library.write(self.folder/'turbo10.json', [[0, 3, 'こんにちは。', False], [4, 10, JP, False]])
        library.write(self.folder/'ocr-0.7.json', ['你好。', ZH])
        self.start()

    def studio(self):
        w = self.w
        w.resize(1280, 800)
        w.shelf.continue_top()
        self.wait_for(lambda: w.player.duration() > 0)
        w.player.pause()
        w.lines.setCurrentRow(1)
        w.seek(5600)
        self.app.processEvents()
        return w

    def options(self, *, apply=True):
        d = self.dialog()
        d.tabs.setCurrentIndex(2)
        d.typeface.setCurrentIndex(d.typeface.findData('serif'))
        d.text_size.setCurrentIndex(d.text_size.findData(4))
        d.compact.setChecked(True)
        d.simple.setChecked(True)
        if apply:
            d.apply_btn.click()
            self.app.processEvents()
            self.assertIsNone(self.controller.dialog)
        return d

    def test_draft_samples_cancel_restart_and_reset_only_this_tab(self):
        d = self.options(apply=False)
        self.assertEqual(d.tabs.tabText(2), '字体与布局')
        self.assertEqual([d.typeface.itemData(i) for i in range(d.typeface.count())],
                         ['auto', 'gothic', 'serif'])
        self.assertEqual([d.text_size.itemData(i) for i in range(d.text_size.count())], [0, 2, 4])
        self.assertTrue(d.sample_jp.text() and d.sample_zh.text())
        sample = d.sample_jp.font().pixelSize()
        d.reset_layout.click()
        self.assertEqual(sample, d.sample_jp.font().pixelSize()+4)
        self.assertFalse(d.compact.isChecked() or d.simple.isChecked())
        d.simple.setChecked(True)
        d.cancel_btn.click()
        self.assertFalse(self.config.exists())
        self.assertEqual(self.controller.settings, self.default)
        d = self.options(apply=False)
        d.mask.setValue(42)
        d.apply_btn.click()
        self.assertTrue(self.w.close())
        self.start()
        expected = replace(self.default, font='serif', size=4, compact=True, simple=True, mask=42)
        self.assertEqual(self.controller.settings, expected)
        d = self.dialog()
        d.tabs.setCurrentIndex(2)
        self.assertEqual((d.typeface.currentData(), d.text_size.currentData()), ('serif', 4))
        self.assertTrue(d.compact.isChecked() and d.simple.isChecked())
        d.reset_layout.click()
        d.apply_btn.click()
        self.assertEqual(self.files.load(self.home), replace(self.default, mask=42))

    def test_long_bilingual_text_and_kana_use_the_selected_size_and_keep_the_original(self):
        from PySide6.QtGui import QTextDocument
        from reading453 import family
        w = self.studio()
        readers = w.lines, w.edit, w.jp_caption, w.zh_caption
        normal = [r.font().pixelSize() for r in readers]
        w.subtitle_mode.setCurrentIndex(4)
        self.options()
        self.assertEqual([r.font().pixelSize() for r in readers], [n+4 for n in normal])
        self.assertEqual(w.jp_caption.font().family(), family('serif'))
        self.assertEqual(w.zh_caption.font().family(), family('serif', chinese=True))
        self.assertEqual(w.edit.text(), JP)
        self.assertIn(JP, w.lines.currentItem().text())
        self.assertEqual(w.lines.currentItem().toolTip(), ZH)
        doc = QTextDocument()
        doc.setHtml(w.jp_caption.text())
        self.assertIn('〔', doc.toPlainText())
        self.assertTrue(doc.toPlainText().endswith('しました。'))
        w.subtitle_mode.setCurrentIndex(0)
        doc.setHtml(w.jp_caption.text())
        self.assertEqual(doc.toPlainText(), JP)
        self.assertEqual(w.zh_caption.text(), ZH)
        for caption in w.jp_caption, w.zh_caption:
            self.assertTrue(caption.isVisible() and caption.wordWrap())
            self.assertGreaterEqual(caption.height(), caption.fontMetrics().height())
        w.blind.setChecked(True)
        self.assertFalse(w.jp_caption.text() or w.zh_caption.text())
        d = self.dialog()
        d.tabs.setCurrentIndex(2)
        d.reset_layout.click()
        d.apply_btn.click()
        self.assertTrue(w.hidden_answers)
        self.assertFalse(w.jp_caption.text() or w.zh_caption.text())
        w.blind.setChecked(False)
        self.assertEqual([r.font().pixelSize() for r in readers], normal)

    def test_wrapped_captions_have_room_for_the_last_line_including_readings(self):
        w = self.studio()
        self.options()
        for width in (1120, 1280, 1600):
            w.resize(width, 720)
            for mode in (0, 4):
                w.subtitle_mode.setCurrentIndex(mode)
                self.app.processEvents()
                for caption in ((w.jp_caption, w.zh_caption) if mode == 0 else (w.jp_caption,)):
                    with self.subTest(width=width, mode=mode, japanese=caption is w.jp_caption):
                        needed = caption.heightForWidth(caption.width())
                        self.assertGreater(needed, 0)
                        self.assertGreaterEqual(caption.height(), needed)

    def test_long_captions_scroll_to_the_end_reset_between_lines_and_hide_for_blind_listening(self):
        library.write(self.folder/'turbo10.json', [[0, 3, JP*6, False], [4, 10, JP*7, False]])
        library.write(self.folder/'ocr-0.7.json', [ZH*6, ZH*7])
        w = self.studio()
        w.resize(1120, 720)
        self.options()
        w.subtitle_mode.setCurrentIndex(0)
        area = w.caption_area
        bar = area.verticalScrollBar()
        self.wait_for(lambda: bar.maximum() > 0 and bar.isVisible())
        for i in (1, 0):
            w.lines.setCurrentRow(i)
            self.app.processEvents()
            self.assertEqual(w.zh_caption.text(), ZH*(6+i))
            self.assertEqual(bar.value(), 0)
            bar.setValue(bar.maximum())
            self.app.processEvents()
            self.assertGreater(bar.value(), 0)
            end = w.zh_caption.mapTo(area.viewport(), w.zh_caption.rect().bottomLeft())
            self.assertTrue(area.viewport().rect().contains(end))
        w.blind.setChecked(True)
        self.assertTrue(w.hidden_answers)
        for caption in (w.jp_caption, w.zh_caption):
            self.assertFalse(caption.text() or caption.toolTip() or caption.isVisible())
        self.wait_for(lambda: not bar.isVisible() and bar.maximum() == 0)
        w.blind.setChecked(False)
        self.wait_for(lambda: bar.maximum() > 0 and bar.isVisible())
        self.assertEqual(bar.value(), 0)
        self.assertEqual(w.zh_caption.text(), ZH*6)

    def test_regular_compact_regular_preserves_drafts_position_and_the_same_controls(self):
        w = self.studio()
        nav = w.nav_frame.layout()
        margins = nav.contentsMargins()
        widgets = w.loop_button, w.pause_each, w.ab_menu
        w.pause_each.setChecked(True)
        w.context_dialog.set_question('暂存的问题')
        w.edit.setText('未保存の修正です。')
        w.edit.setCursorPosition(3)
        before = w.player.source(), w.player.position(), w.lines.currentRow()
        for _ in range(2):
            self.options()
            self.assertLess(nav.contentsMargins().top(), margins.top())
            self.assertTrue(all(not control.isVisible() for control in widgets))
            w.player_more.click()
            menu = w.mask.window()
            try:
                self.assertTrue(all(control.window() is menu and control.isVisible() for control in widgets))
                self.assertTrue(w.pause_each.isChecked())
            finally:
                menu.close()
            d = self.dialog()
            d.tabs.setCurrentIndex(2)
            d.reset_layout.click()
            d.apply_btn.click()
            self.app.processEvents()
            self.assertEqual(nav.contentsMargins(), margins)
            self.assertTrue(all(control.isVisible() for control in widgets))
            self.assertEqual((w.player.source(), w.player.position(), w.lines.currentRow()), before)
            self.assertEqual((w.edit.text(), w.edit.cursorPosition()), ('未保存の修正です。', 3))
            self.assertEqual(w.context_dialog.question.toPlainText(), '暂存的问题')

    def check_strip(self):
        w = self.w
        volume = w.vol.window().parentWidget()
        controls = [w.pause, w.replay, w.blind, w.speed, volume, w.subtitle_mode,
                    w.full_button, w.player_more]
        for control in controls:
            self.assertTrue(control.isVisible() and control.isEnabled())
            self.assertGreater(control.width(), 0)
            self.assertTrue(control.parentWidget().rect().contains(control.geometry()))
        for left, right in zip(controls, controls[1:]):
            self.assertLess(left.geometry().right(), right.x())
        self.assertTrue(all(not b.isVisible() for b in (w.pause_each, w.loop_button, w.ab_menu)))

    def test_moved_pause_loop_and_ab_controls_remain_operable(self):
        w = self.studio()
        self.options()
        w.player_more.click()
        try:
            w.pause_each.click()
            self.assertTrue(w.pause_each.isChecked())
            w.loop_button.click()
            self.assertTrue(w.segment and w.segment[2])
            w.loop_button.click()
            self.assertIsNone(w.segment)
            w.ab_menu.click()
            self.assertTrue(w.set_a.isVisible() and w.set_b.isVisible())
        finally:
            w.set_a.window().close()
            w.mask.window().close()

    def test_simple_controls_and_fullscreen_keys_on_normal_and_maximized_windows(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        w = self.studio()
        self.options()
        for width, height in ((1120, 720), (1280, 800), (1600, 940)):
            w.resize(width, height)
            self.app.processEvents()
            self.check_strip()
        for maximized in (False, True):
            if maximized:
                w.showMaximized()
                self.app.processEvents()
            w.full_button.setFocus()
            QTest.keyClick(w.full_button, Qt.Key_F11)
            self.app.processEvents()
            self.assertTrue(w.playback_full)
            self.assertEqual(w.full_surface is not None, maximized)
            self.assertTrue((w.full_surface or w).isFullScreen())
            self.check_strip()
            QTest.keyClick(w.full_button, Qt.Key_Escape)
            self.app.processEvents()
            self.assertFalse(w.playback_full)
            self.assertEqual(w.isMaximized(), maximized)
            self.assertEqual((w.lines.currentRow(), w.player.position()), (1, 5600))
            self.check_strip()

    def test_space_replay_step_and_volume_work_but_editor_and_dialog_keep_their_keys(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        w = self.studio()
        self.options()
        w.pause.setFocus()
        QTest.keyClick(w.pause, Qt.Key_Space)
        self.wait_for(w.player.isPlaying)
        QTest.keyClick(w.pause, Qt.Key_Space)
        self.wait_for(lambda: not w.player.isPlaying())
        w.vol.setValue(45)
        QTest.keyClick(w.pause, Qt.Key_Up)
        self.assertEqual(w.vol.value(), 50)
        QTest.keyClick(w.pause, Qt.Key_Left)
        self.assertEqual(w.lines.currentRow(), 0)
        w.silence()
        QTest.keyClick(w.pause, Qt.Key_R)
        self.wait_for(w.player.isPlaying)
        w.silence()
        w.edit.setFocus()
        w.edit.setCursorPosition(0)
        QTest.keyClicks(w.edit, 'r ')
        QTest.keyClick(w.edit, Qt.Key_Right)
        self.assertTrue(w.edit.text().startswith('r '))
        self.assertEqual((w.edit.cursorPosition(), w.lines.currentRow()), (3, 0))
        self.assertFalse(w.player.isPlaying())
        d = self.dialog()
        d.tabs.setCurrentIndex(2)
        d.compact.setFocus()
        QTest.keyClick(d.compact, Qt.Key_Space)
        QTest.keyClick(d.compact, Qt.Key_R)
        self.assertFalse(d.compact.isChecked() or w.player.isPlaying())
        d.reject()
