import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import cv2
import numpy as np

from clipmind.evidence import PACK_ARTIFACTS
from scripts.build_development_rank_manifest import digest, lines
from scripts.collect_development_screen_features import SCHEMA, collect
from scripts.development_screen_features import FEATURE_NAMES, Observation, features


class DevelopmentScreenFeaturesTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def observation(self, timestamp, image, layout=()):
        path = self.root / f"{timestamp}.png"
        self.assertTrue(cv2.imwrite(str(path), image))
        return Observation(timestamp, path, layout)

    def editor(self, timestamp, visible, recognized=None, confidence=.9):
        image = np.full((576, 768, 3), 20, np.uint8)
        face = cv2.FONT_HERSHEY_SIMPLEX
        cv2.putText(image, visible, (40, 220), face, .8, (235, 235, 235), 2, cv2.LINE_AA)
        cv2.putText(image, str(timestamp), (410, 390), face, .8, (220, 220, 220), 2, cv2.LINE_AA)
        (width, height), _ = cv2.getTextSize(visible, face, .8, 2)
        layout = ({
            "text": visible if recognized is None else recognized,
            "confidence": confidence,
            "bbox": [40 / 768, (217 - height) / 576, width / 768, (height + 11) / 576],
        },)
        return self.observation(timestamp, image, layout)

    def test_view_match_searches_across_recording_and_requires_temporal_separation(self):
        initial = np.full((576, 768, 3), 215, np.uint8)
        result = np.full_like(initial, 28)
        cv2.rectangle(result, (22, 30), (712, 468), (219, 91, 88), 9)
        cv2.putText(result, "A B C", (163, 307), cv2.FONT_HERSHEY_SIMPLEX,
                    5., (12, 240, 245), 15, cv2.LINE_AA)
        returned = result.copy()
        returned[487:552, 662:743] = (84, 121, 170)
        filler = [self.observation(t, np.full_like(initial, 130 + t % 60)) for t in range(8, 90, 4)]
        frames = [
            self.observation(0, initial), self.observation(4, result),
            self.observation(5, result), *filler, self.observation(130, returned),
        ]
        rows = list(features(frames))
        self.assertLess(rows[1][0], .25)
        self.assertLess(rows[2][0], .25)
        self.assertGreater(rows[-1][0] - max(rows[1][0], rows[2][0]), .5)
        self.assertEqual(rows[-1][1], 126.)
        self.assertEqual(rows, list(features(frames)))

    def test_exact_view_survives_crowded_coarse_history(self):
        frames = []
        for i in range(18):
            image = np.full((576, 768, 3), 80, np.uint8)
            cv2.rectangle(image, (47 + 18 * i, 163), (51 + 18 * i, 170), (10, 10, 10), -1)
            frames.append(self.observation(i * 4, image))
        repeated = Observation(100, frames[2].path)
        self.assertEqual(list(features([*frames, repeated]))[-1][:2], (1., 92.))

    def test_persistent_edited_line_and_terminal_mark_require_visible_corroboration(self):
        frames = [
            self.editor(0, "paint "),
            self.editor(1, "paint <"),
            self.editor(2, "paint <blue"),
            self.editor(3, "paint blue;"),
            self.editor(4, "paint blue;", confidence=.8),
        ]
        rows = list(features(frames))
        self.assertEqual(rows[1][2], 0.)
        self.assertGreater(rows[1][3], .6)
        self.assertEqual(rows[1][4], 0.)
        self.assertGreater(rows[3][2], .75)
        self.assertEqual(rows[3][3], 0.)
        self.assertAlmostEqual(rows[3][2], rows[3][4])
        self.assertLessEqual(rows[3][4], .8)

        text_only = [
            self.editor(8, "focus"), self.editor(9, "focus", "focus;"),
            self.editor(10, "focus", "focus;"),
        ]
        self.assertEqual(list(features(text_only))[1][2:], (0., 0., 0.))

    def test_reverted_line_is_continuation_without_persistence(self):
        frames = [
            self.editor(0, "set orange"), self.editor(1, "set orange)"),
            self.editor(2, "set orange"), self.editor(3, "set orange)"),
        ]
        _, row, *_ = features(frames)
        self.assertEqual(row[2], 0.)
        self.assertGreater(row[3], .5)
        self.assertEqual(row[4], 0.)

        appeared = [self.editor(10, ""), self.editor(11, "preview"), self.editor(12, "")]
        _, row, _ = features(appeared)
        self.assertEqual(row[2], 0.)
        self.assertGreater(row[3], .8)
        self.assertEqual(row[4], 0.)

    def test_collector_preserves_rank_keys_and_checks_development_split_and_alignment(self):
        run = self.root / "run"
        pack = run / "work" / "example" / "library" / "pack"
        pack.mkdir(parents=True)
        for artifact in PACK_ARTIFACTS:
            if artifact.endswith("/"):
                (pack / artifact).mkdir(parents=True)
            else:
                (pack / artifact).touch()
        (run / "rank").mkdir()

        def put_json(path, value):
            path.write_text(json.dumps(value), encoding="utf-8")

        def put_rows(path, rows):
            path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")

        corpus = self.root / "corpus.json"
        catalog = {"split": "development", "cases": [{"case_id": "example"}]}
        put_json(corpus, catalog)
        put_json(run / "results.json", {
            "mode": "run", "status": "measured", "corpus_sha256": digest(corpus),
            "code_revision": "sample-revision", "cases": [{
                "case_id": "example", "pack_path": "<WORKDIR>/example/library/pack",
                "input_sha256": "source-bytes",
            }],
        })
        put_json(pack / "manifest.json", {
            "schema": {"name": "clipmind-evidence-pack", "version": "1.3.0"},
            "status": "complete", "source": {"platform": "local", "id": "source-bytes"},
            "completeness": {"visual_states": "complete"},
        })
        frame = self.editor(1., "example")
        screenshot = pack / "visual_states" / "all" / "state.png"
        screenshot.write_bytes(frame.path.read_bytes())
        state = {
            "id": "state", "start": .9999, "source_timestamp": 1.001,
            "file": "visual_states/all/state.png", "information_boundary": True,
        }
        visual = pack / "visual_timeline.jsonl"
        put_rows(visual, [state])
        put_rows(pack / "ocr.jsonl", [{"visual_state_ref": "state", "layout": frame.layout}])
        rank = run / "rank" / "example.jsonl"
        put_rows(rank, [
            {"schema": "clipmind-development-rank-v1", "duration": 2.},
            {"timestamp": 1., "source_timestamp": 1.0008, "information_boundary": True,
             "dedupe_warning": False, "ocr_warning": False, "features": [0.] * 174},
        ])
        baseline = rank.read_bytes()
        output = self.root / "sidecars"
        collect(corpus, run, output)
        header, row = lines(output / "example.jsonl")
        self.assertEqual(header["schema"], SCHEMA)
        self.assertEqual(header["feature_names"], list(FEATURE_NAMES))
        self.assertEqual(header["rank_dump_sha256"], digest(rank))
        self.assertEqual(row, {"timestamp": 1., "source_timestamp": 1.0008, "features": [0.] * 5})
        self.assertEqual(rank.read_bytes(), baseline)
        with self.assertRaises(FileExistsError):
            collect(corpus, run, output)

        put_rows(visual, [state | {"start": 1.2}])
        with self.assertRaisesRegex(ValueError, "pack timestamps differ"):
            collect(corpus, run, self.root / "misaligned")
        put_json(corpus, catalog | {"split": "holdout"})
        with self.assertRaisesRegex(ValueError, "Only exposed development"):
            collect(corpus, run, self.root / "disallowed")
