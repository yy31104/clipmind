"""Score ranked jumps in offline scripted packs, without changing the source library."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import shutil
import sqlite3
import sys
import tempfile
import time
from pathlib import Path
from statistics import mean

import clipmind
from clipmind.index import EvidenceIndex
from clipmind.sdk import PackLibrary
from scripts.timestamp_fixture import MANIFEST, dataset, fingerprint

LOCK = "9e64b4b7f8206ebf6683440cf60a230310a449eaacbabbbe2907566c85392415"
MODES = ("transcript", "ocr", "combined")


def evidence_map(recordings):
    """Map hits to source cues independently of rank, query and tolerance."""
    cues = {}
    for rec in recordings:
        for start, _, text in rec["speech"]:
            cues[rec["id"], "transcript", start] = (start, text, text)
        for card in rec["screen"]:
            for timestamp in card["frames"]:
                cues[rec["id"], "ocr", timestamp] = (
                    card["frames"][0], card["visible"], card.get("ocr", card["visible"])
                )
    return cues


def score(rec_id, case, results, cues, tolerance):
    seen = set()
    jumps = []
    rank = None
    for result in results:
        for hit in result["hits"]:
            t, kind, text = hit["timestamp"], hit["kind"], hit["text"]
            origin = result["job_id"]
            start, visible, indexed = cues[origin, kind, t]
            if text != indexed or case["q"].casefold() not in text.casefold():
                raise ValueError("Returned snippet differs from the indexed evidence")
            if (origin, start) in seen:
                continue
            seen.add((origin, start))
            jumps.append([origin, kind, t, text])
            if rank or case["interval"] is None or rec_id != origin:
                continue
            left, right = case["interval"]
            if (left - tolerance <= t <= right + tolerance
                    and case["kind"] in (kind, "either")
                    and case["expected"] in text and case["expected"] in visible
                    and case["q"].casefold() in visible.casefold()):
                rank = len(jumps)
    return {**case, "recording": rec_id, "rank": rank, "jumps": jumps}


def p95(values):
    return round(sorted(values)[math.ceil(len(values) * 0.95) - 1] / 1e6, 4)


def summarize(rows):
    positives = [x for x in rows if x["kind"] != "absent"]
    negatives = [x for x in rows if x["kind"] == "absent"]
    screen = [x for x in rows if x["tag"] == "screen-only"]
    return {
        "targets": len(positives),
        "top1": sum(x["rank"] == 1 for x in positives),
        "top3": sum(0 < (x["rank"] or 0) <= 3 for x in positives),
        "mrr": round(mean(1/x["rank"] if x["rank"] else 0 for x in positives), 6)
        if positives else None,
        "absent": len(negatives),
        "false_jumps": sum(bool(x["jumps"]) for x in negatives),
        "screen_only": len(screen),
        "screen_missed_at_3": sum(not x["rank"] or x["rank"] > 3 for x in screen),
        "screen_missed_any_rank": sum(not x["rank"] for x in screen),
        "cold_p95_ms": p95([x["cold_ns"] for x in rows]),
        "warm_p95_ms": p95([n for x in rows for n in x["warm_ns"]]),
    }


def lookup(index, q):
    before = time.perf_counter_ns()
    results = index.search(q)
    return results, time.perf_counter_ns() - before


def check_library(library, index, rows):
    """Include pack discovery, validation and index creation in separate timings."""
    for row in rows:
        # Only the disposable copy created by run() can reach this point.
        (library.root / ".evidence-index.sqlite3").unlink(missing_ok=True)
        expected = index.search(row["q"])
        times = []
        for _ in range(4):
            actual, elapsed = lookup(library, row["q"])
            if actual != expected:
                raise AssertionError("Combined benchmark differs from PackLibrary.search")
            times.append(elapsed)
        row["sdk_cold_ns"], *row["sdk_warm_ns"] = times
    return {
        "cold_p95_ms": p95([r["sdk_cold_ns"] for r in rows]),
        "warm_p95_ms": p95([t for r in rows for t in r["sdk_warm_ns"]]),
    }


def evaluate(mode, recordings, library, work, tolerance, repeats):
    index = EvidenceIndex(work / "index.sqlite")
    for pack in library.list():
        index.sync(pack.id, pack.root)
    # Restrict inputs before scoring and truncation. Never edit a pack.
    with sqlite3.connect(index.path, isolation_level=None) as conn:
        if mode != "combined":
            conn.execute("DELETE FROM documents WHERE kind != ?", (mode,))
        conn.execute("VACUUM")
        counts = dict(conn.execute("SELECT kind, COUNT(*) FROM documents GROUP BY kind"))
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.close()
    cues = evidence_map(recordings)
    rows = []
    for rec in recordings:
        for case in rec["queries"]:
            # The first search against a separate index file. OS cache stays enabled.
            cold = work / "cold.sqlite"
            shutil.copyfile(index.path, cold)
            results, elapsed = lookup(EvidenceIndex(cold), case["q"])
            cold.unlink()
            rows.append(dict(score(rec["id"], case, results, cues, tolerance),
                             cold_ns=elapsed, warm_ns=[]))
    for _ in range(repeats):
        for row in rows:
            results, elapsed = lookup(index, row["q"])
            row["warm_ns"].append(elapsed)
            if score(row["recording"], row, results, cues, tolerance)["jumps"] != row["jumps"]:
                raise AssertionError("Cold and warm jumps disagree")
    sdk = check_library(library, index, rows) if mode == "combined" else None
    groups = {}
    for key in ("recording", "kind", "tag"):
        groups[key] = {v: summarize([x for x in rows if x[key] == v])
                       for v in sorted({x[key] for x in rows})}
    return dict(index_bytes=index.path.stat().st_size, documents=counts, sdk=sdk,
                overall=summarize(rows), groups=groups, cases=rows)


def run(split, packs, repeats, runtime):
    package = Path(clipmind.__file__).resolve().parent
    if package != (runtime / "clipmind").resolve():
        raise ValueError("Unexpected ClipMind runtime. Check PYTHONPATH and -P.")
    if hashlib.sha256(MANIFEST.read_bytes()).hexdigest() != LOCK:
        raise ValueError("Manifest differs from the locked fixture")
    recordings = dataset(split)
    tolerance = json.loads(MANIFEST.read_bytes())["tolerance_seconds"]
    report = dict(split=split, manifest_sha256=LOCK, packs_sha256=fingerprint(packs),
                  index_sha256=hashlib.sha256((package / "index.py").read_bytes()).hexdigest(),
                  repeats=repeats, modes={})
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        for rec in recordings:
            shutil.copytree(packs / rec["id"], tmp / "library" / rec["id"])
        library = PackLibrary(tmp / "library")
        if {p.id for p in library.list()} != {r["id"] for r in recordings}:
            raise ValueError("Incomplete fixture")
        for mode in MODES:
            report["modes"][mode] = evaluate(mode, recordings, library, tmp / mode,
                                             tolerance, repeats)
        if fingerprint(library.root) != report["packs_sha256"]:
            raise ValueError("Pack inputs changed")
    return report


if __name__ == "__main__":
    def offline(event, args):
        if event in ("socket.connect", "socket.getaddrinfo", "socket.sendto"):
            raise RuntimeError("The offline benchmark cannot contact a network service")

    sys.addaudithook(offline)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("dev", "held"), required=True)
    parser.add_argument("--packs", type=Path, required=True)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--repeats", type=int, default=20)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    if args.out.exists():
        parser.error("Choose an unused output path")
    report = run(args.split, args.packs, args.repeats, args.runtime)
    with args.out.open("x", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    for name, result in report["modes"].items():
        print(name, result["overall"])
