"""Calendar boundaries, accessible selection and saved activity in synthetic libraries."""
from calendar import Calendar
from contextlib import closing
from datetime import date
import sqlite3
import sys
import unittest
from unittest.mock import patch

import test_library as library
import test_playlist424 as clips
import test_stats440 as daily
import heat441
import review354 as review
import today


class CalendarLayout(unittest.TestCase):
    def test_six_monday_first_weeks_cover_only_the_selected_month(self):
        for day in (date.min, date(2024, 2, 29), date(2100, 2, 28), date(2021, 5, 31),
                    date(2023, 12, 31), date(2024, 1, 1), date.max):
            with self.subTest(day=day):
                weeks = Calendar(firstweekday=0).monthdayscalendar(day.year, day.month)
                expected = [day.replace(day=n) if n else None for week in weeks for n in week]
                cells = heat441.month_cells(day)
                self.assertEqual(list(cells), expected+[None]*(42-len(expected)))
                dates = [d for d in cells if d]
                self.assertEqual(heat441.month_bounds(day), (dates[0], dates[-1]))

    def test_exact_duration_thresholds_and_missing_time_have_distinct_legend_entries(self):
        self.assertEqual(len(set(heat441.COLORS)), 8)
        self.assertEqual(len(set(heat441.LABELS)), 8)
        for missing in (None, 0, -1, float('inf'), float('nan')):
            self.assertEqual(heat441.level(missing), 0)
        self.assertEqual(heat441.level(.01), 1)
        for level, minutes in enumerate((5, 10, 20, 30, 45, 60), 2):
            self.assertEqual(heat441.level(minutes*60-.01), level-1)
            self.assertEqual(heat441.level(minutes*60), level)
        self.assertEqual(heat441.level(24*3600), 7)


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class CalendarWindow(library.Fixtures):
    launch = library.Interface.launch
    open_stats = daily.Dashboard.open_stats
    values = daily.Dashboard.values

    def setUp(self):
        super().setUp()
        from Hasu import QApplication
        from PySide6.QtCore import QDate
        self.app = QApplication.instance() or QApplication([])
        self.enterContext(patch('workspace35.HOME', self.home))
        self.enterContext(patch('Hasu.HOME', self.home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.home/'fake.dpapi'))
        self.addCleanup(clips.Playlist.check_callbacks, self, self.enterContext(patch('sys.excepthook')))
        self.w = self.launch()
        self.day = date(2024, 3, 3)
        self.clock = self.enterContext(patch('stats_ui.QDate', wraps=QDate))
        self.clock.currentDate.return_value = QDate(2024, 3, 3)

    def seed(self):
        # Five seconds in February. The first eight seconds in March overlap another window.
        midnight = today.midnight(date(2024, 3, 1))
        mark = (self.folder, 'key')
        daily.logged(self.home, midnight-5, 13, mark)
        daily.logged(self.home, midnight, 10, mark, mark)
        daily.logged(self.home, today.midnight(self.day), 65)
        self.w.save_card('manual', '', 0, 0, '駅へ。', '', '', b'', ('駅', 'えき', '駅', '名词', '车站'))
        with closing(self.w.connect_cards()) as db:
            at = int(today.midnight(date(2024, 3, 2)))
            for grade in (0, 2):
                review.grade_card(db, 1, grade, at)

    def selected(self, d, day):
        self.assertEqual(d.day.date().toPython(), day)
        self.assertEqual([key for key, b in d.heat.buttons.items() if b.isChecked()], [day])

    def click(self, d, day):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        button = d.heat.buttons[day]
        self.assertTrue(button.isEnabled() and button.isVisible())
        QTest.mouseClick(button, Qt.LeftButton)
        self.selected(d, day)

    def test_mouse_selects_rating_only_and_short_days_without_inventing_minutes(self):
        self.seed()
        d = self.open_stats()
        first, rated = date(2024, 3, 1), date(2024, 3, 2)
        self.assertEqual(set(d.heat.buttons), {first, rated, self.day})
        self.assertEqual(self.values(d)[0], '01:05')
        self.assertIn('03/03', d.streak.text())
        self.assertIn('4 天', d.streak.text())
        self.assertIn('<1分', d.heat.buttons[first].text())
        button = d.heat.buttons[rated]
        self.assertIn('评', button.text())
        for text in (button.toolTip(), button.accessibleName()):
            self.assertIn(rated.isoformat(), text)
            self.assertIn('无时长', text)
            self.assertIn('2次', ''.join(text.split()))
        self.click(d, rated)
        self.assertEqual(self.values(d), ('—', '0句', '1张', '2次', '1词'))
        self.click(d, first)
        self.assertEqual(self.values(d), ('00:10', '1句', '0张', '0次', '0词'))
        self.assertIn('4 天', d.streak.text())
        d.previous.click()
        self.selected(d, date(2024, 2, 29))
        self.assertEqual(self.values(d)[:2], ('00:05', '1句'))
        self.assertIn('02/29', d.streak.text())
        self.assertIn('1 天', d.streak.text())
        self.click(d, date(2024, 2, 28))
        self.assertEqual(self.values(d), ('—', '0句', '0张', '0次', '0词'))
        d.reject()

    def test_each_color_band_also_exposes_the_duration_without_color(self):
        minutes = (0, 1, 5, 10, 20, 30, 45, 60)
        days = [date(2024, 2, n) for n in range(1, len(minutes)+1)]
        for day, n in zip(days, minutes):
            daily.logged(self.home, today.midnight(day), n*60)
        d = self.open_stats()
        d.prev_month.click()
        for day, n, color in zip(days, minutes, heat441.COLORS):
            button = d.heat.buttons[day]
            self.assertIn(color, button.styleSheet())
            self.assertIn(day.isoformat(), button.accessibleName())
            if n:
                self.assertIn(f'{n}分', button.text())
                self.assertIn('有效时长', button.accessibleName())
            else:
                self.assertIn('无时长', button.accessibleName())
        self.click(d, days[-1])
        self.assertEqual(self.values(d)[0], '1:00:00')
        d.reject()

    def test_keyboard_moves_by_day_or_week_and_never_selects_a_future_or_blank_cell(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        d = self.open_stats()
        chosen = []
        d.heat.chosen.connect(chosen.append)
        d.heat.buttons[self.day].setFocus()
        for key in (Qt.Key_Right, Qt.Key_Down):
            QTest.keyClick(d.heat.buttons[self.day], key)
            self.selected(d, self.day)
        self.assertFalse(chosen)
        d.prev_month.click()
        d.heat.buttons[date(2024, 2, 3)].setFocus()
        for key, day in ((Qt.Key_Left, 2), (Qt.Key_Down, 9), (Qt.Key_Right, 10), (Qt.Key_Up, 3),
                         (Qt.Key_Return, 3), (Qt.Key_Space, 3)):
            chosen.clear()
            QTest.keyClick(d.heat.buttons[d.day.date().toPython()], key)
            current = date(2024, 2, day)
            self.selected(d, current)
            self.assertEqual(chosen, [current])
            self.assertIs(d.focusWidget(), d.heat.buttons[current])
        self.assertTrue(d.isVisible())
        d.reject()

    def test_month_navigation_clamps_day_and_refresh_reads_one_bounded_range(self):
        from PySide6.QtCore import QDate
        with patch('today.summary_range', wraps=today.summary_range) as read:
            d = self.open_stats()
            read.assert_called_once_with(self.home, date(2024, 3, 1), self.day, db_path=self.w.db_path)
            self.assertFalse(d.next_month.isEnabled())
            d.day.setDate(QDate(2023, 12, 31))
            self.selected(d, date(2023, 12, 31))
            d.next_month.click()
            self.selected(d, date(2024, 1, 31))
            read.reset_mock()
            d.next_month.click()
            self.selected(d, date(2024, 2, 29))
            read.assert_called_once_with(self.home, date(2024, 2, 1), date(2024, 2, 29), db_path=self.w.db_path)
            d.next_month.click()
            self.selected(d, self.day)
            self.assertFalse(d.next_month.isEnabled())
        d.reject()

    def test_crossing_month_end_updates_today_but_retains_explicit_history(self):
        from PySide6.QtCore import QDate
        d = self.open_stats()
        self.clock.currentDate.return_value = QDate(2024, 4, 1)
        d.check_date()
        self.selected(d, date(2024, 4, 1))
        self.assertEqual(len(d.heat.buttons), 1)
        d.previous.click()
        self.clock.currentDate.return_value = QDate(2024, 4, 2)
        d.check_date()
        self.selected(d, date(2024, 3, 31))
        self.assertEqual(len(d.heat.buttons), 31)
        d.reject()

    def test_locked_activity_clears_the_old_month_and_retry_restores_selection(self):
        self.seed()
        d = self.open_stats()
        rated = date(2024, 3, 2)
        self.click(d, rated)
        with closing(sqlite3.connect(self.home/today.FILE)) as db:
            db.execute('BEGIN EXCLUSIVE')
            try:
                d.refresh_btn.click()
                self.assertFalse(d.heat.buttons or d.streak.text())
                self.assertEqual(self.values(d), ('—',)*5)
                self.assertIn('无法读取', d.message.text())
            finally:
                db.rollback()
        d.refresh_btn.click()
        self.selected(d, rated)
        self.assertEqual(self.values(d), ('—', '0句', '1张', '2次', '1词'))
        d.reject()
