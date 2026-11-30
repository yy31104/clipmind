"""Freeze the development intersection of the two source-only passes."""
from hashlib import file_digest
import json
from pathlib import Path


STAGE = Path(__file__).resolve().parent
EVALUATION = STAGE.parent
ANNOTATIONS = EVALUATION / "annotation-v2"
REVISED = {"software-live-kotlin", "mucad-parametric-bricks", "r03-a03"}
TOLERANCE = 1.0
STATUS = "AI-assisted annotations; human review pending."


def read(path):
    return json.loads(path.read_bytes())


def receipt(path):
    with path.open("rb") as stream:
        return {
            "file": path.relative_to(EVALUATION).as_posix(),
            "sha256": file_digest(stream, "sha256").hexdigest(),
        }


def require(condition, message):
    if not condition:
        raise ValueError(message)


def one_to_one(left, right):
    """Return pairs of indices in chronological order, within one second."""
    i = j = 0
    result = []
    while i < len(left) and j < len(right):
        if abs(left[i] - right[j]) <= TOLERANCE:
            result.append((i, j))
            i += 1
            j += 1
        elif left[i] < right[j]:
            i += 1
        else:
            j += 1
    return result


def annotation_times(path, source):
    data = read(path)
    window = source["review_window_seconds"]
    require(all(data[key] == source[key]
                for key in ("case_id", "input_sha256", "review_window_seconds")),
            f"Recording, source or window differs in {path.name}.")
    times = sorted(row["timestamp_seconds"] for row in data["events"])
    require(len(times) == len(set(times))
            and all(window[0] < timestamp < window[1] for timestamp in times)
            and all(row["preceding_frame_seconds"] < row["visible_frame_seconds"]
                    == row["timestamp_seconds"] for row in data["events"]),
            f"Invalid native annotation times in {path.name}.")
    return times


def classify(case_id, times, temporal_pairs, adjudication, source_review):
    if adjudication is not None:
        decisions = adjudication["decisions"]
        for side in "ab":
            markers = sorted(row[side] for row in decisions if row.get(side) is not None)
            require(markers == times[side], f"Incomplete adjudication for {case_id}/{side}.")
        judgments = adjudication.get("temporal_pairs_with_different_outcome", [])
        different = {(row["a"], row["b"]): row["reason"] for row in judgments}
        proposed = [
            row for row in decisions
            if row["a"] is not None and row["b"] is not None
            and abs(row["a"] - row["b"]) <= TOLERANCE
            and (row["a"], row["b"]) not in different
        ]
    else:
        review = {(row["a"], row["b"]): row for row in source_review}
        require(review.keys() <= set(temporal_pairs),
                f"Unknown temporal pair in direct source review for {case_id}.")
        different = {pair: row["reason"] for pair, row in review.items() if row["keep"] is None}
        proposed = [
            review.get((a, b), {"a": a, "b": b, "keep": "a" if a <= b else "b"})
            for a, b in temporal_pairs if (a, b) not in different
        ]

    agreed = []
    used = {"a": set(), "b": set()}
    for row in proposed:
        a, b, keep = (row[key] for key in ("a", "b", "keep"))
        require(keep in ("a", "b") and a not in used["a"] and b not in used["b"],
                f"Unresolved or repeated agreed event in {case_id}.")
        agreed.append({"a": a, "b": b, "timestamp_seconds": row[keep],
                       "selected_pass": keep})
        used["a"].add(a)
        used["b"].add(b)

    disputed = []
    mismatches = {"a": {}, "b": {}}
    for (a, b), rationale in different.items():
        require(a not in used["a"] and b not in used["b"],
                f"Different outcomes entered the required labels for {case_id}.")
        mismatches["a"][a] = (b, rationale)
        mismatches["b"][b] = (a, rationale)
    for side in "ab":
        for timestamp in sorted(set(times[side]) - used[side]):
            row = {"pass": side, "timestamp_seconds": timestamp, "reason": "unmatched"}
            if timestamp in mismatches[side]:
                other, rationale = mismatches[side][timestamp]
                row.update(reason="different_substantive_outcome",
                           other_timestamp_seconds=other, rationale=rationale)
            disputed.append(row)
    return {
        "required": sorted(row["timestamp_seconds"] for row in agreed),
        "disputed": sorted(row["timestamp_seconds"] for row in disputed),
        "agreed_pairs": sorted(agreed, key=lambda row: row["timestamp_seconds"]),
        "disputes": sorted(disputed, key=lambda row: row["timestamp_seconds"]),
    }


