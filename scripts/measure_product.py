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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", type=Path)
    parser.add_argument("--output", choices=["frames", "ocr", "speech"], action="append")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp)
        result = extract(path, args.video, args.output) if args.video else search(path)
        print(json.dumps(result, indent=2))
