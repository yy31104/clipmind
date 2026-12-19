from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from clipmind.sdk import PackLibrary
from scripts.benchmark_timestamp_search import evidence_map, score, summarize
from scripts.timestamp_fixture import build, dataset


class TimestampSearchTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        build(self.root, "dev")
        self.library = PackLibrary(self.root)

    def test_burst_does_not_hide_later_setting(self):
        result, = self.library.search("retry_limit")
        self.assertEqual([(h["timestamp"], h["text"]) for h in result["hits"]], [
            (4, "retry_limit = 1"), (36, "retry_limit = 5"),
        ])
        self.assertEqual(result["score"], 8)
        self.assertEqual(len(self.library.get("queue-lab").search("retry_limit")), 8)

    def test_a_screen_burst_cannot_displace_spoken_evidence(self):
        result, = self.library.search("snapshot")
        self.assertIn(("transcript", 34), [(h["kind"], h["timestamp"]) for h in result["hits"]])

    def test_dedup_is_bounded_and_preserves_distinct_code(self):
        path = self.root / "arrays" / "ocr.jsonl"
        rows = [(0, "x++"), (5, "x++"), (6, "x++"), (7, "x--"), (8, "x++")]
        path.write_text("".join(json.dumps({"id": str(t), "timestamp": t, "text": text})
                                + "\n" for t, text in rows))
        result, = self.library.search("x")
        self.assertEqual([h["timestamp"] for h in result["hits"]], [0, 6, 7, 8])

    def test_bad_rows_cannot_keep_a_stale_jump(self):
        self.assertTrue(self.library.search("push_back("))
        path = self.root / "queue-lab" / "ocr.jsonl"
        path.write_text("null\n")
        self.assertEqual(self.library.search("push_back("), [])

    def test_scoring_counts_cues_and_requires_source_time_and_evidence(self):
        recordings = dataset("dev")
        cues = evidence_map(recordings)
        case = recordings[0]["queries"][0]

        def jump(times, target="queue-lab", **changes):
            hits = [dict(kind="ocr", timestamp=t, text=cues["queue-lab", "ocr", t][2])
                    for t in times]
            return score(target, {**case, **changes}, [dict(job_id="queue-lab", hits=hits)],
                         cues, 5)

        self.assertEqual(jump([4, 4.5, 5, 36])["rank"], 2)
        self.assertIsNone(jump([36], "harbor")["rank"])
        self.assertIsNone(jump([36], expected="retry_limit = 1")["rank"])
        self.assertEqual(jump([36], interval=[41, 42])["rank"], 1)
        self.assertIsNone(jump([36], interval=[41.1, 42])["rank"])
        phantom = jump([44], q="CPU 81%", expected="CPU 81%", interval=[44, 46])
        self.assertIsNone(phantom["rank"])
        negative = jump([44], q="CPU 81%", expected=None, interval=None,
                        kind="absent", tag="phantom")
        report = summarize([dict(negative, cold_ns=100, warm_ns=[10])])
        self.assertEqual((report["targets"], report["false_jumps"]), (0, 1))
