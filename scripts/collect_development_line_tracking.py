#!/usr/bin/env python3
"""Collect, track, and align 2 Hz source observations for a development experiment."""
from __future__ import annotations

from argparse import ArgumentParser
import asyncio
from collections import OrderedDict
from dataclasses import replace
from hashlib import sha256
import json
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.build_development_rank_manifest import digest, lines, read, require


SAMPLE_SCHEMA = "clipmind-development-line-samples-v1"
OCR_SCHEMA = "clipmind-development-line-ocr-v1"
CANDIDATE_SCHEMA = "clipmind-development-line-candidates-v1"
SIDECAR_SCHEMA = "clipmind-development-line-features-v1"
SAMPLE_FPS = 2
SAMPLE_WIDTH = 640


def write_rows(path, header, rows):
    with path.open("x", encoding="utf-8") as file:
        for row in (header, *rows):
            print(json.dumps(row, ensure_ascii=False, allow_nan=False), file=file)


def sample(corpus, case_id, video, input_sha256, output):
    from clipmind.media import sample_frames

    catalog = read(corpus)
    require(catalog.get("split") == "development", "Expected a development corpus.")
    cases = [case for case in catalog["cases"] if case["case_id"] == case_id]
    require(len(cases) == 1, "Expected one matching development case.")
    working = cases[0].get("working_input", {})
    if input_sha256 is not None and working.get("sha256") is not None:
        require(input_sha256 == working["sha256"], "Input digest differs from the corpus.")
    expected = input_sha256 or working.get("sha256")
    require(expected, "Supply the verified working input SHA-256 for this corpus.")
    video = video if video is not None else corpus.parent / working["path"]
    require(digest(video) == expected, "Input bytes differ from the expected development source.")
    output.mkdir(parents=True, exist_ok=False)
    frames = asyncio.run(sample_frames(video, output, fps=SAMPLE_FPS, width=SAMPLE_WIDTH))
    require(frames and all(frame.source_timestamp is not None for frame in frames),
            "Expected real FFmpeg presentation timestamps for every sample.")
    rows = [{"index": frame.index, "timestamp": frame.source_timestamp,
             "file": frame.path.name, "sha256": digest(frame.path)} for frame in frames]
    write_rows(output / "samples.jsonl", {
        "schema": SAMPLE_SCHEMA, "case_id": case_id, "sample_fps": SAMPLE_FPS,
        "width": SAMPLE_WIDTH, "input_sha256": expected, "corpus_sha256": digest(corpus),
        "source_stream_index": frames[0].source_stream_index, "sample_count": len(rows),
    }, rows)


def read_samples(directory):
    header, *rows = lines(directory / "samples.jsonl")
    require(header.get("schema") == SAMPLE_SCHEMA and header.get("sample_fps") == SAMPLE_FPS
            and header.get("width") == SAMPLE_WIDTH and header.get("sample_count") == len(rows)
            and rows, "Expected a complete 2 Hz, 640-pixel sample trace.")
    previous = -1.
    for index, row in enumerate(rows):
        timestamp = row["timestamp"]
        require(row["index"] == index and row["file"] == f"s_{index + 1:05d}.jpg"
                and type(timestamp) in (float, int) and math.isfinite(timestamp)
                and 0 <= timestamp and timestamp > previous, "Invalid source sample timeline.")
        previous = timestamp
    return header, rows


def load_image(directory, row):
    import cv2
    import numpy as np

    path = directory / row["file"]
    encoded = path.read_bytes()
    require(sha256(encoded).hexdigest() == row["sha256"], f"Sample digest differs at index {row['index']}.")
    image = cv2.imdecode(np.frombuffer(encoded, dtype=np.uint8), cv2.IMREAD_COLOR)
    require(image is not None and image.shape[1] == SAMPLE_WIDTH,
            f"Invalid sampled image at index {row['index']}.")
    return path, image


def collect_ocr(directory, provider, languages, output):
    from clipmind import ocr
    from clipmind.config import Settings

    header, samples = read_samples(directory)
    config = Settings()
    if provider == "vision":
        languages = languages or "en-US"
        config = replace(config, ocr_languages=tuple(languages.split(",")))
        recognizer = ocr.VisionTextRecognizer(config)
    else:
        languages = languages or "eng"
        config = replace(config, tesseract_languages=languages)
        recognizer = ocr.TesseractTextRecognizer(config)
    require(recognizer.available(), f"The local {provider} recognizer is unavailable.")
    require(not output.exists(), "Choose a new OCR output file.")

    saved = OrderedDict()
    results = []
    recognized = reused = 0
    for row in samples:
        path, image = load_image(directory, row)
        signature = (image.shape, sha256(image).digest())
        error = None
        if signature in saved:
            layout = saved[signature]
            saved.move_to_end(signature)
            reused += 1
        else:
            try:
                layout = [block.public() for block in recognizer.recognize(path.resolve()).blocks]
            except (OSError, RuntimeError) as exc:
                layout, error = None, type(exc).__name__
            else:
                recognized += 1
                saved[signature] = layout
                if len(saved) > 256:
                    saved.popitem(last=False)
        results.append({"index": row["index"], "timestamp": row["timestamp"],
                        "layout": layout, "error": error})

    meta = {
        "schema": OCR_SCHEMA, "case_id": header["case_id"], "input_sha256": header["input_sha256"],
        "sample_manifest_sha256": digest(directory / "samples.jsonl"), "provider": provider,
        "languages": languages, "recognized": recognized, "reused": reused,
        "failures": len(samples) - recognized - reused,
    }
    write_rows(output, meta, results)


