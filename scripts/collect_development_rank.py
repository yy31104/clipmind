#!/usr/bin/env python3
"""Save production screen-rank features during a development extraction."""
from argparse import ArgumentParser
from functools import wraps
import json
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import evaluate_real_talks


def recorder(workdir, destination):
    from clipmind import screen_rank, screen_rank_features

    annotate = screen_rank.annotate_information_boundaries
    features = screen_rank_features.features

    @wraps(annotate)
    def observe(frames, duration):
        if not frames:
            return annotate(frames, duration)
        case_id = frames[0].path.resolve().relative_to(workdir).parts[0]
        scored = {}

        def collect(states, length):
            for index, row in features(states, length):
                scored[index] = row
                yield index, row

        with patch.object(screen_rank_features, "features", collect):
            ranked = annotate(frames, duration)
        if not ranked:
            return False

        with (destination / f"{case_id}.jsonl").open("x", encoding="utf-8") as file:
            print(json.dumps({"schema": "clipmind-development-rank-v1",
                              "duration": duration}), file=file)
            for index, frame in enumerate(frames):
                print(json.dumps({
                    "timestamp": frame.timestamp,
                    "source_timestamp": frame.source_timestamp,
                    "information_boundary": frame.information_boundary,
                    "change_kind": frame.change_kind,
                    "ocr_warning": bool(frame.ocr_warning),
                    "dedupe_warning": bool(frame.dedupe_warning),
                    "features": scored.get(index),
                }, allow_nan=False), file=file)
        return True

    return patch.object(screen_rank, "annotate_information_boundaries", observe)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--rank-output", type=Path, required=True)
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--labels", type=Path, required=True)
    parser.add_argument("--workdir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--backend", choices=("mac", "docker"), required=True)
    parser.add_argument("--expected-runtime-fingerprint", type=Path)
    args = parser.parse_args()
    corpus = json.loads(args.corpus.read_text())
    labels = json.loads(args.labels.read_text())
    if corpus.get("split") != "development" or labels.get("split", "development") != "development":
        parser.error("features are collected only from an exposed development corpus")
    args.rank_output.mkdir(parents=True, exist_ok=False)
    runtime_args = []
    if args.expected_runtime_fingerprint:
        runtime_args.extend(("--expected-runtime-fingerprint", str(args.expected_runtime_fingerprint)))
    if args.backend == "docker":
        runtime_args.append("--installed-runtime")
    asr, ocr = ("mlx", "vision") if args.backend == "mac" else ("faster-whisper", "tesseract")
    with recorder(args.workdir.resolve(), args.rank_output):
        return evaluate_real_talks.main([
            "run", "--corpus", str(args.corpus), "--labels", str(args.labels),
            "--workdir", str(args.workdir), "--output", str(args.output),
            "--asr-provider", asr, "--ocr-provider", ocr, "--ocr-diagnostics", "--force",
            *runtime_args,
        ])


if __name__ == "__main__":
    raise SystemExit(main())
