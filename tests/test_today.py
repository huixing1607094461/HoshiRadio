"""Only synthetic courses, clocks and cards."""
from contextlib import closing
from datetime import date, timedelta
import sqlite3
import sys
import unittest
from unittest.mock import patch

import test_library as library
from archive35 import backup, restore
from today import Activity, FILE, DEFAULTS, cards, midnight
import review354
import rounds413


class Ledger(library.Fixtures):
    def setUp(self):
        super().setUp()
        self.day = date(2026,12,26)
        self.now = midnight(self.day)
        self.clock = Activity(self.home,lambda:self.now)

    def advance(self,seconds):
        while seconds:
            step = min(seconds,10)
            self.now += step
            self.clock.tick()
            seconds -= step

    def test_idle_overlap_resume_and_leave(self):
        c = self.clock
        c.tick(reading=True)
        self.advance(240)
        c.tick(playing=True)
        self.advance(90)
        c.tick(playing=False)
        self.advance(60)
        c.tick(reading=True)
        self.advance(325)
        c.tick(audio=4)
        self.advance(12)
        c.tick(reading=True)
        self.advance(3)
        c.tick(leave=True)
        self.advance(20)
        c.flush()
        self.assertEqual(c.summary(self.day)[0],{self.day:637})

    def test_midnight_two_windows_restart(self):
        self.now -= 5
        a = Activity(self.home,lambda:self.now)
        a.tick(playing=True)
        self.now += 5
        self.clock.tick(reading=True)
        self.now += 8
        a.flush()
        self.now += 2
        self.clock.flush()
        days,n,goals = Activity(self.home).summary(self.day)
        self.assertEqual(days,{self.day-timedelta(days=1):5,self.day:10})
        self.assertEqual((n,goals),(0,list(DEFAULTS)))

    def test_suspend_and_no_backfill(self):
        self.clock.tick(reading=True)
        self.now += 7200
        self.clock.flush()
        self.assertFalse(self.clock.path.exists())
        self.assertEqual(self.clock.summary(self.day)[0],{})

    def test_marks_goals_old_backup_and_invalid_restore(self):
        old = self.home/'old.zip'
        backup(self.home,old)
        for _ in range(2):
            self.clock.mark(self.folder,'synthetic cue')
        self.clock.flush([0,5,10,15,20])
        restore(self.home,old)
        expected = ({},1,[0,5,10,15,20])
        self.assertEqual(self.clock.summary(self.day),expected)
        target = self.home/'daily.zip'
        backup(self.home,target)
        self.clock.flush(DEFAULTS)
        restore(self.home,target)
        self.assertEqual(self.clock.summary(self.day),expected)
        with closing(sqlite3.connect(self.home/FILE)) as db,db:
            db.execute('UPDATE goals SET value=-1')
        bad = self.home/'bad.zip'
        backup(self.home,bad)
        restore(self.home,target)
        with self.assertRaises(ValueError):
            restore(self.home,bad)
        self.assertEqual(self.clock.summary(self.day),expected)

    def test_round_quota_tracks_the_homepage_after_manual_ratings_and_deletion(self):
        path = self.home/'cards.sqlite3'
        now = int(self.now) + 15
        with closing(sqlite3.connect(path)) as db:
            db.execute('CREATE TABLE cards(id INTEGER PRIMARY KEY,word,base,pos,days,due)')
            db.executemany('INSERT INTO cards VALUES(?,?,?,?,?,0)', [
                (1, '食べて', '食べる', '动词', 0), (2, '食べた', '食べる', '动词', 0),
                (3, '駅', '駅', '名词', 0), (4, '行ってきます', '', '表达', 0),
                (5, '朝', '朝', '名词', 7)])
            db.commit()

            def check(expected):
                state = rounds413.prepare(db, now, daily=1)
                self.assertEqual((state.learned, cards(path, now)['new']), (expected, expected))
                return set(state.ids)

            # Manual study counts too. An old interval, an expression and a
            # second example of an already learned word consume no extra slots.
            for card in (5, 4, 1):
                review354.grade_card(db, card, 2, now)
            self.assertEqual(check(1), {2})
            review354.grade_card(db, 2, 0, now)
            self.assertEqual(check(1), set())
            review354.remove_card(db, 1)
            self.assertEqual(check(1), set())
            review354.remove_card(db, 2)
            self.assertEqual(check(0), {3})
            self.assertEqual(cards(path, now)['attempts'], 4)

    def test_word_and_card_counts(self):
        path = self.home/'cards.sqlite3'
        with closing(sqlite3.connect(path)) as db:
            db.execute('CREATE TABLE cards(id INTEGER PRIMARY KEY,word,base,pos,days,due)')
            db.executemany("INSERT INTO cards VALUES(?,?,?,'',0,0)",
                           [(1,'食べて','食べる'),(2,'食べた','食べる'),(3,'','')])
            db.commit()
            for i,(card,grade) in enumerate([(1,2),(2,3),(3,0),(3,1),(3,2),(1,0)]):
                review354.grade_card(db,card,grade,int(self.now)+i)
        stats = cards(path,self.now+10)
        self.assertEqual((stats['new'],stats['reviewed'],stats['attempts']),(1,3,6))
        self.assertEqual((stats['forgotten'],stats['hard'],stats['practiced']),({1},set(),1))


