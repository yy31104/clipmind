#!/usr/bin/env python3
"""Score a global software-screen cutoff with grouped development folds."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from hashlib import file_digest
import json
import math
from pathlib import Path
import sys

import numpy as np
from scipy.optimize import linear_sum_assignment, minimize
from scipy.special import expit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from clipmind.screen_rank import CUTOFF, _select
from scripts.screen_evaluation import boundary_inventory


BACKENDS = {"mac", "docker"}


def training_targets(reference, times, in_scope):
    distance = np.abs(np.asarray(reference)[:, None] - times)
    nearby = (distance <= 1.0) & in_scope
    # Maximize the event count before minimizing offsets. A close candidate
    # must not take the only viable state for the following reference.
    missing = len(reference) + 1.0
    cost = np.where(nearby, distance, 2.0 * missing)
    _, assignment = linear_sum_assignment(
        np.column_stack((cost, np.full((len(reference), len(reference)), missing))),
    )
    target = np.zeros(len(times), dtype=bool)
    target[assignment[assignment < len(times)]] = True
    return target, nearby.any(axis=0)


def load_run(entry, directory):
    label_path = directory / entry["labels"]
    labels = json.loads(label_path.read_text())
    if labels.get("split", "development") != "development":
        raise ValueError("Cross-validation accepts development annotations only.")
    label = labels["cases"][entry["case_id"]]
    dump = directory / entry["dump"]
    with dump.open("rb") as file:
        digest = file_digest(file, "sha256").hexdigest()
    if "dump_sha256" in entry and digest != entry["dump_sha256"]:
        raise ValueError(f"Feature bytes differ from the extraction receipt: {entry['case_id']}")
    header, *states = [json.loads(line) for line in dump.read_text().splitlines()]
    return materialize_run(entry, digest, label, header, states)


def materialize_run(entry, digest, label, header, states):
    """Prepare authenticated rank rows for the established grouping and trainer."""
    if header.get("schema") != "clipmind-development-rank-v1":
        raise ValueError(f"Unsupported rank dump: {entry['case_id']}")

    start, end = label["review_start"], label["review_end"]
    if "software_interval_seconds" in label:
        left, right = label["software_interval_seconds"]
        start, end = max(start, left), min(end, right)
    reference = sorted(float(t) for t in label["slide_changes"] if start < t < end)
    times = [float(state["timestamp"]) for state in states]
    indexed = {i: row["features"] for i, row in enumerate(states) if row.get("features") is not None}
    warnings = {i for i, row in enumerate(states) if i and 0 < times[i] < header["duration"]
                and (row["ocr_warning"] or row["dedupe_warning"])}
    expected = {i for i, t in enumerate(times) if i and 0 < t < header["duration"]} - warnings
    if not reference or set(indexed) != expected or sorted(set(times)) != times:
        raise ValueError(f"Incomplete feature or reference clocks: {entry['case_id']}")

    feature_times = np.asarray([times[i] for i in indexed])
    in_scope = (feature_times > start) & (feature_times < end)
    target, ambiguous = training_targets(reference, feature_times, in_scope)
    trainable = (target | ~ambiguous) & in_scope
    raw = np.asarray(list(indexed.values()), dtype=np.float64)
    return dict(entry, digest=digest, times=times, warnings=warnings, reference=reference,
                baseline={i for i, state in enumerate(states)
                          if state["information_boundary"] is True} | warnings,
                indices=list(indexed), start=start, end=end, trainable=trainable,
                features=np.copysign(np.log1p(np.abs(raw)), raw), target=target)


def training_rows(runs):
    features = np.vstack([run["features"][run["trainable"]] for run in runs])
    target = np.concatenate([run["target"][run["trainable"]] for run in runs]).astype(float)
    if not target.any() or target.all():
        raise ValueError("A training fold needs both changes and negatives.")
    counts = np.concatenate([np.full(run["trainable"].sum(), run["trainable"].sum()) for run in runs])
    # Give each recording/backend comparable influence before balancing labels.
    weights = 1.0 / counts
    positive = weights[target == 1].sum()
    negative = weights[target == 0].sum()
    weights[target == 1] *= negative / positive
    weights *= len(weights) / weights.sum()
    return features, target, weights


def nearby_contrasts(runs, scale):
    contrasts = []
    for run in runs:
        times = np.asarray([run["times"][i] for i in run["indices"]])
        usable = run["trainable"]
        negative = usable & ~run["target"]
        for i in np.flatnonzero(usable & run["target"]):
            close = np.flatnonzero(negative & (np.abs(times - times[i]) <= 6.0))
            if len(close):
                delta = run["features"][i] - run["features"][close].mean(axis=0)
                contrasts.append(delta / scale)
    return np.asarray(contrasts)


def fit_logistic(features, target, weights, *, contrast_runs=()):
    center = features.mean(axis=0)
    scale = features.std(axis=0)
    scale[scale < 1e-7] = 1.0
    design = np.column_stack(((features - center) / scale, np.ones(len(features))))
    contrasts = nearby_contrasts(contrast_runs, scale)

    def objective(theta):
        logits = design @ theta
        data = weights * (np.logaddexp(0.0, logits) - target * logits)
        gradient = design.T @ (weights * (expit(logits) - target))
        gradient[:-1] += 16.0 * theta[:-1]
        loss = data.sum() + 8.0 * (theta[:-1] @ theta[:-1])
        if contrasts.size:
            margins = contrasts @ theta[:-1]
            loss += np.logaddexp(0.0, -margins).sum()
            gradient[:-1] -= contrasts.T @ expit(-margins)
        return loss, gradient

    fit = minimize(objective, np.zeros(design.shape[1]), jac=True, method="L-BFGS-B",
                   options={"maxiter": 500})
    if not fit.success:
        raise ValueError(f"Logistic fit did not converge: {fit.message}")
    weights = fit.x[:-1] / scale
    bias = fit.x[-1] - center @ weights
    return lambda x: expit(x @ weights + bias)


def fit_model(runs, strategy):
    features, target, weights = training_rows(runs)
    if strategy == "logistic":
        return fit_logistic(features, target, weights)
    if strategy == "pairwise":
        return fit_logistic(features, target, weights, contrast_runs=runs)
    from sklearn.ensemble import RandomForestClassifier

    forest = RandomForestClassifier(
        n_estimators=96, max_depth=5, min_samples_leaf=8, n_jobs=2, random_state=20261129,
    )
    forest.fit(features, target, sample_weight=weights)
    return lambda x: forest.predict_proba(x)[:, 1]


def held_out_scores(runs, strategy):
    groups = sorted({run["recording"] for run in runs})
    if len(groups) < 3:
        raise ValueError("Need at least three independent recording groups.")
    for group in groups:
        training = [run for run in runs if run["recording"] != group]
        validation = [run for run in runs if run["recording"] == group]
        if {run["backend"] for run in validation} != BACKENDS:
            raise ValueError(f"Both backends are required for {group}")
        model = fit_model(training, strategy)
        for run in validation:
            scores = dict(zip(run["indices"], map(float, model(run["features"])), strict=True))
            selected = _select(run["times"], scores, run["warnings"], cutoff=-math.inf)
            # Lower-scored selections cannot displace previously selected,
            # higher-scored ones, so all cutoff decisions can share this pass.
            yield run, {i: scores[i] for i in selected - run["warnings"]}


def score_run(run, selected):
    result = boundary_inventory(
        run["reference"], [{"start": run["times"][i]} for i in sorted(selected)],
        start=run["start"], end=run["end"],
    )["score"]
    return {key: result[key] for key in ("matched", "prediction_count", "reference_count",
                                         "recall", "precision")}


def measure(held_out, cutoff=None):
    totals = defaultdict(Counter)
    cases = []
    for run, scores in held_out:
        selected = (run["baseline"] if cutoff is None else
                    run["warnings"] | {i for i, probability in scores.items() if probability >= cutoff})
        row = score_run(run, selected)
        key = (run.get("kind", "software"), run["backend"])
        totals[key].update({key: row[key] for key in ("matched", "prediction_count", "reference_count")})
        cases.append({k: run[k] for k in ("case_id", "backend", "recording", "digest")} | row)
    summary = {
        "/".join(key): dict(value,
                           recall=value["matched"] / value["reference_count"],
                           precision=value["matched"] / max(value["prediction_count"], 1))
        for key, value in totals.items()
    }
    software = [case for case, (run, _) in zip(cases, held_out)
                if run.get("kind", "software") == "software"]
    minimum = min((row["precision"] or 0.0 for row in software), default=0.0)
    return {"cutoff": cutoff, "summary": summary, "cases": cases,
            "minimum_software_precision": minimum}


def meets_boundary_gate(row):
    return (row["minimum_software_precision"] >= .40
            and all((side := row["summary"].get(f"software/{backend}"))
                    and side["recall"] >= .88 and side["precision"] >= .55
                    for backend in BACKENDS))


def decision_cutoffs(held_out):
    scores = {probability for run, ranked in held_out for i, probability in ranked.items()
              if run["start"] < run["times"][i] < run["end"]}
    return sorted({CUTOFF, math.nextafter(max(scores, default=1.0), math.inf), *scores})


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--strategy", choices=("logistic", "forest", "pairwise"), required=True)
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text())
    if manifest["split"] != "development":
        parser.error("The training manifest must be marked development.")
    runs = [load_run(entry, args.manifest.parent) for entry in manifest["runs"]]
    keys = {(run["case_id"], run["backend"]) for run in runs}
    if len(runs) != len(keys) or any({(run["case_id"], side) for side in BACKENDS} - keys for run in runs):
        parser.error("Each case must have exactly one run from each backend.")
    groups = defaultdict(set)
    for run in runs:
        groups[run["case_id"]].add(run["recording"])
    if any(len(recordings) != 1 for recordings in groups.values()):
        parser.error("Both backends must share the same original recording group.")
    held_out = list(held_out_scores(runs, args.strategy))
    baseline = measure([(run, {}) for run in runs])
    rows = [measure(held_out, cutoff) for cutoff in decision_cutoffs(held_out)]
    feasible = [row for row in rows if meets_boundary_gate(row)]

    def quality(row):
        scores = [row["summary"][f"software/{backend}"] for backend in BACKENDS]
        return (min(min(s["recall"] / .88, s["precision"] / .55) for s in scores),
                row["minimum_software_precision"])

    selected = max(feasible or rows, key=quality)
    result = {"strategy": args.strategy, "split": "leave one recording out, both backends grouped",
              "calibration": "One cutoff selected on these pooled out-of-fold predictions.",
              "baseline_policy": "Production decisions, including interaction adjustments.",
              "candidate_policy": "Learned scores with the production time window and warning retention.",
              "reference_scope": "Software annotation window when present, otherwise full input.",
              "boundary_gate_passed": bool(feasible), "baseline": baseline, "selected": selected,
              "cutoffs": [{k: v for k, v in row.items() if k != "cases"} for row in rows]}
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(result, file, indent=2, allow_nan=False)
    print(json.dumps({k: v for k, v in selected.items() if k != "cases"}, indent=2))
    return 0 if feasible else 1


if __name__ == "__main__":
    raise SystemExit(main())
