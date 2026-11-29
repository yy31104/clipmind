"""Bind paired development features to the original recording and run receipt."""
from argparse import ArgumentParser
from hashlib import file_digest
import json
from pathlib import Path
import subprocess


def digest(path):
    with path.open("rb") as file:
        return file_digest(file, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_text())


def lines(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def assert_pack_matches(case, dump, run_root):
    work = run_root / "work"
    pack = Path(case["pack_path"].replace("<WORKDIR>", str(work))).resolve()
    require(pack.is_relative_to(work / case["case_id"] / "library"), "Pack is outside its case.")
    _, *entries = lines(dump)
    visual = lines(pack / "visual_timeline.jsonl")
    ocr = {row["visual_state_ref"]: row for row in lines(pack / "ocr.jsonl")}
    for saved, feature in zip(visual, entries, strict=True):
        for first, second in (("start", "timestamp"), ("source_timestamp", "source_timestamp")):
            a, b = saved.get(first), feature.get(second)
            aligned = ((a is None and b is None)
                       or (a is not None and b is not None and abs(a - b) <= .00050001))
            require(aligned, f"Feature and pack timestamps differ for {case['case_id']}.")
        require(saved.get("information_boundary") == feature["information_boundary"],
                f"Feature and pack decisions differ for {case['case_id']}.")
        require(bool(saved.get("dedupe_warning")) == feature["dedupe_warning"]
                and bool(ocr.get(saved["id"], {}).get("error")) == feature["ocr_warning"],
                f"Feature and pack warnings differ for {case['case_id']}.")


def build(dataset, sides, revision, destination):
    corpus = dataset / "corpus.json"
    labels = dataset / "labels.json"
    corpus_data, labels_data = read(corpus), read(labels)
    require(corpus_data["split"] == labels_data["split"] == "development",
            "Only exposed development cases may be used for fitting.")
    catalog = {case["case_id"]: case for case in corpus_data["cases"]}
    require(len(catalog) == 8 and catalog.keys() == labels_data["cases"].keys(),
            "Expected one label record for each of the eight development videos.")
    recording_ids = {cid: row["original_media"]["sha256"] for cid, row in catalog.items()}
    require(len(set(recording_ids.values())) == len(catalog), "Original recording repeated.")
    expected = {"corpus_sha256": digest(corpus), "labels_sha256": digest(labels)}
    manifest = {"split": "development", "revision": revision, **expected,
                "runtime_fingerprint": None, "result_sha256": {}, "runs": [], "ocr": {}}

    for side, profile, root in sides:
        require((root / "exit").read_text().strip() in ("0", "1"), f"Interrupted run: {side}")
        report_path = root / "results.json"
        report = read(report_path)
        require(report["code_revision"] == revision and not report["working_tree_dirty"],
                f"Commit mismatch: {side}")
        require(all(report[k] == value for k, value in expected.items()), f"Input mismatch: {side}")
        require(tuple(report["configuration"][k] for k in ("asr_provider", "ocr_provider")) == profile,
                f"Provider mismatch: {side}")
        runtime_hash = report["runtime_code_fingerprint"]["sha256"]
        require(manifest["runtime_fingerprint"] in (None, runtime_hash), "Runtime bytes differ.")
        manifest["runtime_fingerprint"] = runtime_hash
        manifest["result_sha256"][side] = digest(report_path)
        require([case["case_id"] for case in report["cases"]] == list(catalog),
                f"Report is missing development cases: {side}")

        for case in report["cases"]:
            cid = case["case_id"]
            source = dataset / "working" / cid / "input.mp4"
            require(digest(source) == labels_data["cases"][cid]["input_sha256"] == case["input_sha256"],
                    f"Input bytes differ: {side}/{cid}")
            require(not case["cleanup_leftovers"], f"Residual media: {side}/{cid}")
            complete = case["completeness"]
            require(complete["visual_states"] == "complete" and complete["ocr"] in {"complete", "partial"}
                    and case["status"] in {"measured", "incomplete"},
                    f"No usable visual evidence: {side}/{cid}")
            if complete["transcript"] != "complete":
                audio = subprocess.check_output([
                    "ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index",
                    "-of", "csv=p=0", str(source),
                ], text=True).strip()
                require(not audio, f"Unexplained incomplete extraction: {side}/{cid}")

            dump = root / "rank" / f"{cid}.jsonl"
            assert_pack_matches(case, dump, root)
            manifest["runs"].append({
                "case_id": cid, "backend": side, "recording": recording_ids[cid],
                "kind": "software", "labels": str(labels), "dump": str(dump), "dump_sha256": digest(dump),
            })
            manifest["ocr"][f"{side}/{cid}"] = {
                "reference_units": case["code_roi_ocr_reference_units"],
                "errors": case["code_roi_ocr_errors"], "status": case["status"],
                "failed_code_references": case["code_roi_ocr_failed_references"],
                "failed_frame_calls": case["diagnostics"].get("ocr_failure_count", 0),
            }

    with destination.open("x") as file:
        json.dump(manifest, file, indent=2)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    for name in ("dataset", "mac", "docker", "output"):
        parser.add_argument(f"--{name}", required=True, type=Path)
    parser.add_argument("--revision", required=True)
    args = parser.parse_args()
    build(args.dataset.resolve(), [
        ("mac", ("mlx", "vision"), args.mac.resolve()),
        ("docker", ("faster-whisper", "tesseract"), args.docker.resolve()),
    ], args.revision, args.output)
