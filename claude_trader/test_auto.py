"""自动调度离线自测：python3 claude_trader/test_auto.py"""
import os
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

import test_trader as tt
import auto

os.environ.update(APCA_API_KEY_ID="x", APCA_API_SECRET_KEY="x")


class AutoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        auto.HOME = Path(self.tmp.name)
        auto.LOG = auto.HOME / "auto.log"
        auto.notify = lambda m: self.notes.append(m)
        self.notes, self.reports = [], []
        self.csv = auto.HOME / "e.csv"
        self.csv.write_text("symbol,date,status\nNVDA,2026-06-01,estimate\n")
        self.fake = tt.Fake({"NVDA"})
        (auto.HOME / "SUBMIT").touch()

    def tearDown(self):
        self.tmp.cleanup()

    def tick(self, now):
        submit = (auto.HOME / "SUBMIT").exists()
        return auto.tick(
            make=lambda: tt.T.Trader(api=self.fake, now=now, home=auto.HOME,
                                     earnings=self.csv, submit=submit, sleep=lambda s: None),
            report=self.reports.append, sync=lambda: None)

    def span(self, a, b, fill_at=None):
        while a < b:
            if fill_at and a >= fill_at:
                self.fake.fill("NVDA", 145)
                fill_at = None
            self.tick(a)
            a += timedelta(minutes=5)

    def test_two_days(self):
        self.span(tt.when(tt.D0, 16), tt.when(tt.D0, 23, 55))
        self.assertEqual((self.reports, self.fake.posts), ([tt.D0], 0))
        self.span(tt.when(tt.D1, 0), tt.when(tt.D1, 16), fill_at=tt.when(tt.D1, 9, 31))
        self.assertEqual([o["side"] for o in self.fake.orders], ["buy", "sell"])
        self.assertEqual(self.fake.orders[1]["type"], "stop")
        self.assertEqual(self.notes, [])

    def test_switch_off_lists_only(self):
        (auto.HOME / "SUBMIT").unlink()
        self.span(tt.when(tt.D0, 16), tt.when(tt.D0, 23, 55))
        self.span(tt.when(tt.D1, 0), tt.when(tt.D1, 16))
        self.assertEqual(self.fake.posts, 0)
        self.assertIn("[仅列出]", auto.LOG.read_text())

    def test_missed_open_does_not_chase(self):
        self.span(tt.when(tt.D0, 16), tt.when(tt.D0, 23, 55))
        self.span(tt.when(tt.D1, 9, 28), tt.when(tt.D1, 16))
        self.assertEqual(self.fake.posts, 0)

    def test_failure_is_reported(self):
        self.fake.pos["XYZ"] = dict(symbol="XYZ", qty="1", avg_entry_price="1",
                                    current_price="1", unrealized_pl="0")
        self.assertEqual(self.tick(tt.when(tt.D1, 10)), 1)
        self.assertIn("XYZ", self.notes[0])


if __name__ == "__main__":
    unittest.main()
