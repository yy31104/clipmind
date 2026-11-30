"""Replay the eight legacy 174-feature forest folds with frozen labels."""
from hashlib import sha256
import json
import math
import sys

from freeze_labels import EVALUATION, STAGE, read, receipt, require


BACKENDS = ("mac", "docker")
PRECISION_FLOOR = 0.50
CLOCK_PHASES = 256
COUNTS = ("matched", "prediction_count", "raw_prediction_count", "neutralized_count", "reference_count")


def pooled(rows):
    results = {}
    for backend in BACKENDS:
        counts = {key: sum(row[key] for row in rows if row["backend"] == backend) for key in COUNTS}
        results[backend] = dict(
            counts,
            recall=counts["matched"] / counts["reference_count"],
            precision=counts["matched"] / max(counts["prediction_count"], 1),
        )
    return results


def main():
    checkout = EVALUATION.parent / "development-extract-dad771a"
    sys.path.insert(0, str(checkout))
    from scripts import cross_validate_screen_rank as cv
    from agreed_screen_scoring import clock_score, score_run, with_agreed_labels

    input_path = STAGE / "baseline-inputs.json"
    lock = read(input_path)
    labels_path = STAGE / "labels.json"
    require(receipt(labels_path)["sha256"] == lock["frozen_labels_sha256"], "Frozen labels changed.")
    for path, key in ((checkout / "scripts/cross_validate_screen_rank.py", "cross_validation_script_sha256"),
                      (checkout / "clipmind/screen_rank.py", "runtime_selector_sha256")):
        require(sha256(path.read_bytes()).hexdigest() == lock[key], f"Legacy code changed in {path.name}.")
    labels = read(labels_path)["cases"]
    # This input is read by the old loader to recover its original scope. The
    # reference events and training targets are then replaced before any fit.
    original_labels = "development-v2/labels.json"
    runs = []
    for entry in lock["runs"]:
        old = cv.load_run(dict(entry, labels=original_labels), EVALUATION)
        require(old["features"].shape[1] == entry["feature_width"] == 174,
                f"Unexpected feature width in {old['case_id']}.")
        runs.append(with_agreed_labels(old, labels[old["case_id"]]))
    held_out = list(cv.held_out_scores(runs, "forest"))
    unique = {probability for run, scores in held_out for i, probability in scores.items()
              if run["start"] < run["times"][i] < run["end"]}
    cuts = sorted(unique | {math.nextafter(max(unique), math.inf)})
    selected = None
    best_recall = -1.0
    for cutoff in cuts:
        rows = [
            {"case_id": run["case_id"], "backend": run["backend"], "recording": run["recording"]}
            | score_run(run, run["warnings"] | {i for i, probability in scores.items() if probability >= cutoff})
            for run, scores in held_out
        ]
        summary = pooled(rows)
        weak_recall = min(row["recall"] for row in summary.values())
        if weak_recall > best_recall and all(row["precision"] >= PRECISION_FLOOR for row in summary.values()):
            selected = {"cutoff": cutoff, "backends": summary, "recordings": rows}
            best_recall = weak_recall
    clock = None
    if selected is not None:
        rows = []
        for (run, _), row in zip(held_out, selected["recordings"], strict=True):
            rows.append({key: row[key] for key in ("case_id", "backend", "recording")}
                        | clock_score(run, row["raw_prediction_count"], phases=CLOCK_PHASES))
        clock = {"phases": CLOCK_PHASES, "backends": pooled(rows), "recordings": rows}
    artifact = {
        "split": "leave one original development recording out, both backends held together",
        "strategy": "legacy dad771a random forest",
        "feature_width": 174,
        "precision_floor_per_backend": PRECISION_FLOOR,
        "score_cutoff_count": len(cuts),
        "input_sha256": receipt(input_path)["sha256"],
        "labels_sha256": receipt(labels_path)["sha256"],
        "scoring_sha256": receipt(STAGE / "agreed_screen_scoring.py")["sha256"],
        "selected": selected,
        "equal_count_clock": clock,
    }
    with (STAGE / "forest-control.json").open("x", encoding="utf-8") as file:
        json.dump(artifact, file, indent=2, allow_nan=False)
        file.write("\n")
    if selected is None:
        print("No shared cutoff met the historical precision floor.")
    else:
        print(json.dumps({"cutoff": selected["cutoff"], "forest": selected["backends"],
                          "clock": clock["backends"]}, indent=2))


if __name__ == "__main__":
    main()
