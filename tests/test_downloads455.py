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
        self.w.switch('account')
        account = self.w.account_page
        account.downloads_btn.click()
        self.assertTrue(account.downloads.isVisible())
        return account.downloads

    def ready(self, view):
        self.wait_for(lambda: not view.busy)
        self.assertTrue(view.refresh_btn.isEnabled())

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
