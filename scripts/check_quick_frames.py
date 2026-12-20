"""Score existing quick-frame packs against the COSCUP slide visits.

Run from the repository root with the pre-change pack then the new pack.
The scoring choices below describe the source lecture, never extraction.
"""
import argparse
import json
from pathlib import Path

CASE = "coscup2020-python"
DATA = Path(__file__).resolve().parents[1] / "docs" / "data"
# The title and closing slides reappear in the editor near the end.
REPEATS = {901: 42, 902: 870}
SLIDES_END = 933


def score(pack, labels):
    manifest = json.loads((pack / "manifest.json").read_text(encoding="utf-8"))
    if (manifest["source"]["id"] != labels["input_sha256"]
            or manifest["configuration"]["outputs"] != ["frames"]
            or manifest["completeness"]["visual_states"] != "compact"):
        raise ValueError(f"{pack.name} is not a local quick-frame run on the reference file")
    rows = (pack / "visual_timeline.jsonl").read_text(encoding="utf-8").splitlines()
    frames = [json.loads(row) for row in rows]
    if len(frames) != manifest["counts"]["preview_visual_states"]:
        raise ValueError("Preview count differs from the timeline")
    images = [pack / row["file"] for row in frames]
    stamps = [row["source_timestamp"] for row in frames]
    # The projector is blank around 48 seconds. A timestamp there cannot
    # stand in for the title slide, even if its timeline interval overlaps.
    onsets = labels["slide_changes"]
    found = {start: [t for t in stamps if start <= t < end and not 47 <= t < 49]
             for start, end in zip(onsets, onsets[1:] + [SLIDES_END])}
    pages = {REPEATS.get(t, t) for t, times in found.items() if times}
    return {
        "selector": manifest["configuration"]["preview_algorithm"],
        "samples": manifest["counts"]["candidate_frames"],
        "kept": len(frames),
        "jpeg_bytes": sum(p.stat().st_size for p in images),
        "distinct_pages": len(pages),
        "visits": sum(bool(times) for times in found.values()),
        "missed_visit_onsets": [t for t, times in found.items() if not times],
        "image_seconds_by_visit": found,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    args = parser.parse_args()
    labels = json.loads((DATA / "v140-holdout-labels.json").read_text(encoding="utf-8"))["cases"][CASE]
    print(json.dumps({
        "case": CASE, "input_sha256": labels["input_sha256"],
        "measurement": "Page presence during each visit, using actual image timestamps.",
        "repeated_pages": REPEATS, "slides_end": SLIDES_END, "blank_interval": [47, 49],
        "reference_pages": len(set(labels["slide_changes"]) - REPEATS.keys()),
        "reference_visits": len(labels["slide_changes"]),
        "before": score(args.before, labels), "after": score(args.after, labels),
    }, indent=2))


if __name__ == "__main__":
    main()
