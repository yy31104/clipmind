from collections import Counter
from copy import deepcopy
import hashlib
from importlib.util import find_spec
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

if find_spec("scipy") is None:
    raise unittest.SkipTest("Development ranking tests require scripts/requirements-rank-training.txt.")

from scripts import benchmark_development_screen_ab as ab
from scripts import cross_validate_screen_rank as cv


class DevelopmentScreenABTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def fixture(self):
        runs = []
        for kind, count in ab.COHORT_SIZES.items():
            labels = {}
            cohort = []
            for i in range(count):
                cid = f"{kind}-{i:02}"
                input_hash = hashlib.sha256(cid.encode()).hexdigest()
                labels[cid] = {"review_start": 0., "review_end": 16.,
                               "slide_changes": [2., 6., 10.], "input_sha256": input_hash}
                for backend in ab.BACKENDS:
                    rank = self.root / f"{cid}-{backend}.jsonl"
                    sidecar = self.root / f"{cid}-{backend}-sidecar.jsonl"
                    baseline, augmented = [], []
                    for j, (base, extra) in enumerate(zip((0., .90, .95, .60, .82, .10, .50, .40),
                                                          (0., .90, .20, .85, .30, .60, .10, .40), strict=True)):
                        clock = {"timestamp": 2. * j, "source_timestamp": 2. * j + .01}
                        baseline.append(clock | {
                            "features": [base] + [0.] * (ab.BASE_WIDTH - 1) if j else None,
                            "information_boundary": False, "ocr_warning": False, "dedupe_warning": False,
                        })
                        augmented.append(clock | {"features": [extra] + [0.] * 4})
                    self.write_rows(rank, {"schema": "clipmind-development-rank-v1",
                                           "duration": 16.}, baseline)
                    rank_hash = ab.digest(rank)
                    self.write_rows(sidecar, {
                        "schema": ab.SIDECAR_SCHEMA, "case_id": cid, "duration": 16.,
                        "extraction_revision": "fixture-revision", "rank_dump_sha256": rank_hash,
                        "feature_names": ab.FEATURE_NAMES,
                    }, augmented)
                    cohort.append({
                        "case_id": cid, "backend": backend, "kind": kind, "recording": cid,
                        "source_identity": f"publisher:{cid}", "input_sha256": input_hash,
                        "dump": rank.name, "dump_sha256": rank_hash,
                        "sidecar": sidecar.name, "sidecar_sha256": ab.digest(sidecar),
                        "extraction_revision": "fixture-revision",
                    })
            label_path = self.root / f"{kind}-labels.json"
            label_path.write_text(json.dumps({"split": "development", "cases": labels}))
            runs.extend(entry | {"labels": label_path.name, "labels_sha256": ab.digest(label_path)}
                        for entry in cohort)
        return {"schema": ab.MANIFEST_SCHEMA, "split": "development", "runs": runs}

    def write_rows(self, path, header, data):
        path.write_text("".join(json.dumps(row) + "\n" for row in (header, *data)))

    def test_both_arms_hold_out_whole_software_recordings_with_same_training_cohorts(self):
        runs = ab.load_manifest(self.fixture(), self.root)
        training = {ab.BASE_WIDTH: [], ab.BASE_WIDTH + 5: []}
        clock_counts = []

        def fit(sample, method):
            self.assertEqual(method, "forest")
            keys = Counter((run["kind"], run["recording"]) for run in sample)
            self.assertEqual(set(keys.values()), {2})
            self.assertEqual(Counter(kind for kind, _ in keys), {"historical": 21, "software": 7})
            width = sample[0]["features"].shape[1]
            self.assertTrue(all(run["features"].shape[1] == width for run in sample))
            training[width].append(set(keys))
            column = 0 if width == ab.BASE_WIDTH else ab.BASE_WIDTH
            return lambda features: np.expm1(features[:, column])

        def clock(reference, start, end, count, *, phases):
            self.assertEqual((reference, start, end, phases), ([2., 6., 10.], 0., 16., 256))
            clock_counts.append(count)
            return count / 4

        with patch.object(cv, "fit_model", side_effect=fit):
            results = ab.benchmark(runs, clock)
        self.assertEqual(training[ab.BASE_WIDTH], training[ab.BASE_WIDTH + 5])
        self.assertEqual(len(training[ab.BASE_WIDTH]), 8)
        software_groups = {("software", run["recording"]) for run in runs if run["kind"] == "software"}
        self.assertEqual({next(iter(software_groups - fold)) for fold in training[ab.BASE_WIDTH]},
                         software_groups)
        base, enriched = results["A"], results["B"]
        self.assertFalse(base["gate_passed"])
        self.assertTrue(enriched["gate_passed"])
        self.assertEqual(base["selected"]["weaker_recall"], 2 / 3)
        self.assertAlmostEqual(base["selected"]["cutoff"], .6)
        self.assertEqual(enriched["selected"]["weaker_recall"], 1.)
        self.assertAlmostEqual(enriched["selected"]["cutoff"], .6)
        self.assertEqual(clock_counts, [4] * 16 + [3] * 16)
        for result, count in ((base, 32), (enriched, 24)):
            self.assertEqual(len(result["selected"]["cases"]), 16)
            for side in ab.BACKENDS:
                observed = result["selected"]["summary"][side]
                control = result["selected"]["clock_summary"][side]
                self.assertEqual((observed["prediction_count"], control["prediction_count"]), (count, count))

    def test_curve_matches_full_rescoring_and_ties_select_the_highest_cutoff(self):
        runs = [
            dict(case_id="fixture", kind="software", backend=backend, recording="fixture",
                 digest="fixture", times=[0., 2., 4., 6., 8.], warnings=set(),
                 reference=[2., 6.], start=0., end=10.)
            for backend in ab.BACKENDS
        ]
        held_out = [(run, {1: .95, 2: .8, 3: .6, 4: .2}) for run in runs]
        rows = list(ab.cutoff_curve(held_out))
        for row in rows:
            oracle = cv.measure(held_out, row["cutoff"])["summary"]
            for side in ab.BACKENDS:
                self.assertEqual(row["summary"][side], oracle[f"software/{side}"])
        self.assertTrue(rows[-1]["precision_floor_met"])
        self.assertEqual(rows[-1]["summary"]["mac"]["precision"], .5)
        with patch.object(ab, "held_out_scores", return_value=held_out):
            result = ab.benchmark([], lambda *args, **kwargs: 0.)
        self.assertEqual(result["B"]["selected"]["cutoff"], .6)

    def test_actual_select_preserves_spacing_from_warnings_outside_the_scoring_window(self):
        base = {
            "case_id": "software",
            "recording": "software",
            "kind": "software",
            "times": [0., 2., 2.6, 3.4, 5.],
            "indices": [2, 3, 4],
            "warnings": {1},
            "features": np.asarray([[.95], [.80], [.20]]),
            "start": 2.3,
            "end": 6.,
        }
        runs = [dict(base, backend=side) for side in ab.BACKENDS]
        with patch.object(cv, "fit_model", return_value=lambda features: features.ravel()):
            held_out = list(ab.held_out_scores(runs, "features"))
        self.assertEqual([row for _, row in held_out], [{3: .8, 4: .2}] * 2)

    def test_wrong_split_and_overlapping_source_are_rejected_before_loading_dumps(self):
        manifest = self.fixture()
        with self.assertRaisesRegex(ValueError, "development-only"):
            ab.load_manifest(manifest | {"split": "sealed"}, self.root)
        source = manifest["runs"][0]["source_identity"]
        target = next(entry["case_id"] for entry in manifest["runs"] if entry["kind"] == "software")
        for entry in manifest["runs"]:
            if entry["case_id"] == target:
                entry["source_identity"] = source
        with self.assertRaisesRegex(ValueError, "Repeated source_identity"):
            ab.load_manifest(manifest, self.root)

    def test_digests_and_both_clocks_are_checked(self):
        manifest = self.fixture()
        entry = manifest["runs"][0]
        dump = self.root / entry["dump"]
        sidecar = self.root / entry["sidecar"]
        original_dump, original_sidecar = dump.read_bytes(), sidecar.read_bytes()
        for path, original in ((dump, original_dump), (sidecar, original_sidecar)):
            path.write_bytes(original + b" ")
            with self.assertRaisesRegex(ValueError, "Digest mismatch"):
                ab.load_manifest(manifest, self.root)
            path.write_bytes(original)
        for key in ("source_timestamp", "timestamp"):
            corrupted = deepcopy(manifest)
            header, *rows = ab._jsonl(original_sidecar)
            rows[2][key] += .01
            self.write_rows(sidecar, header, rows)
            corrupted["runs"][0]["sidecar_sha256"] = ab.digest(sidecar)
            with self.assertRaisesRegex(ValueError, "sidecar clocks differ"):
                ab.load_manifest(corrupted, self.root)