def main():
    source_path = ANNOTATIONS / "source-manifest.json"
    sources = read(source_path)
    source_review_path = STAGE / "source-review.json"
    source_review = read(source_review_path)["cases"]
    initial_path = ANNOTATIONS / "agreement-initial.json"
    revised_path = ANNOTATIONS / "agreement-revised.json"
    rule_receipt = receipt(ANNOTATIONS / "rules.md")
    clarification_receipt = receipt(ANNOTATIONS / "rules-clarified.md")
    source_receipt = receipt(source_path)
    receipts = {}
    for path in (initial_path, revised_path):
        data = read(path)
        require(data["source_manifest_sha256"] == source_receipt["sha256"]
                and data["annotation_rules_sha256"] == rule_receipt["sha256"]
                and data["tolerance_seconds"] == TOLERANCE
                and (path == initial_path or data["annotation_clarification_sha256"]
                     == clarification_receipt["sha256"]),
                f"Source or rules changed in {path.name}.")
        receipts[path] = {row["case_id"]: row for row in data["cases"]}

    cases = {}
    for source in sources["cases"]:
        case_id = source["case_id"]
        version = "revised-" if case_id in REVISED else ""
        report = receipts[revised_path if version else initial_path][case_id]
        paths = {side: ANNOTATIONS / f"{version}pass-{side}" / f"{case_id}.json" for side in "ab"}
        pass_receipts = {side: receipt(path) for side, path in paths.items()}
        require(all(pass_receipts[side]["sha256"] == report[f"pass_{side}_sha256"] for side in "ab"),
                f"Pass hash differs from the original alignment for {case_id}.")
        times = {side: annotation_times(path, source) for side, path in paths.items()}
        temporal_pairs = [(times["a"][i], times["b"][j]) for i, j in one_to_one(times["a"], times["b"])]
        require([list(pair) for pair in temporal_pairs] == report["pairs"],
                f"Timestamp-only alignment changed for {case_id}.")
        video_receipt = receipt(ANNOTATIONS / source["source"])
        require(video_receipt["sha256"] == source["input_sha256"],
                f"Prepared video differs from the source manifest for {case_id}.")
        adjudication_path = ANNOTATIONS / f"{version}adjudicated" / f"{case_id}.json"
        adjudication = None
        adjudication_receipt = None
        if case_id not in source_review:
            adjudication = read(adjudication_path)
            adjudication_receipt = receipt(adjudication_path)
            require(adjudication["case_id"] == case_id
                    and adjudication["input_sha256"] == source["input_sha256"]
                    and all(adjudication[f"pass_{side}_sha256"] == pass_receipts[side]["sha256"]
                            for side in "ab"),
                    f"Adjudication and passes differ for {case_id}.")
        labels = classify(case_id, times, temporal_pairs, adjudication, source_review.get(case_id))
        require(2 * len(labels["required"]) + len(labels["disputed"]) == sum(map(len, times.values())),
                f"Annotation lost or reused in {case_id}.")
        cases[case_id] = dict(
            labels,
            input_sha256=source["input_sha256"],
            review_window_seconds=source["review_window_seconds"],
            native_time_base=source["native_time_base"],
            video_first_pts=source["video_first_pts"],
            source=video_receipt,
            passes={side: dict(row, event_count=len(times[side])) for side, row in pass_receipts.items()},
            source_adjudication=adjudication_receipt,
            timestamp_only_counts={
                "required": len(temporal_pairs),
                "disputed": sum(map(len, times.values())) - 2 * len(temporal_pairs),
            },
        )

    require(sources["split"] == "development" and len(cases) == 8,
            "This label freeze requires the eight development recordings.")
    manifest = {
        "schema": "clipmind-screen-agreed-labels-v1",
        "split": "development",
        "annotation_status": STATUS,
        "artifact_paths_relative_to": "evaluation",
        "tolerance_seconds": TOLERANCE,
        "source_manifest": source_receipt,
        "rules": rule_receipt,
        "clarification": clarification_receipt,
        "timestamp_only_agreement": [receipt(initial_path), receipt(revised_path)],
        "direct_source_review": receipt(source_review_path),
        "cases": cases,
    }
    with (STAGE / "labels.json").open("x", encoding="utf-8") as file:
        json.dump(manifest, file, ensure_ascii=False, indent=2, allow_nan=False)
        file.write("\n")


if __name__ == "__main__":
    main()
