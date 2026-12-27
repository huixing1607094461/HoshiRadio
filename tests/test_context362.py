"""Desktop coverage for 3.6.2 context questions with a simulated model."""
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import test_library as library


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop')
class ContextQuestions(library.Fixtures):
    launch = library.Interface.launch
    wait_for = library.Interface.wait_for

    def setUp(self):
        super().setUp()
        from Hasu import QApplication, QMessageBox
        self.app = QApplication.instance() or QApplication([])
        self.enterContext(patch('workspace35.HOME', self.home))
        self.enterContext(patch('teaching_settings.settings_path', return_value=self.home/'fake.dpapi'))
        self.api = self.enterContext(patch('Hasu.completion', return_value='模拟回答'))
        self.question = self.enterContext(patch('context362.QMessageBox.question', return_value=QMessageBox.Yes))
        self.w = self.launch()
        self.w.shelf.continue_top()
        self.wait_for(lambda: self.w.player.duration() > 0)

    def open(self, rows=None):
        self.w.open_context(rows)
        self.app.processEvents()
        return self.w.context_dialog

    def finish(self, dialog):
        self.wait_for(lambda: not dialog.busy and not self.w.tasks.unfinished_tasks)
        self.w.tick()

    def test_single_question_continues_and_saves_without_endpoint(self):
        d = self.open()
        d.set_question('说得更简单')
        d.send()
        self.finish(d)
        self.assertEqual(self.api.call_count, 1)
        self.assertIn('模拟回答', d.history.toPlainText())
        path = self.folder / 'questions362.json'
        saved = json.loads(path.read_text('utf8'))
        self.assertEqual(saved[d.key][0]['question'], '说得更简单')
        self.assertNotIn('localhost', path.read_text('utf8'))
        d.set_question('这个助词为什么这样用？')
        d.send()
        self.finish(d)
        self.assertEqual(len(d.entries), 2)

    def test_decline_does_not_request_and_edit_starts_new_key(self):
        from Hasu import QMessageBox
        d = self.open()
        d.set_question('说得更简单')
        self.question.return_value = QMessageBox.No
        d.send()
        self.api.assert_not_called()
        self.question.return_value = QMessageBox.Yes
        d.set_question('说得更简单')
        d.send()
        self.finish(d)
        old_key = d.key
        self.w.edit.setText('別の文です。')
        self.w.correct()
        d2 = self.open()
        self.assertNotEqual(old_key, d2.key)
        self.assertFalse(d2.entries)

    def test_passage_question_uses_selection_scope(self):
        self.w.passage.rows = (0, 1)
        d = self.open((0, 1))
        self.assertEqual(d.mode, 'passage')
        d.set_question('这里是什么变形？')
        d.send()
        self.finish(d)
        self.assertEqual(self.api.call_count, 1)
        material = self.api.call_args.args[2]
        self.assertEqual(material['范围'], '选段')
        self.assertEqual(material['用户问题'], '这里是什么变形？')
