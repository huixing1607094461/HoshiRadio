"""Local downloads and recovery in disposable libraries, without browsers or network."""
from pathlib import Path
import sys
from threading import Event
import unittest
from unittest.mock import patch

import test_library as library
import test_playlist424 as clips


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class Files(library.Fixtures):
    def setUp(self):
        super().setUp()
        import downloads455
        self.files = downloads455
        self.old = self.home / 'old'
        self.old.mkdir()
        self.root = self.files.directory(self.home, create=True)

    def test_flat_media_only_scan_excludes_partial_empty_and_linked_files(self):
        for name in ('audio.mp3', '字幕.srt', 'one.MP4', '番組.m4a', 'cache.m4s', 'partial.part'):
            (self.root/name).write_bytes(b'file')
        (self.root/'empty.wav').touch()
        (self.old/'unrelated.mp3').write_bytes(b'music')
        for name in ('subfolder', '.hoshi-part-temp', 'folder.mp4'):
            (self.root/name).mkdir()
            (self.root/name/'ready.mp4').write_bytes(b'partial')
        (self.root/'linked.mp3').hardlink_to(self.old/'unrelated.mp3')
        items = self.files.scan(self.home)
        self.assertEqual({item.name: item.kind for item in items},
                         {'audio.mp3': '音频', '番組.m4a': '音频', 'one.MP4': '视频'})
        self.assertTrue(all(item.size == 4 for item in items))

    def test_collision_and_interrupted_copy_leave_both_originals_intact(self):
        src = self.old/'番組.mp4'
        dest = self.root/src.name
        src.write_bytes(b'new')
        dest.write_bytes(b'old')
        actual = self.files.copy_one(self.home, src)
        self.assertEqual(actual.name, '番組 (2).mp4')
        self.assertEqual(actual.read_bytes(), b'new')
        self.assertEqual(self.files.copy_one(self.home, actual), actual)
        with patch('downloads455._publish', side_effect=PermissionError), self.assertRaises(OSError):
            self.files.copy_one(self.home, src)
        cancel = Event()
        cancel.set()
        with self.assertRaises(InterruptedError):
            self.files.copy_one(self.home, src, cancel=cancel)
        self.assertEqual(set(self.root.iterdir()), {actual, dest})
        self.assertEqual(src.read_bytes(), b'new')
        self.assertEqual(dest.read_bytes(), b'old')

    def test_no_traversal_other_profiles_or_network_paths(self):
        a, b = [self.home / 'profiles365' / (c*32) for c in 'ab']
        for folder in (a, b):
            folder.mkdir(parents=True)
        other = self.files.directory(b, create=True)/'song.mp3'
        other.write_bytes(b'file')
        src = self.old/'local.wav'
        src.write_bytes(b'file')
        for name in ('../out.wav', 'C:other.wav', 'out.mp4', 'out.exe'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.files.copy_one(self.home, src, name)
        for home, path in ((self.home, other), (a, other), (a, src),
                           (a, r'\\server\share\file.mp4'), (a, 'relative.mp4')):
            with self.subTest(home=home.name), self.assertRaises(ValueError):
                self.files.copy_one(home, path)
        self.assertIsNone(self.files.previous_directory(a, other.parent))
        self.assertIsNone(self.files.previous_directory(self.home, other.parent))
        self.assertFalse((a/self.files.DOWNLOADS).exists())
        self.assertEqual(self.files.scan(self.home), ())
        self.assertEqual(self.files.scan(b)[0].path, other)

    def test_video_name_cannot_change_the_directory_or_use_a_device(self):
        self.assertEqual(self.files.video_name(' 第 2 回 '), '第 2 回.mp4')
        self.assertEqual(self.files.video_name('曲.MP4'), '曲.mp4')
        for name in ('', '.mp4', 'aux', 'con.mp4', '../other', r'..\old', 'a:b', 'a*', 'nul.txt'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.files.video_name(name)

    def test_preview_accepts_only_an_unchanged_local_file_from_this_library(self):
        from download_previews457 import _read
        from PySide6.QtGui import QImage
        path = self.root/'最新.mp4'
        path.write_bytes(b'first')
        item, = self.files.scan(self.home)
        stop = Event()
        with patch('media_preview457.preview') as decoder:
            self.assertIsNone(_read(self.old, item, stop))
            path.write_bytes(b'a newer version')
            self.assertIsNone(_read(self.home, item, stop))
            decoder.assert_not_called()
            item, = self.files.scan(self.home)

            def change_during_read(stream, video, cancel):
                self.assertTrue(video and stream.seekable())
                self.assertEqual(stream.read(), b'a newer version')
                path.write_bytes(b'changed again')
                return QImage(40, 20, QImage.Format_RGB32)

            decoder.side_effect = change_during_read
            self.assertIsNone(_read(self.home, item, stop))
            self.assertTrue(decoder.call_args.args[0].closed)
            (self.old/path.name).hardlink_to(path)
            with self.assertRaises(ValueError):
                _read(self.home, item, stop)
            self.assertEqual(decoder.call_count, 1)

    def test_download_worker_publishes_only_a_completed_file_to_the_pinned_folder(self):
        from download import worker
        from test_tasks import response
        url, dest, events = 'https://example.org/file.mp4', self.root/'ok.mp4', {}
        with patch('download.urlopen', return_value=response(b'media')), patch('download.validate'):
            worker(url, dest, Event(), events.__setitem__)
        self.assertEqual(events.get('saved'), dest)
        self.assertEqual(self.files.scan(self.home)[0].path, dest)
        events.clear()
        with patch('download.urlopen') as network:
            worker(url, dest, Event(), events.__setitem__)
            network.assert_not_called()
        self.assertIn('download_error', events)
        self.assertEqual(dest.read_bytes(), b'media')


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class Window(library.Fixtures):
    wait_for = library.Interface.wait_for
    launch = library.Interface.launch

    def setUp(self):
        super().setUp()
        from PySide6.QtWidgets import QApplication
        from downloads455 import DOWNLOADS
        self.app = QApplication.instance() or QApplication([])
        self.enterContext(patch('workspace35.HOME', self.home))
        self.enterContext(patch('Hasu.HOME', self.home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.home/'fake.dpapi'))
        self.addCleanup(clips.Playlist.check_callbacks, self, self.enterContext(patch('sys.excepthook')))
        self.old = self.home / 'legacy'
        self.old.mkdir()
        library.write(self.home/'preferences353.json', dict(directory=str(self.old), quality=80))
        self.root = self.home / DOWNLOADS
        self.w = self.launch()

    def view(self):
        self.w.nav['account'].click()
        account = self.w.account_page
        self.assertEqual(self.w.current_page(), 'account')
        self.assertFalse(account.downloads_btn.isChecked())
        account.downloads_btn.click()
        self.assertTrue(account.downloads_btn.isChecked())
        self.assertTrue(account.downloads.isVisible())
        previews = account.downloads.previews
        self.addCleanup(self.wait_for, lambda: not previews.workers)
        self.addCleanup(previews.stop)
        return account.downloads

    def ready(self, view):
        self.wait_for(lambda: not view.busy)
        self.assertTrue(view.refresh_btn.isEnabled())

    def test_inline_resources_fit_the_profile_and_wheel_passes_both_edges(self):
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtGui import QWheelEvent
        self.w.resize(1120, 670)
        view = self.view()
        grid, page = view.list, self.w.account_page.overview
        inner, outer = grid.verticalScrollBar(), page.verticalScrollBar()
        self.ready(view)
        self.assertTrue(page.widget().isAncestorOf(view))
        self.assertTrue(grid.isHidden())
        self.assertTrue(view.open_folder.isEnabled())
        self.root.mkdir(exist_ok=True)
        (self.root/('特別編🎧'*22 + '.mp4')).write_bytes(b'first')
        view.refresh_btn.click()
        self.ready(view)
        self.wait_for(lambda: grid.viewport().height() == grid.gridSize().height())
        self.assertEqual(inner.maximum(), 0)
        for i in range(32):
            (self.root/f'{i}.wav').write_bytes(b'audio')
        view.refresh_btn.click()
        self.ready(view)
        self.wait_for(lambda: grid.viewport().height() == 2 * grid.gridSize().height())
        self.assertGreater(inner.maximum(), 0)
        self.assertGreater(outer.maximum(), 0)
        self.assertEqual(page.horizontalScrollBar().maximum(), 0)
        self.assertEqual(grid.horizontalScrollBar().maximum(), 0)
        from PySide6.QtTest import QTest
        self.w.appearance_btn.click()
        self.app.processEvents()
        page.ensureWidgetVisible(self.w.account_page.downloads_btn)
        self.w.account_page.downloads_btn.setFocus()
        for control in (view.refresh_btn, view.recover_btn, view.open_folder, view.open_file, grid):
            pos = control.mapTo(view, control.rect().bottomRight())
            self.assertTrue(view.rect().contains(pos))
            QTest.keyClick(self.w.focusWidget(), Qt.Key_Tab)
            self.assertIs(self.w.focusWidget(), control)
            if control is view.refresh_btn:
                self.wait_for(lambda: page.viewport().rect().contains(
                    grid.mapTo(page.viewport(), grid.rect().bottomLeft())))

        def wheel(delta):
            viewport = grid.viewport()
            pos = viewport.rect().center()
            event = QWheelEvent(pos, viewport.mapToGlobal(pos), QPoint(), QPoint(0, delta),
                                Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
            self.app.sendEvent(viewport, event)
            self.assertTrue(event.isAccepted())

        outer.setValue(outer.maximum())
        grid.scrollToTop()
        wheel(120)
        self.assertEqual(inner.value(), 0)
        self.assertLess(outer.value(), outer.maximum())
        before = outer.value()
        wheel(-120)
        self.assertGreater(inner.value(), 0)
        self.assertEqual(outer.value(), before)
        grid.scrollToBottom()
        wheel(-120)
        self.assertGreater(outer.value(), before)

    def test_height_tracks_column_count_even_when_the_tile_width_is_unchanged(self):
        self.w.resize(1145, 720)
        self.root.mkdir(exist_ok=True)
        for i in range(7):
            (self.root/f'{i}.mp4').write_bytes(b'test')
        view = self.view()
        self.ready(view)
        grid = view.list
        # At the standard desktop font the tiles remain 171 px wide, but
        # resizing the profile changes six columns to seven and back.
        for width, rows in ((1145, 2), (1320, 1), (1145, 2)):
            self.w.resize(width, 720)
            self.wait_for(lambda: grid.viewport().height() == rows * grid.gridSize().height())
            self.assertEqual(grid.verticalScrollBar().maximum(), 0)

    def test_folding_during_scan_stays_quiet_and_reopening_refreshes_the_same_grid(self):
        started, release = Event(), Event()
        self.root.mkdir(exist_ok=True)
        (self.root/'ひとつ.mp4').write_bytes(b'first')

        def collect(home, cancel):
            started.set()
            release.wait(6)
            return 0

        with patch('download_audio455.collect', side_effect=collect), \
                patch('media_preview457.preview', return_value=None) as decoder:
            view = self.view()
            account = self.w.account_page
            try:
                self.wait_for(started.is_set)
                account.downloads_btn.click()
                self.assertTrue(view.isHidden())
                self.assertFalse(account.downloads_btn.isChecked())
            finally:
                release.set()
                self.ready(view)
            self.assertFalse(view.previews.active or view.previews.workers)
            decoder.assert_not_called()
            (self.root/'もうひとつ.mp3').write_bytes(b'second')
            account.downloads_btn.click()
            self.assertIs(account.downloads, view)
            self.ready(view)
            self.wait_for(lambda: len(view.previews.cache) == 2)
            self.assertEqual(decoder.call_count, 2)

    def test_recover_only_selected_then_open_refresh_and_detect_replacement(self):
        src = self.old/'歌 #1.mp3'
        src.write_bytes(b'X'*3072)
        (self.old/'other.mp4').write_bytes(b'never selected')
        view = self.view()
        self.ready(view)
        self.assertFalse(view.items or view.open_file.isEnabled())
        self.assertIn('暂无下载', view.message.text())
        with patch('downloads455.QFileDialog.getOpenFileNames', return_value=([str(src)], '')) as picker:
            view.recover_btn.click()
            self.assertEqual(Path(picker.call_args.args[2]), self.old)
        self.ready(view)
        dest = self.root/src.name
        self.assertEqual({item.path for item in view.items}, {dest})
        self.assertEqual(src.read_bytes(), dest.read_bytes())
        row = view.list.item(0).text()
        for expected in ('音频', src.name, '3.0 KB'):
            self.assertIn(expected, row)
        with patch('downloads455.QDesktopServices.openUrl', return_value=True) as launch:
            view.open_folder.click()
            view.open_file.click()
            self.assertEqual([Path(call.args[0].toLocalFile()) for call in launch.call_args_list],
                             [self.root, dest])
            dest.write_bytes(b'changed')
            view.open_file.click()
            self.assertEqual(launch.call_count, 2)
            self.assertIn('刷新', view.message.text())
            view.refresh_btn.click()
            self.ready(view)
            self.assertEqual(view.items[0].size, len(b'changed'))
            launch.return_value = False
            view.open_file.click()
            self.assertIn('无法打开', view.message.text())
            self.assertNotIn(str(self.home), view.message.text())

    def test_cancelled_picker_failed_copy_and_scan_error_allow_retry(self):
        view = self.view()
        self.ready(view)
        with patch('downloads455.QFileDialog.getOpenFileNames', return_value=([], '')):
            view.recover_btn.click()
        self.assertFalse(view.busy)
        with patch('downloads455.QFileDialog.getOpenFileNames',
                   return_value=([str(self.old/'absent.mp4')], '')):
            view.recover_btn.click()
            self.ready(view)
        self.assertIn('未能', view.message.text())
        with patch('downloads455.scan', side_effect=PermissionError(str(self.home))):
            view.refresh_btn.click()
            self.ready(view)
        self.assertNotIn(str(self.home), view.message.text())
        self.assertIn('刷新', view.message.text())
        self.root.mkdir(exist_ok=True)
        (self.root/'ok.mp4').write_bytes(b'ok')
        view.refresh_btn.click()
        self.ready(view)
        self.assertEqual(view.items[0].name, 'ok.mp4')

    def test_long_name_and_metadata_remain_accessible_in_both_palettes(self):
        from PySide6.QtCore import Qt
        from appearance450 import Settings
        self.root.mkdir(exist_ok=True)
        name = '日本語の番組🎙️'*8 + '.mp4'
        (self.root/name).write_bytes(b'media')
        view = self.view()
        self.ready(view)
        row = view.list.item(0)
        self.assertEqual(row.toolTip(), name)
        kind, filename, size, modified = row.data(Qt.UserRole)
        self.assertEqual((kind, filename, size), ('视频', name, '5 B'))
        self.assertRegex(modified, r'\d{4}-\d{2}-\d{2}  \d{2}:\d{2}')
        backgrounds, icons = [], []
        for mode in ('light', 'dark'):
            self.assertTrue(self.w.appearance.apply(None, Settings(theme=mode)))
            row.setSelected(False)
            self.app.processEvents()
            rect = view.list.visualItemRect(row)
            self.assertGreater(rect.height(), view.list.fontMetrics().height())
            image = view.list.viewport().grab(rect).toImage()
            backgrounds.append(image.pixelColor(2, 2).name())
            icons.append(row.icon().pixmap(72, 72).toImage())
            self.assertFalse(icons[-1].isNull())
        self.assertNotEqual(*backgrounds)
        self.assertNotEqual(*icons)

    def test_draw_video_frame_and_album_art_keep_icons_for_missing_or_invalid_media(self):
        from media_preview457 import preview
        from test_media_preview457 import make_audio, make_video
        self.root.mkdir(exist_ok=True)
        make_video(self.root/'画面.mp4')
        make_audio(self.root/'封面.mp3')
        make_audio(self.root/'无图.flac', None)
        (self.root/'损坏.mp4').write_bytes(b'bad')
        original = {p.name: p.read_bytes() for p in self.root.iterdir()}
        with patch('media_preview457.preview', wraps=preview) as decoder:
            view = self.view()
            grid, previews = view.list, view.previews
            grid.setFixedSize(740, 265)
            self.ready(view)
            self.wait_for(lambda: len(previews.cache) == 4)
            for i, item in enumerate(view.items):
                row = grid.item(i)
                self.assertEqual(row.toolTip(), item.name)
                image = previews.image(i)
                if item.name in ('无图.flac', '损坏.mp4'):
                    self.assertIsNone(image)
                    self.assertFalse(row.icon().isNull())
                    continue
                self.assertIsNotNone(image)
                self.assertLessEqual(image.sizeInBytes(), 352 * 198 * 4)
                box = grid.visualItemRect(row)
                sample = grid.viewport().grab(box).toImage()
                color = sample.pixelColor(sample.width()//2, round(50*sample.devicePixelRatio()))
                if item.name == '画面.mp4':
                    self.assertGreater(color.blue(), 200)
                    self.assertGreater(image.width(), image.height())
                else:
                    self.assertGreater(color.red(), 175)
                    self.assertLess(color.green(), 50)
                    self.assertEqual(image.width(), image.height())
            grid.viewport().repaint()
            self.assertEqual(decoder.call_count, 4)
            view.refresh_btn.click()
            self.ready(view)
            self.wait_for(lambda: len(previews.cache) == 4)
            self.assertEqual(decoder.call_count, 6)  # Only failures retry.
            self.assertTrue(all(call.args[0].closed for call in decoder.call_args_list))
        self.assertEqual({p.name: p.read_bytes() for p in self.root.iterdir()}, original)

    def test_visible_only_bounded_decodes_cancel_old_rows_and_evict_offscreen_images(self):
        from PySide6.QtGui import QImage
        self.root.mkdir(exist_ok=True)
        for i in range(65):
            (self.root/f'{i}.mp4').write_bytes(b'video')
        release, calls = Event(), {}

        def decode(stream, video, cancel):
            calls[Path(stream.name)] = cancel
            release.wait(6)
            return QImage(40, 20, QImage.Format_RGB32)

        with patch('media_preview457.preview', side_effect=decode), patch('download_previews457._LIMIT', 3):
            view = self.view()
            grid, previews = view.list, view.previews
            grid.setFixedSize(410, 310)
            try:
                self.ready(view)
                self.wait_for(lambda: len(calls) == 2)
                self.assertEqual(set(calls), {item.path for item in view.items[:2]})
                grid.scrollToBottom()
                self.wait_for(lambda: all(cancel.is_set() for cancel in calls.values()))
                self.assertEqual(len(previews.workers), 2)
            finally:
                release.set()
            for move in (grid.scrollToBottom, grid.scrollToTop):
                move()
                rows = list(grid.visible_rows())
                self.assertEqual(rows, [i for i in range(grid.count())
                                        if grid.visualItemRect(grid.item(i)).intersects(grid.viewport().rect())])
                self.wait_for(lambda: all(previews.image(i) is not None for i in rows))
                self.assertLessEqual(len(previews.cache), max(len(rows), 3))
            self.assertLessEqual(len(calls), 8)
            self.assertEqual(len(previews.cache), 4)  # More visible tiles than normal cache slots.
            self.assertFalse(set(view.items[-3:]).intersection(previews.cache))
            grid.setFixedSize(220, 310)
            self.wait_for(lambda: len(previews.cache) == 3)
            self.assertTrue(all(previews.image(i) is not None for i in grid.visible_rows()))

    def test_reopen_and_refresh_same_row_before_the_original_decoder_returns(self):
        from PySide6.QtGui import QImage
        self.root.mkdir(exist_ok=True)
        path = self.root/'test.mp4'
        path.write_bytes(b'a')
        release, calls = Event(), []

        def delayed(home, item, cancel):
            calls.append(cancel)
            if item.size == 1:
                release.wait(6)
            image = QImage(40, 20, QImage.Format_RGB32)
            image.fill(0xff000000 + item.size)
            return image

        with patch('download_previews457._read', side_effect=delayed):
            view = self.view()
            previews = view.previews
            try:
                self.wait_for(lambda: len(calls) == 1)
                self.w.account_page.downloads_btn.click()
                self.assertTrue(calls[0].is_set())
                path.write_bytes(b'bb')
                self.w.account_page.downloads_btn.click()
                self.wait_for(lambda: previews.image(0) is not None)
                self.assertFalse(release.is_set())
                self.assertEqual(previews.image(0).pixelColor(0, 0).blue(), 2)
                path.write_bytes(b'ccc')
                view.refresh_btn.click()
                self.assertIsNone(previews.image(0))
                self.wait_for(lambda: previews.image(0) is not None)
                self.assertEqual(previews.image(0).pixelColor(0, 0).blue(), 3)
            finally:
                release.set()
                self.wait_for(lambda: not previews.workers)
            self.assertEqual(len(calls), 3)
            self.assertEqual(previews.image(0).pixelColor(0, 0).blue(), 3)

    def test_inflight_results_cannot_survive_leaving_refresh_profile_change_or_close(self):
        from PySide6.QtGui import QImage
        self.root.mkdir(exist_ok=True)
        (self.root/'clip.mp4').write_bytes(b'video')
        release, started = Event(), []

        def slow(home, item, cancel):
            started.append(cancel)
            release.wait(6)
            # Simulate an already-decoded image queued just as cancellation arrived.
            return QImage(40, 20, QImage.Format_RGB32)

        with patch('download_previews457._read', side_effect=slow):
            view = self.view()
            previews = view.previews
            try:
                self.wait_for(lambda: len(started) == 1)
                self.w.account_page.downloads_btn.click()
                self.assertTrue(started[-1].is_set())
                release.set()
                self.wait_for(lambda: not previews.workers)
                self.assertFalse(previews.cache)
                release.clear()
                self.w.account_page.downloads_btn.click()
                self.wait_for(lambda: len(started) == 2)
                view.refresh_btn.click()
                self.assertTrue(started[-1].is_set())
                self.ready(view)
                with patch.object(self.w, 'study_home', self.old):
                    release.set()
                    self.wait_for(lambda: not previews.workers)
                    self.assertFalse(previews.cache)
                release.clear()
                view.refresh_btn.click()
                self.wait_for(lambda: len(started) == 3)
                self.assertTrue(self.w.close())
                self.assertTrue(started[-1].is_set())
            finally:
                release.set()
                self.wait_for(lambda: not previews.workers)
            self.assertFalse(previews.cache)

    def test_grid_reflows_from_one_to_many_columns_without_losing_the_selection(self):
        from PySide6.QtWidgets import QListWidget
        self.root.mkdir(exist_ok=True)
        for i in range(24):
            ext = '.m4a' if i%2 else '.mp4'
            (self.root/f'{i} 本日のニュース{ext}').write_bytes(b'no actual media')
        view = self.view()
        self.ready(view)
        grid = view.list
        self.assertEqual(grid.viewMode(), QListWidget.IconMode)
        self.assertEqual(grid.movement(), QListWidget.Static)
        self.assertEqual(grid.resizeMode(), QListWidget.Adjust)
        self.assertTrue(grid.isWrapping())
        icons = {item.kind: grid.item(i).icon().pixmap(72, 72).toImage()
                 for i, item in enumerate(view.items)}
        self.assertNotEqual(icons['视频'], icons['音频'])
        grid.setCurrentRow(7)
        selected = view.items[7].path
        for width, columns in ((220, 1), (410, 2), (900, 5), (905, 5), (410, 2)):
            with self.subTest(width=width):
                grid.setFixedSize(width, 410)
                self.app.processEvents()
                boxes = [grid.visualItemRect(grid.item(i)) for i in range(grid.count())]
                self.assertEqual(sum(b.top() == boxes[0].top() for b in boxes), columns)
                self.assertEqual(grid.horizontalScrollBar().maximum(), 0)
                self.assertTrue(all(0 <= b.left() <= b.right() < grid.viewport().width() for b in boxes))
                self.assertEqual(view.items[grid.currentRow()].path, selected)
                self.assertTrue(grid.item(7).isSelected())
        (self.root/'new.mp4').write_bytes(b'new')
        view.refresh_btn.click()
        self.ready(view)
        self.assertEqual(view.items[grid.currentRow()].path, selected)

    def test_keyboard_double_click_and_blank_area_open_only_the_requested_file(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        self.root.mkdir(exist_ok=True)
        for i in range(5):
            (self.root/f'番組 {i}.mp4').write_bytes(b'video')
        view = self.view()
        self.ready(view)
        grid = view.list
        grid.setFixedSize(570, 440)
        grid.setFocus()
        self.app.processEvents()
        with patch('downloads455.QDesktopServices.openUrl', return_value=True) as launch:
            QTest.keyClick(grid, Qt.Key_Right)
            self.assertEqual(grid.currentRow(), 1)
            QTest.keyClick(grid, Qt.Key_Down)
            self.assertEqual(grid.currentRow(), 4)
            launch.assert_not_called()
            QTest.keyClick(grid, Qt.Key_Return)
            self.assertEqual(launch.call_count, 1)
            self.assertEqual(Path(launch.call_args.args[0].toLocalFile()), view.items[4].path)
            target = grid.visualItemRect(grid.item(2)).center()
            QTest.mouseClick(grid.viewport(), Qt.LeftButton, pos=target)
            QTest.mouseDClick(grid.viewport(), Qt.LeftButton, pos=target)
            self.assertEqual(launch.call_count, 2)
            self.assertEqual(Path(launch.call_args.args[0].toLocalFile()), view.items[2].path)
            blank = grid.visualItemRect(grid.item(4)).center()
            blank.setX(target.x())
            self.assertIsNone(grid.itemAt(blank))
            QTest.mouseClick(grid.viewport(), Qt.LeftButton, pos=blank)
            QTest.mouseDClick(grid.viewport(), Qt.LeftButton, pos=blank)
            QTest.keyClick(grid, Qt.Key_Return)
            self.assertEqual(launch.call_count, 2)
            self.assertFalse(view.open_file.isEnabled())

    def test_elision_preserves_suffix_and_unicode_at_narrow_widths(self):
        from download_icons456 import _lines
        font = self.w.font()
        name = '放送部🎙️特別編👩‍🚀'*8 + '.webm'
        for width in (1, 16, 52, 100, 132, 160, 191, 225):
            with self.subTest(width=width):
                lines = _lines(name, font, width)
                self.assertLessEqual(len(lines), 2)
                self.assertNotIn('\ufffd', ''.join(lines))
                if width >= 100:
                    self.assertTrue(lines[-1].endswith('.webm'))

    def test_single_and_batch_cannot_redirect_downloads_to_the_legacy_directory(self):
        from import_video import SaveDialog
        from tasks353 import TaskDialog
        w = self.w
        self.assertEqual(w.location, self.root)
        self.assertEqual(w.preferred_quality, 80)
        self.root.mkdir(exist_ok=True)
        path = self.root/'video.mp4'
        path.write_bytes(b'old')
        d = SaveDialog(w, path)
        self.assertFalse(d.go.isEnabled())
        with patch('import_video.QInputDialog.getText', return_value=('../other', True)):
            d.choose()
        self.assertEqual(Path(d.path.text()), path)
        with patch('import_video.QInputDialog.getText', return_value=('新名字', True)):
            d.choose()
        self.assertEqual(Path(d.path.text()), self.root/'新名字.mp4')
        self.assertTrue(d.go.isEnabled())
        d.reject()
        tasks = TaskDialog(w)
        tasks.links.setPlainText('https://example.org/video.mp4')
        saved = []

        def transfer(url, dest, stop, emit, *_):
            saved.append(dest)
            emit('saved', dest)

        with patch('tasks353.worker', side_effect=transfer):
            tasks.enqueue()
            self.wait_for(lambda: w.transfers[-1].state == '完成')
        self.assertEqual(saved, [self.root/'video (2).mp4'])
        self.assertEqual(path.read_bytes(), b'old')
        self.assertEqual(library.read(w.preference_file, {})['directory'], str(self.old))
        self.assertFalse(any(self.old.iterdir()))

    def test_slow_collection_is_off_thread_and_late_results_are_ignored_on_close(self):
        started, release, done = Event(), Event(), Event()

        def collect(home, cancel=None):
            started.set()
            release.wait(8)
            done.set()
            return 0

        with patch('download_audio455.collect', side_effect=collect):
            try:
                view = self.view()
                self.wait_for(started.is_set)
                self.assertTrue(view.busy)
                token = view.task
                self.assertTrue(self.w.close())
                self.assertTrue(token.is_set())
                view.finished.emit(token, ('old',), 'stale')
            finally:
                release.set()
                self.wait_for(done.is_set)
        self.app.processEvents()
        self.assertFalse(view.items or view.busy)
        self.assertNotEqual(view.message.text(), 'stale')
