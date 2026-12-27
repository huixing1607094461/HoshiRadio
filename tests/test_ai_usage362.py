"""Content-free local accounting tests for 3.6.2."""
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys_path = Path(__file__).resolve().parents[1] / 'src'
import sys
sys.path.insert(0, str(sys_path))

from ai_usage362 import FILE, UsageStore, track, validate


class Usage(unittest.TestCase):
    def test_success_unknown_failure_and_report(self):
        with tempfile.TemporaryDirectory() as folder:
            store = UsageStore(Path(folder))
            with track(store, '单句', '节目甲') as ledger:
                ledger.finish(None, True)
            with track(store, '追问', '节目甲') as ledger:
                ledger.finish(120, True)
            with self.assertRaises(RuntimeError):
                with track(store, '选段', '节目乙'):
                    raise RuntimeError('模拟失败')
            report = store.report()
            self.assertEqual(report['month_tokens'], 120)
            self.assertEqual(report['month_unknown'], 1)
            self.assertEqual(report['month_failed'], 1)
            self.assertIn(('节目甲', '单句', 1, 1, 0, 1, 0, 0.0), report['month_rows'])
            db = sqlite3.connect(Path(folder) / FILE)
            try:
                validate(db)
                names = {r[1] for r in db.execute('PRAGMA table_info(requests)')}
                self.assertNotIn('prompt', names)
                self.assertNotIn('response', names)
                self.assertNotIn('key', names)
            finally:
                db.close()

    def test_price_and_budget_are_local_estimates(self):
        with tempfile.TemporaryDirectory() as folder:
            store = UsageStore(Path(folder))
            store.configure(2.5, 30)
            store.record('通读', '节目', 1000000)
            report = store.report()
            self.assertAlmostEqual(report['month_estimate'], 2.5)
            self.assertEqual(report['budget'], 30)
