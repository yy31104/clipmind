#!/usr/bin/env python3
"""Compare development features under source-agreed screen labels."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import benchmark_development_screen_ab as ab
from scripts.agreed_screen_scoring import clock_score, score_run, score_times, with_agreed_labels
from scripts.build_development_rank_manifest import require
from scripts.evaluate_real_talks import atomic_json
from scripts.screen_evaluation import reserve_record


COUNT_FIELDS = ("matched", "prediction_count", "raw_prediction_count", "neutralized_count",
                "reference_count")


def describe(predictions):
    cases = []
    for run, predicted in predictions:
        measured = score_times(run, predicted)
        clock = clock_score(run, measured["raw_prediction_count"])
        cases.append({
            "case_id": run["case_id"], "backend": run["backend"], "measured": measured,
            "clock": clock, "predicted_seconds": sorted(t for t in predicted if run["start"] < t < run["end"]),
        })

    def aggregate(side, field):
        matching = [case[field] for case in cases if case["backend"] == side]
        counts = {key: sum(row[key] for row in matching) for key in COUNT_FIELDS}
        return ab._statistics(counts["matched"], counts["prediction_count"],
                              counts["reference_count"]) | counts

    results = {side: aggregate(side, "measured") for side in ab.BACKENDS}
    return {
        "backends": results, "clock": {side: aggregate(side, "clock") for side in ab.BACKENDS},
        "weaker_recall": min(row["recall"] for row in results.values()),
        "precision_floor_met": all(row["precision"] >= .50 for row in results.values()),
        "minimum_recording_precision": min(case["measured"]["precision"] for case in cases),
        "cases": cases,
    }


def choose(held_out):
    rows = list(ab.cutoff_curve(held_out, score=score_run))
    feasible = [row for row in rows if row["precision_floor_met"]]
    best = max(feasible or rows, key=lambda row: (row["weaker_recall"], row["cutoff"]))
    cutoff = best["cutoff"]
    predictions = []
    for run, scores in held_out:
        selected = run["warnings"] | {i for i, probability in scores.items() if probability >= cutoff}
        predictions.append((run, [run["times"][i] for i in selected]))
    report = describe(predictions)
    require(report["precision_floor_met"] == bool(feasible)
            and report["weaker_recall"] == best["weaker_recall"],
            "Selected breakpoint and full scoring disagree.")
    return report | {"cutoff": cutoff, "breakpoints_tested": len(rows),
                     "operating_point": "floor" if feasible else "unconstrained_diagnostic"}


def load_inputs(manifest, directory, labels_path, method):
    cohort_sizes = {"software": 8, "historical": 21} if method == "context" else {"software": 8}
    if method == "context":
        schema, names = ab.SIDECAR_SCHEMA, ab.FEATURE_NAMES
    else:
        schema, names = manifest["sidecar_schema"], manifest["feature_names"]
        require(schema != ab.SIDECAR_SCHEMA and names, "Expected dense line-tracking sidecars.")
    require(manifest["method"] == method, "Wrong experiment manifest.")
    payload = labels_path.read_bytes()
    require(sha256(payload).hexdigest() == manifest["agreed_labels_sha256"], "Frozen labels changed.")
    labels = json.loads(payload)
    require(labels["split"] == "development" and len(labels["cases"]) == 8,
            "Expected eight exposed recordings with agreed labels.")
    runs = ab.load_manifest(manifest, directory, cohort_sizes=cohort_sizes, schema=schema,
                            feature_names=names)
    for run in runs:
        if run["kind"] == "software":
            label = labels["cases"][run["case_id"]]
            require(label["input_sha256"] == run["input_sha256"], "Scored recording identity changed.")
            if method == "lines":
                events = run["rule_events_seconds"]
                require(events == sorted(set(events)) and all(math.isfinite(t) for t in events),
                        "Rules must emit unique finite timestamps in source order.")
            yield with_agreed_labels(run, label)
        else:
            yield run | {"disputed": []}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--method", choices=("context", "lines"), required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--agreed-labels", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    payload = args.manifest.read_bytes()
    manifest = json.loads(payload)
    runs = list(load_inputs(manifest, args.manifest.resolve().parent, args.agreed_labels, args.method))
    record = {
        "schema": "clipmind-agreed-screen-benchmark-v1", "split": "development",
        "manifest_sha256": sha256(payload).hexdigest(), "method": args.method,
        "agreed_labels_sha256": manifest["agreed_labels_sha256"], "clock_phases": 256,
        "precision_floor": .50, "match_tolerance_seconds": 1.0,
    }
    reserve_record(args.output, record | {"status": "started"})
    arms = {}
    if args.method == "lines":
        arms["rules"] = describe([(run, run["rule_events_seconds"]) for run in runs])
        arms["rules"]["operating_point"] = "fixed_rules"
    for label, feature_key in (("base_forest", "features"), ("augmented_forest", "augmented_features")):
        arms[label] = choose(list(ab.held_out_scores(runs, feature_key)))
    atomic_json(args.output, record | {"status": "complete", "arms": arms})
    for name, result in arms.items():
        print(json.dumps({"arm": name, **{k: v for k, v in result.items() if k != "cases"}},
                         allow_nan=False), flush=True)


if __name__ == "__main__":
    main()
