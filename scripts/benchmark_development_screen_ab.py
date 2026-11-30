#!/usr/bin/env python3
"""Compare the base and augmented screen forests in one grouped development benchmark."""
from argparse import ArgumentParser
from collections import defaultdict
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import runpy
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from clipmind.screen_rank import _select
from scripts import cross_validate_screen_rank as cv
from scripts.build_development_rank_manifest import digest, require
from scripts.collect_development_screen_features import SCHEMA as SIDECAR_SCHEMA
from scripts.development_screen_features import FEATURE_NAMES
from scripts.evaluate_real_talks import atomic_json
from scripts.screen_evaluation import reserve_record


MANIFEST_SCHEMA = "clipmind-development-rank-ab-v1"
REPORT_SCHEMA = "clipmind-development-rank-ab-result-v1"
COHORT_SIZES = {"historical": 21, "software": 8}
BASE_WIDTH = 174
PRECISION_FLOOR = .50
RECALL_GATE = .70
CLOCK_PHASES = 256
BACKENDS = ("mac", "docker")


def _authenticated(path, expected):
    payload = path.read_bytes()
    require(sha256(payload).hexdigest() == expected, f"Digest mismatch: {path}.")
    return payload


def _jsonl(payload):
    return [json.loads(line) for line in payload.splitlines()]


def _finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def _vector(row, width):
    return isinstance(row, list) and len(row) == width and all(map(_finite, row))


def _validate_cohorts(entries, cohort_sizes=None):
    cohort_sizes = COHORT_SIZES if cohort_sizes is None else cohort_sizes
    cases = defaultdict(dict)
    for entry in entries:
        cid, backend = entry["case_id"], entry["backend"]
        require(isinstance(cid, str) and Path(cid).name == cid and cid not in ("", ".", ".."),
                "Invalid case identifier.")
        require(entry["kind"] in cohort_sizes and backend in BACKENDS,
                f"Invalid cohort or backend for {cid}.")
        require(backend not in cases[cid], f"Duplicate case and backend: {cid}/{backend}.")
        cases[cid][backend] = entry
    unique = {field: set() for field in ("recording", "source_identity", "input_sha256")}
    cohorts = defaultdict(set)
    for cid, pair in cases.items():
        require(pair.keys() == set(BACKENDS), f"Both backends are required for {cid}.")
        mac, docker = (pair[backend] for backend in BACKENDS)
        for field in ("kind", "labels", "labels_sha256", "extraction_revision", *unique):
            value = mac[field]
            require(isinstance(value, str) and value.strip() == value and value and value == docker[field],
                    f"Backend pair differs in {field} for {cid}.")
        require(re.fullmatch("[0-9a-f]{64}", mac["input_sha256"]), f"Invalid input SHA-256 for {cid}.")
        for field, seen in unique.items():
            require(mac[field] not in seen, f"Repeated {field} across cases: {cid}.")
            seen.add(mac[field])
        cohorts[mac["kind"]].add(cid)
    require({kind: len(ids) for kind, ids in cohorts.items()} == cohort_sizes,
            "Recording groups do not match the declared cohort sizes.")
    return cohorts


def _load_entry(entry, label, directory, *, schema=SIDECAR_SCHEMA, feature_names=FEATURE_NAMES):
    cid = entry["case_id"]
    require(label["input_sha256"] == entry["input_sha256"], f"Label source differs for {cid}.")
    start, end = label["review_start"], label["review_end"]
    require(_finite(start) and _finite(end) and start < end and all(map(_finite, label["slide_changes"])),
            f"Invalid reference clocks for {cid}.")
    rank, *states = _jsonl(_authenticated(directory / entry["dump"], entry["dump_sha256"]))
    extra, *extensions = _jsonl(_authenticated(directory / entry["sidecar"], entry["sidecar_sha256"]))
    require(extra.get("schema") == schema and extra.get("feature_names") == list(feature_names),
            f"Unexpected supplemental features for {cid}.")
    require(extra["rank_dump_sha256"] == entry["dump_sha256"] and extra["case_id"] == cid
            and extra["extraction_revision"] == entry["extraction_revision"],
            f"Sidecar lacks the expected extraction identity for {cid}.")
    require(_finite(rank["duration"]) and rank["duration"] > 0 and extra["duration"] == rank["duration"]
            and len(states) == len(extensions), f"Rank and sidecar timelines differ for {cid}.")

    appended = []
    for state, extension in zip(states, extensions, strict=True):
        start, actual = state["timestamp"], state["source_timestamp"]
        require(_finite(start) and (actual is None or _finite(actual))
                and _finite(extension["timestamp"])
                and (extension["source_timestamp"] is None or _finite(extension["source_timestamp"]))
                and start == extension["timestamp"] and actual == extension["source_timestamp"],
                f"Rank and sidecar clocks differ for {cid}.")
        require(_vector(extension["features"], len(feature_names)),
                f"Invalid sidecar vector for {cid}.")
        if state["features"] is not None:
            require(_vector(state["features"], BASE_WIDTH), f"Invalid base feature vector for {cid}.")
            appended.append(extension["features"])
    require(appended, f"No trainable screenshot features for {cid}.")
    run = cv.materialize_run(entry, entry["dump_sha256"], label, rank, states)
    raw = np.asarray(appended, dtype=np.float64)
    run["augmented_features"] = np.column_stack((
        run["features"], np.copysign(np.log1p(np.abs(raw)), raw),
    ))
    return run