@unittest.skipUnless(sys.platform=='win32','Windows desktop')
class Dashboard(library.Fixtures):
    launch = library.Interface.launch
    wait_for = library.Interface.wait_for

    def setUp(self):
        super().setUp()
        from Hasu import QApplication
        self.app = QApplication.instance() or QApplication([])
        self.enterContext(patch('workspace35.HOME',self.home))
        self.enterContext(patch('teaching_settings.settings_path',return_value=self.home/'fake.dpapi'))

    def test_new_user(self):
        (self.folder/'turbo10.json').unlink()
        w = self.launch()
        self.assertEqual(w.current_page(),'home')
        with patch.object(w,'browse') as browse:
            w.today.resume.click()
            browse.assert_called_once()
        self.assertFalse(w.today.actions[2][-1].isEnabled())
        self.assertFalse((self.home/FILE).exists())
        self.assertFalse(w.db_path.exists())

    def test_resume_and_activity(self):
        w = self.launch()
        w.today.resume.click()
        self.wait_for(lambda:w.player.duration()>0)
        w.player.play()
        self.wait_for(lambda:w.today.activity.playing and w.player.position()>100)
        w.player.pause()
        self.assertFalse(w.today.activity.playing)
        w.lines.setCurrentRow(1)
        w.player.setPosition(5100)
        w.learned.click()
        w.nav['home'].click()
        self.assertEqual(w.today.values[3],1)
        self.assertEqual(w.today.activity.read_until,0)
        self.assertTrue(w.today.activity.summary(date.today())[0])
        w.close()
        w = self.launch()
        w.today.resume.click()
        self.wait_for(lambda:w.player.position()>4500)
        self.assertEqual(w.lines.currentRow(),1)
        self.assertTrue(w.learned.isChecked())

    def test_listening_history_survives_backup_and_rejects_damaged_snapshot(self):
        import listening423 as listening
        w = self.launch()
        w.today.resume.click()
        self.wait_for(lambda:w.player.duration()>0)
        w.today.activity.flush(DEFAULTS)
        old = self.home/'without-listening.zip'
        backup(self.home,old)
        cue = listening.items(w)[0]
        listening.rate(w,cue,1)
        w.release_media()
        saved = self.home/'listening.zip'
        backup(self.home,saved)
        safety = restore(self.home,old)
        self.assertFalse(listening.valid(w,cue))
        self.assertFalse(listening.history(w,listening.items(w)[0]))
        restore(self.home,safety)
        cue = listening.items(w)[0]
        self.assertEqual([grade for _,grade in listening.history(w,cue)],[1])
        with closing(sqlite3.connect(self.home/FILE)) as db,db:
            db.execute('ALTER TABLE listening423 RENAME TO old_listening')
            db.execute('CREATE TABLE listening423 AS SELECT id,lesson,token,at,5 AS grade FROM old_listening')
        bad = self.home/'invalid-listening.zip'
        backup(self.home,bad)
        restore(self.home,saved)
        cue = listening.items(w)[0]
        with self.assertRaises(ValueError):
            restore(self.home,bad)
        self.assertEqual([grade for _,grade in listening.history(w,cue)],[1])
        self.assertEqual(w.today.activity.summary(date.today())[2],list(DEFAULTS))

    def test_daily_groups_reveal_and_grade(self):
        w = self.launch()
        w.save_card('manual','',0,0,'はい。','是。','',b'')
        w.today.refresh()
        w.today.actions[0][-1].click()
        p = w.collection
        p.show_answer()
        p.grade(0)
        w.switch('home')
        self.assertEqual(w.today.info['forgotten'],w.today.info['hard'])
        w.today.actions[2][-1].click()
        self.assertEqual(w.current_page(),'review')
        self.assertTrue(p.reveal.isVisible())
        self.assertFalse(p.answer.toPlainText())
        p.show_answer()
        p.grade(2)
        self.assertFalse(p.ids)
        w.switch('home')
        self.assertEqual(w.today.values[4],1)
        self.assertFalse(w.today.info['hard'])
        self.assertEqual(w.today.info['attempts'],2)
        self.assertEqual(w.today.values[2],1)

    def test_goals_and_keyboard(self):
        from PySide6.QtCore import QTimer, Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QSpinBox
        w = self.launch()
        def disable_minutes():
            dialog = self.app.activeModalWidget()
            dialog.findChildren(QSpinBox)[0].setValue(0)
            dialog.accept()
        QTimer.singleShot(0,disable_minutes)
        w.today.settings.click()
        self.assertTrue(w.today.metrics[0][1].isHidden())
        # WA_DontShowOnScreen has no active native window to route shortcuts.
        from PySide6.QtGui import QShortcut
        f8 = next(k for k in w.findChildren(QShortcut) if k.key().toString()=='F8')
        f8.activated.emit()
        self.assertFalse(w.blind.isChecked())
        w.today.resume.click()
        self.wait_for(lambda:w.player.duration()>0)
        f8.activated.emit()
        self.assertTrue(w.blind.isChecked())
        f8.activated.emit()
        QTest.keyClick(w.edit,Qt.Key_Left)
        self.assertGreater(w.today.activity.read_until,w.today.activity.last)
        w.close()
        self.assertEqual(self.launch().today.goals[0],0)
