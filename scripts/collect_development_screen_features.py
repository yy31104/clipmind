#!/usr/bin/env python3
"""Collect experimental features from completed development rank runs."""
from argparse import ArgumentParser
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from clipmind.evidence import load_complete_pack
from scripts.build_development_rank_manifest import assert_pack_matches, digest, lines, read, require
from scripts.development_screen_features import FEATURE_NAMES, Observation, features
from scripts.screen_evaluation import resolve_pack_path


SCHEMA = "clipmind-development-screen-features-v1"


def _collect_case(case, run, revision):
    case_id = case["case_id"]
    require(Path(case_id).name == case_id and case_id not in ("", ".", ".."), "Invalid case ID.")
    dump = run / "rank" / f"{case_id}.jsonl"
    pack = resolve_pack_path(case["pack_path"], run / "work")
    require(pack.is_relative_to(run / "work" / case_id / "library"), "Pack is outside its case.")
    manifest = load_complete_pack(pack)
    source = manifest["source"]
    require(source["platform"] == "local" and source["id"] == case["input_sha256"],
            f"Pack source does not match the run report for {case_id}.")
    require(manifest["completeness"]["visual_states"] == "complete",
            f"Visual evidence is incomplete for {case_id}.")
    assert_pack_matches(case, dump, run)

    header, *rank_rows = lines(dump)
    require(header.get("schema") == "clipmind-development-rank-v1", "Unsupported rank dump.")
    visual_rows = lines(pack / "visual_timeline.jsonl")
    ocr = {row["visual_state_ref"]: row for row in lines(pack / "ocr.jsonl")}
    observations = []
    for frame, rank_row in zip(visual_rows, rank_rows, strict=True):
        path = (pack / frame["file"]).resolve()
        require(path.is_relative_to(pack / "visual_states" / "all"), "Invalid screenshot path.")
        text = ocr[frame["id"]]
        observed_at = rank_row["source_timestamp"]
        if observed_at is None:
            observed_at = rank_row["timestamp"]
        observations.append(Observation(
            observed_at, path, tuple(text.get("layout", ())) if not text.get("error") else (),
        ))

    metadata = {
        "schema": SCHEMA,
        "case_id": case_id,
        "duration": header["duration"],
        "extraction_revision": revision,
        "rank_dump_sha256": digest(dump),
        "feature_names": FEATURE_NAMES,
    }
    rows = [{
        "timestamp": rank["timestamp"],
        "source_timestamp": rank["source_timestamp"],
        "features": row,
    } for rank, row in zip(rank_rows, features(observations), strict=True)]
    return metadata, rows


def collect(corpus_path, run, output):
    """Read a completed run and write the aligned sidecars to a new directory."""
    corpus = read(corpus_path)
    require(corpus.get("split") == "development", "Only exposed development runs may be used.")
    run = run.resolve()
    report = read(run / "results.json")
    require(report.get("mode") == "run" and report.get("status") in ("measured", "has_failures"),
            "Expected a completed development extraction report.")
    require(report["corpus_sha256"] == digest(corpus_path), "Corpus does not match the run report.")
    require([case["case_id"] for case in report["cases"]] == [case["case_id"] for case in corpus["cases"]],
            "Run report and corpus case order differ.")
    output.mkdir(parents=True, exist_ok=False)
    for case in report["cases"]:
        header, rows = _collect_case(case, run, report["code_revision"])
        with (output / f'{case["case_id"]}.jsonl').open("x", encoding="utf-8") as stream:
            for row in (header, *rows):
                print(json.dumps(row, allow_nan=False), file=stream)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--run", type=Path, required=True, help="Existing run with results, rank, and work.")
    parser.add_argument("--output", type=Path, required=True, help="New directory for the feature sidecars.")
    args = parser.parse_args()
    collect(args.corpus, args.run, args.output)


if __name__ == "__main__":
    main()