def load_manifest(manifest, directory, *, cohort_sizes=None, schema=SIDECAR_SCHEMA,
                  feature_names=FEATURE_NAMES):
    require(manifest.get("schema") == MANIFEST_SCHEMA and manifest.get("split") == "development",
            "Expected a development-only A/B manifest.")
    entries = manifest["runs"]
    cohorts = _validate_cohorts(entries, cohort_sizes)
    labels = {}
    for kind, cases in cohorts.items():
        binding = {(entry["labels"], entry["labels_sha256"]) for entry in entries if entry["kind"] == kind}
        require(len(binding) == 1, f"Use one authenticated label set for the {kind} cohort.")
        name, expected = binding.pop()
        label_file = json.loads(_authenticated(directory / name, expected))
        require(label_file.get("split") == "development" and label_file["cases"].keys() == cases,
                f"Expected only the declared {kind} development labels.")
        labels.update(label_file["cases"])
    return [_load_entry(entry, labels[entry["case_id"]], directory,
                        schema=schema, feature_names=feature_names)
            for entry in sorted(entries, key=lambda row: (row["kind"], row["case_id"], row["backend"]))]


def held_out_scores(runs, feature_key):
    """Fit on historical recordings and seven software pairs in each fold."""
    arms = [dict(run, features=run[feature_key]) for run in runs]
    groups = sorted({run["recording"] for run in arms if run["kind"] == "software"})
    for group in groups:
        training = [run for run in arms if run["recording"] != group]
        fitted = cv.fit_model(training, "forest")
        for run in (run for run in arms if run["recording"] == group):
            probabilities = list(map(float, fitted(run["features"])))
            require(all(math.isfinite(p) and 0. <= p <= 1. for p in probabilities),
                    f"Forest returned invalid probabilities for {run['case_id']}.")
            scores = dict(zip(run["indices"], probabilities, strict=True))
            selected = _select(run["times"], scores, run["warnings"], cutoff=-math.inf)
            # The production selection walk keeps earlier, higher-ranked choices at every cutoff.
            yield run, {i: scores[i] for i in selected - run["warnings"]
                        if run["start"] < run["times"][i] < run["end"]}


def _statistics(matched, predictions, references):
    return {"matched": matched, "prediction_count": predictions, "reference_count": references,
            "precision": matched / predictions if predictions else 0.,
            "recall": matched / references}


def cutoff_curve(held_out, *, score=None):
    """Evaluate each score breakpoint, rescoring only recordings whose selections changed."""
    changes = defaultdict(list)
    selections = []
    last = []
    totals = {side: np.zeros(3, dtype=np.int64) for side in BACKENDS}

    scorer = cv.score_run if score is None else score

    def update(position):
        run = held_out[position][0]
        result = scorer(run, selections[position])
        counts = np.array([result[key] for key in ("matched", "prediction_count", "reference_count")])
        totals[run["backend"]] += counts - last[position]
        last[position] = counts

    for position, (run, probabilities) in enumerate(held_out):
        selections.append(set(run["warnings"]))
        last.append(np.zeros(3, dtype=np.int64))
        update(position)
        for index, probability in probabilities.items():
            changes[probability].append((position, index))

    def snapshot(cutoff):
        summary = {side: _statistics(*map(int, totals[side])) for side in BACKENDS}
        return {"cutoff": cutoff, "summary": summary,
                "weaker_recall": min(summary[side]["recall"] for side in BACKENDS),
                "precision_floor_met": all(summary[side]["precision"] >= PRECISION_FLOOR for side in BACKENDS)}

    yield snapshot(math.nextafter(max(changes, default=1.), math.inf))
    for cutoff in sorted(changes, reverse=True):
        affected = set()
        for position, index in changes[cutoff]:
            selections[position].add(index)
            affected.add(position)
        for position in sorted(affected):
            update(position)
        yield snapshot(cutoff)


