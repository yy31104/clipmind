"""Synthetic checks for the optional dense-screen experiment."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import cv2
import numpy as np

from scripts import collect_development_line_tracking as collect
from scripts import development_line_tracking as tracking
from scripts.build_development_rank_manifest import digest, lines


def screen(*words, graphics=(), pointer=None):
    image = np.full((360, 640, 3), 245, dtype=np.uint8)
    layout = []
    for (x1, y1, x2, y2), color, thickness in graphics:
        cv2.rectangle(image, (x1, y1), (x2, y2), color, thickness)
    for text, x, y in words:
        font = cv2.FONT_HERSHEY_SIMPLEX
        (width, height), _ = cv2.getTextSize(text, font, .55, 1)
        cv2.putText(image, text, (x, y), font, .55, (18, 18, 18), 1, cv2.LINE_8)
        layout.append({"text": text, "bbox": [x / 640, (y - height) / 360, width / 640, (height + 2) / 360]})
    if pointer is not None:
        x, y = pointer
        points = np.asarray([(x, y), (x + 8, y + 7), (x + 3, y + 12)], dtype=np.int32)
        cv2.fillConvexPoly(image, points, (0, 0, 0))
    return image, layout


def track(*states, times=None):
    frames, layouts = zip(*states, strict=True)
    if times is None:
        times = [i / 2 for i in range(len(states))]
    return tracking.track(times, layouts, frames.__getitem__)


def events(rows):
    return [(row["timestamp"], row["rule_event"]) for row in rows if row["rule_event"] is not None]


class LineTrackingTests(unittest.TestCase):
    def test_one_changed_line_waits_for_a_full_second_and_uses_actual_onset(self):
        before = screen(("scale = 7", 70, 90), ("other value", 70, 116))
        typing = screen(("scale =", 70, 90), ("other value", 70, 116))
        finished = screen(("scale = 8", 70, 90), ("other value", 70, 116))
        unrelated = screen(("scale = 8", 70, 90), ("elsewhere", 70, 116))
        times = [0., .52, 1., 1.52, 2., 2.52]
        rows = track(before, typing, finished, unrelated, finished, finished, times=times)
        self.assertEqual(events(rows), [(1., "line")])
        self.assertEqual(rows[2]["line_changes"][0]["after"], "scale = 8")
        self.assertEqual(events(track(before, finished, finished, times=[0., .52, 1.])), [])
        self.assertEqual(events(track(before, finished, finished, times=[0., .52, 1.52])), [])

    def test_consistent_majority_scroll_is_not_an_edit(self):
        words = [(f"setting for row {i}", 60, 85 + 24 * i) for i in range(6)]
        before = screen(*words)
        after = screen(*[(word, x, y - 24) for word, x, y in words[1:]], ("new bottom line", 60, 205))
        rows = track(before, after, after, after)
        self.assertEqual(events(rows), [])
        self.assertIn("scroll", rows[1]["suppressed"])

    def test_reverting_overlay_stays_suppressed_even_with_legible_text(self):
        words = [("open document", 46, 65), ("saved content", 125, 188)]
        base = screen(*words)
        popup = screen(words[0], ("Temporary suggestions", 124, 167),
                       graphics=[((100, 145, 355, 210), (151, 177, 201), -1)])
        rows = track(base, popup, popup, popup, base, base, base)
        self.assertEqual(events(rows), [])
        self.assertIn("reverting_overlay", rows[1]["suppressed"])
        self.assertIn("seen_view", rows[4]["suppressed"])

    def test_pointer_and_selection_do_not_become_content_events(self):
        words = [("ordinary text", 70, 106)]
        base = screen(*words, pointer=(320, 95))
        pointer = screen(*words, pointer=(410, 195))
        highlighted = screen(*words, pointer=(410, 195),
                             graphics=[((60, 88, 247, 113), (194, 214, 240), -1)])
        outline = screen(*words, pointer=(410, 195),
                         graphics=[((320, 120, 450, 176), (35, 40, 135), 1)])
        rows = track(base, pointer, pointer, pointer, highlighted, highlighted, highlighted,
                     outline, outline, outline)
        self.assertEqual(events(rows), [])
        self.assertIn("selection", rows[4]["suppressed"])

    def test_return_to_view_ignores_small_pointer_displacement(self):
        base_words = [("build option A", 64, 82)]
        base = screen(*base_words, pointer=(340, 87))
        revised = screen(("build option B", 64, 82), pointer=(350, 87))
        returned = screen(*base_words, pointer=(338, 87))
        rows = track(base, revised, revised, revised, revised, revised, revised, revised, returned, returned, returned)
        self.assertEqual(events(rows), [(.5, "line")])
        self.assertIn("seen_view", rows[8]["suppressed"])

    def test_terminal_uses_first_sample_with_legible_stable_output(self):
        prompt = ("$ make", 56, 114)
        baseline = screen(prompt)
        loading = screen(prompt, ("building...", 56, 136))
        completed = screen(prompt, ("build finished", 56, 136))
        rows = track(baseline, loading, completed, completed, completed,
                     times=[0., .52, 1., 1.52, 2.])
        self.assertEqual(events(rows), [(1., "terminal_output")])

    def test_render_uses_first_settled_depiction_while_pointer_moves_elsewhere(self):
        base = screen(pointer=(450, 77))
        loading = screen(graphics=[((104, 170, 144, 209), (27, 55, 209), -1)])

        def finish(pointer):
            return screen(graphics=[((104, 170, 204, 209), (27, 55, 209), -1)], pointer=pointer)

        rows = track(base, loading, finish((420, 77)), finish((290, 95)), finish((290, 95)))
        self.assertEqual(events(rows), [(1., "render")])

    def test_ocr_only_disagreement_has_no_pixel_evidence(self):
        before = screen(("version 1", 72, 81))
        _, different_ocr = screen(("version 2", 72, 81))
        after = before[0].copy()
        after[5:14, 220:228] = 50
        corrupted = after, different_ocr
        self.assertEqual(events(track(before, corrupted, corrupted, corrupted)), [])

    def test_rank_alignment_preserves_both_clocks_and_signed_native_offset(self):
        before = screen(("field A", 60, 140))
        after = screen(("field B", 60, 140))
        dense = track(before, after, after, after, times=[0., .52, 1., 1.52])
        rank = [{"timestamp": .21, "source_timestamp": .66}, {"timestamp": 3., "source_timestamp": None}]
        first, second = tracking.align(dense, rank)
        self.assertEqual((first["timestamp"], first["source_timestamp"]), (.21, .66))
        self.assertEqual(first["features"][-2], 1.)
        self.assertAlmostEqual(first["features"][-1], -.14)
        self.assertEqual(second["features"], [0.] * len(tracking.FEATURE_NAMES))


@unittest.skipUnless(shutil.which("ffmpeg"), "The sampling check requires local FFmpeg.")
class LineTrackingCollectionTests(unittest.TestCase):
    def test_genuine_sample_pts_and_authenticated_rank_sidecar(self):
        with tempfile.TemporaryDirectory() as temporary:
            work = Path(temporary)
            video, corpus = work / "fixture.mp4", work / "corpus.json"
            samples, ocr = work / "samples", work / "ocr.jsonl"
            native, sidecar = work / "native.jsonl", work / "sidecar.jsonl"
            subprocess.run([
                "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=white:size=960x540:rate=25:d=3",
                "-vf", "drawbox=x=125:y=160:w=120:h=70:color=black:t=fill:enable='gte(t,0.8)'",
                "-c:v", "mpeg4", str(video),
            ], check=True)
            identity = digest(video)
            corpus.write_text(json.dumps({"split": "development", "cases": [
                {"case_id": "fixture", "working_input": {"path": video.name, "sha256": identity}},
            ]}))
            collect.sample(corpus, "fixture", None, None, samples)
            _, frames = collect.read_samples(samples)
            self.assertEqual([row["timestamp"] for row in frames], [0., .52, 1., 1.52, 2., 2.52])

            # The images carry the new graphic. The recognizer independently
            # reports an empty, readable layout for each unique image.
            recognizer = type("Recognizer", (), {"available": lambda self: True})()
            recognizer.recognize = lambda path: type("OCRResult", (), {"blocks": []})()
            with patch("clipmind.ocr.VisionTextRecognizer", return_value=recognizer):
                collect.collect_ocr(samples, "vision", "en-US", ocr)
            self.assertEqual(sum(lines(ocr)[0][key] for key in ("recognized", "reused")), len(frames))

            rank = work / "rank"
            rank.mkdir()
            dump = rank / "fixture.jsonl"
            collect.write_rows(dump, {"schema": "clipmind-development-rank-v1", "duration": 3.}, [
                {"timestamp": .73, "source_timestamp": 1., "features": [4., 5.]},
            ])
            (work / "results.json").write_text(json.dumps({
                "mode": "run", "status": "measured", "corpus_sha256": digest(corpus),
                "configuration": {"ocr_provider": "vision"}, "code_revision": "fixture-revision",
                "cases": [{"case_id": "fixture", "input_sha256": identity}],
            }))
            collect.analyze(samples, ocr, work, native, sidecar)
            self.assertEqual(events(lines(native)[1:]), [(1., "render")])
            header, row = lines(sidecar)
            self.assertEqual(header["rank_dump_sha256"], digest(dump))
            self.assertEqual((row["timestamp"], row["source_timestamp"]), (.73, 1.))
            self.assertEqual(len(row["features"]), len(header["feature_names"]))
            self.assertEqual(row["features"][-2:], [1., 0.])
            self.assertEqual(lines(dump)[1]["features"], [4., 5.])


if __name__ == "__main__":
    unittest.main()
