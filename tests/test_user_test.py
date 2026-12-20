"""Synthetic fixtures for the opt-in task summary. These are not study results."""
import json
from pathlib import Path
import tempfile
import unittest

from scripts.summarize_user_test import summarize


class StudyTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for group in ("solo", "assisted"):
            (self.root / group).mkdir()

    def write(self, name, **updates):
        row = dict(sample="queue-v1", retry=True, buffer=True, clicks=3, seconds=17)
        (self.root / name).write_text(json.dumps({**row, **updates}), encoding="utf-8")

    def test_assisted_and_missing_trials_stay_in_denominator(self):
        self.write("solo/a.json")
        self.write("solo/b.json", seconds=21)
        self.write("assisted/c.json", seconds=1)
        self.write("solo/d.json", retry=False)
        report = summarize(self.root, invited=6, abandoned=1)
        self.assertEqual(report["started"], 5)
        self.assertEqual(report["unaided_both_fraction"], 2 / 5)
        self.assertEqual(report["unaided_success_median_seconds"], 19)
        self.assertEqual(report["assisted_receipts"], 1)
        self.assertEqual(report["retry_hits"], 3)
        self.assertEqual(report["buffer_hits"], 4)
        self.assertNotIn(".json", json.dumps(report))

    def test_no_data_yields_no_rate_and_bad_receipts_cannot_count(self):
        report = summarize(self.root, invited=0, abandoned=0)
        self.assertIsNone(report["unaided_both_fraction"])
        self.assertIsNone(report["unaided_success_median_seconds"])
        for invalid in [{"extra": "never collect"}, {"sample": "another"}, {"retry": 1},
                        {"clicks": 0}, {"seconds": -1}]:
            self.write("solo/a.json", **invalid)
            with self.assertRaises(ValueError):
                summarize(self.root, invited=1, abandoned=0)
        self.write("solo/a.json")
        with self.assertRaises(ValueError):
            summarize(self.root, invited=1, abandoned=1)