def _clock(held_out, cutoff, rank_clock):
    cases = []
    for run, scores in held_out:
        selected = run["warnings"] | {i for i, probability in scores.items() if probability >= cutoff}
        measured = cv.score_run(run, selected)
        matched_clock = rank_clock(run["reference"], run["start"], run["end"],
                                   measured["prediction_count"], phases=CLOCK_PHASES)
        cases.append({key: run[key] for key in ("case_id", "backend", "recording")} | measured | {
            "clock_matched": matched_clock,
        })
    summary = {}
    for backend in BACKENDS:
        rows = [case for case in cases if case["backend"] == backend]
        summary[backend] = _statistics(*(
            sum(row[key] for row in rows) for key in (
                "clock_matched", "prediction_count", "reference_count",
            )
        ))
    return cases, summary


def benchmark(runs, rank_clock):
    results = {}
    for name, feature_key in (("A", "features"), ("B", "augmented_features")):
        held_out = list(held_out_scores(runs, feature_key))
        cutoffs = list(cutoff_curve(held_out))
        selected = max((row for row in cutoffs if row["precision_floor_met"]),
                       key=lambda row: (row["weaker_recall"], row["cutoff"]), default=None)
        if selected is not None:
            cases, clock = _clock(held_out, selected["cutoff"], rank_clock)
            selected = dict(selected, cases=cases, clock_summary=clock)
        results[name] = {
            "selected": selected,
            "gate_passed": selected is not None and selected["weaker_recall"] >= RECALL_GATE,
            "cutoffs": cutoffs,
        }
    return results


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--clock-baseline", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    payload = args.manifest.read_bytes()
    runs = load_manifest(json.loads(payload), args.manifest.resolve().parent)
    clock_hash = digest(args.clock_baseline)
    rank_clock = runpy.run_path(str(args.clock_baseline))["rank_clock"]
    method = {
        "cohorts": COHORT_SIZES,
        "folds": "Hold out both runs of each software recording. Train on both runs of the other "
                 "seven software recordings and the 21 historical recordings.",
        "fit": "scripts.cross_validate_screen_rank.fit_model with strategy=forest in both arms.",
        "fit_script_sha256": digest(Path(cv.__file__)),
        "A": {"rank_features": BASE_WIDTH},
        "B": {"rank_features": BASE_WIDTH, "extra_features": FEATURE_NAMES},
        "transform": "Apply signed log1p to each input feature.",
        "selection": "Production one-second spacing and warning retention via _select.",
        "cutoff": "Maximize weaker pooled backend recall at one shared cutoff with both pooled "
                  "precisions at least 0.50. Break ties using the highest cutoff.",
        "weaker_recall_gate": RECALL_GATE,
        "clock": {
            "script_sha256": clock_hash, "phases": CLOCK_PHASES, "tolerance_seconds": 1.,
            "method": "For each scored case/backend use its selected in-scope prediction count as "
                      "the number of uniformly spaced predictions in the same review window. "
                      "Average one-to-one matches over 256 evenly spaced midpoint phases.",
        },
    }
    record = {"schema": REPORT_SCHEMA, "split": "development",
              "input_manifest_sha256": sha256(payload).hexdigest(), "method": method}
    reserve_record(args.output, record | {"status": "started"})
    arms = benchmark(runs, rank_clock)
    atomic_json(args.output, record | {"status": "complete", "arms": arms})
    for name, arm in arms.items():
        selected = arm["selected"]
        print(json.dumps({"arm": name, "gate_passed": arm["gate_passed"], "selected": (
            {key: value for key, value in selected.items() if key != "cases"} if selected else None
        )}, allow_nan=False))
    return 0 if arms["B"]["gate_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