def analyze(directory, ocr_path, rank_run, candidates, sidecar):
    from scripts import development_line_tracking as tracking

    require(candidates.resolve() != sidecar.resolve() and not (candidates.exists() or sidecar.exists()),
            "Choose distinct, new candidate and sidecar outputs.")
    sample_meta, samples = read_samples(directory)
    case_id = sample_meta["case_id"]
    require(Path(case_id).name == case_id and case_id not in ("", ".", ".."), "Invalid case ID.")
    input_sha256 = sample_meta["input_sha256"]
    sample_sha256 = digest(directory / "samples.jsonl")
    ocr_meta, *ocr_rows = lines(ocr_path)
    require(ocr_meta["schema"] == OCR_SCHEMA and ocr_meta["case_id"] == case_id
            and ocr_meta["sample_manifest_sha256"] == sample_sha256
            and ocr_meta["input_sha256"] == input_sha256, "OCR trace uses different samples.")
    for frame, observation in zip(samples, ocr_rows, strict=True):
        require(frame["index"] == observation["index"] and frame["timestamp"] == observation["timestamp"],
                "OCR and source sample clocks differ.")
        blocks = observation["layout"]
        require((blocks is None and bool(observation["error"]))
                or (isinstance(blocks, list) and observation["error"] is None), "Invalid OCR observation.")

    report = read(rank_run / "results.json")
    require(report.get("mode") == "run" and report.get("status") in ("measured", "has_failures")
            and report["corpus_sha256"] == sample_meta["corpus_sha256"],
            "Rank receipt and sample corpus differ.")
    require(report["configuration"]["ocr_provider"] == ocr_meta["provider"],
            "Rank and dense OCR providers differ.")
    cases = [case for case in report["cases"] if case["case_id"] == case_id]
    require(len(cases) == 1 and cases[0]["input_sha256"] == input_sha256,
            "Rank receipt and sampled source differ.")
    dump = rank_run / "rank" / f"{case_id}.jsonl"
    rank_meta, *rank_rows = lines(dump)
    require(rank_meta["schema"] == "clipmind-development-rank-v1" and rank_rows,
            "Expected a complete rank dump.")
    require(rank_meta["duration"] > samples[-1]["timestamp"], "Sample and rank durations differ.")

    rows = tracking.track([frame["timestamp"] for frame in samples],
                          [observation["layout"] for observation in ocr_rows],
                          lambda i: load_image(directory, samples[i])[1])
    provenance = {
        "case_id": case_id, "input_sha256": input_sha256, "sample_manifest_sha256": sample_sha256,
        "ocr_trace_sha256": digest(ocr_path), "ocr_provider": ocr_meta["provider"],
        "duration": rank_meta["duration"],
    }
    write_rows(candidates, {
        **provenance, "schema": CANDIDATE_SCHEMA, "sample_fps": SAMPLE_FPS, "width": SAMPLE_WIDTH,
        "timestamp_clock": "actual_source_pts", "feature_names": tracking.FEATURE_NAMES[:-2],
        "sample_count": len(rows), "event_count": sum(row["rule_event"] is not None for row in rows),
    }, ({"index": frame["index"], **row} for frame, row in zip(samples, rows, strict=True)))
    write_rows(sidecar, {
        **provenance, "schema": SIDECAR_SCHEMA, "extraction_revision": report["code_revision"],
        "rank_dump_sha256": digest(dump), "candidate_trace_sha256": digest(candidates),
        "feature_names": tracking.FEATURE_NAMES,
    }, tracking.align(rows, rank_rows))


def main():
    parser = ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    sampler = commands.add_parser("sample", help="Retain original sampled images and their source PTS.")
    sampler.add_argument("--corpus", type=Path, required=True)
    sampler.add_argument("--case", required=True, dest="case_id")
    sampler.add_argument("--video", type=Path, help="Override the corpus-relative working input path.")
    sampler.add_argument("--input-sha256", help="Verified input digest when absent from the corpus.")
    sampler.add_argument("--output", type=Path, required=True, help="New sample directory.")

    recognizer = commands.add_parser("ocr", help="Recognize positioned lines in the retained images.")
    recognizer.add_argument("--samples", type=Path, required=True)
    recognizer.add_argument("--provider", choices=("vision", "tesseract"), required=True)
    recognizer.add_argument("--languages", help="Vision comma list or Tesseract plus list.")
    recognizer.add_argument("--output", type=Path, required=True, help="New OCR JSONL file.")

    tracker = commands.add_parser("analyze", help="Emit native candidates and a rank-aligned sidecar.")
    tracker.add_argument("--samples", type=Path, required=True, dest="directory")
    tracker.add_argument("--ocr", type=Path, required=True, dest="ocr_path")
    tracker.add_argument("--rank-run", type=Path, required=True, help="Existing results.json and rank dumps.")
    tracker.add_argument("--candidates", type=Path, required=True, help="New native candidate JSONL file.")
    tracker.add_argument("--sidecar", type=Path, required=True, help="New rank-aligned JSONL file.")
    options = vars(parser.parse_args())
    command = options.pop("command")
    if command == "sample":
        sample(**options)
    elif command == "ocr":
        options["directory"] = options.pop("samples")
        collect_ocr(**options)
    else:
        analyze(**options)


if __name__ == "__main__":
    main()
