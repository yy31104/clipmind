"""Local diagnostics. Use a fresh process for each extraction selection."""
from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import tempfile
import time
from pathlib import Path


def search(root: Path) -> dict:
    from clipmind.sdk import PackLibrary
    from tests.pack_fixture import make_complete_pack

    for n in range(24):
        pack = make_complete_pack(root, name=f"pack-{n:02d}", source_id=f"source-{n:02d}")
        for kind in ("ocr", "transcript"):
            rows = [{"id": f"{kind}-{k}", "timestamp": k, "start": k,
                     "text": f"stage {k} " + ("commit queue" if k == 121 else "reading input")}
                    for k in range(400)]
            (pack / f"{kind}.jsonl").write_text(
                "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    library = PackLibrary(root)
    times = []
    hashes = set()
    for _ in range(31):
        start = time.perf_counter()
        rows = library.search("commit queue", limit=24)
        times.append(round(1000 * (time.perf_counter() - start), 3))
        assert len(rows) == 24
        hashes.add(hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest())
    assert len(hashes) == 1
    return dict(cold_ms=times[0], warm_median_ms=statistics.median(times[1:]),
                warm_p95_ms=sorted(times[1:])[28], trace_ms=times, sha256=hashes.pop())


def listing() -> dict:
    """Compare serialization of completed library cards and the full API response."""
    import tracemalloc
    from clipmind.jobs import Job

    jobs = []
    for i in range(24):
        frames = [{"file": f"visual_states/all/{k}.jpg", "timestamp": k, "text": "Queue state " * 16}
                  for k in range(400)]
        jobs.append(Job(id=f"job-{i}", url="local", title="Example", status="done",
                        result={"visual_states": frames, "visual_preview": frames[::10]}))
    report = {}
    for summary in [False, True]:
        tracemalloc.start()
        start = time.perf_counter()
        payload = json.dumps([job.public(summary=summary) for job in jobs]).encode()
        elapsed = time.perf_counter() - start
        peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        report["summary" if summary else "full"] = {
            "bytes": len(payload), "serialization_peak_bytes": peak,
            "elapsed_ms_with_tracing": round(elapsed * 1000, 3),
        }
    return report


def extract(root: Path, source: Path, outputs: list[str] | None) -> dict:
    import resource
    import sys
    from clipmind.sdk import ClipMind

    start = time.perf_counter()
    pack, = ClipMind(out_dir=root).analyze_sync(str(source.resolve()), outputs=outputs)
    elapsed = time.perf_counter() - start
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    manifest = json.loads((pack.root / "manifest.json").read_text(encoding="utf-8"))
    return dict(selection=outputs or "all", seconds=round(elapsed, 2),
                main_peak_mib=round(rss / (1024 ** 2 if sys.platform == "darwin" else 1024), 2),
                pack_bytes=sum(p.stat().st_size for p in pack.root.rglob("*") if p.is_file()),
                counts=manifest["counts"], status=manifest["completeness"], timings=manifest["timings"])


def compare_modes(source: Path) -> dict:
    """Rotate the first position and give every run a fresh interpreter and pack."""
    import subprocess
    import sys

    modes = ["all", "speech", "frames", "ocr"]
    trials = []
    for offset in range(len(modes)):
        for mode in modes[offset:] + modes[:offset]:
            command = [sys.executable, "-m", "scripts.measure_product", "--video", str(source)]
            if mode != "all":
                command.extend(["--output", mode])
            report = json.loads(subprocess.check_output(command))
            trials.append({"round": offset + 1, "mode": mode, **report})
            print(offset + 1, mode, report["seconds"], report["main_peak_mib"], file=sys.stderr,
                  flush=True)
    medians = {
        mode: {k: statistics.median(t[k] for t in trials if t["mode"] == mode)
               for k in ("seconds", "main_peak_mib", "pack_bytes")} for mode in modes
    }
    return {"medians": medians, "trials": trials}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", type=Path)
    parser.add_argument("--listing", action="store_true")
    parser.add_argument("--compare-modes", action="store_true",
                        help="run four fresh processes per selection on the given video")
    parser.add_argument("--output", choices=["frames", "ocr", "speech"], action="append")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp)
        if args.compare_modes:
            if not args.video or args.output or args.listing:
                parser.error("--compare-modes requires --video and no other measurement mode")
            result = compare_modes(args.video)
        elif args.listing:
            result = listing()
        else:
            result = extract(path, args.video, args.output) if args.video else search(path)
        print(json.dumps(result, indent=2))
