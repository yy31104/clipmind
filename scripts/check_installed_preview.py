"""Smoke-test an installed, running ClipMind preview in an empty test library."""
from __future__ import annotations

import argparse
from io import BytesIO
import json
from pathlib import Path
import subprocess
import tempfile
import time
from urllib.request import urlopen
import zipfile


def check(port: int, library: Path) -> None:
    origin = f"http://127.0.0.1:{port}"

    def request(endpoint, body=None):
        with urlopen(origin + endpoint, data=body, timeout=15) as response:
            return response.read()

    if json.loads(request("/api/jobs?summary=true"))["jobs"]:
        raise ValueError("This test requires an empty disposable library")
    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / "preview.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=480x270:rate=5",
                        "-t", "6", "-c:v", "mpeg4", str(path)], check=True, timeout=30)
        body = path.read_bytes()
        job = json.loads(request("/api/uploads?filename=preview.mp4&outputs=frames&temporary=true", body))
        job_id = job["id"]
        assert Path(job["url"]).parent.resolve() == (library / job_id / "acquisition").resolve()
        for _ in range(120):
            result = json.loads(request("/api/jobs/" + job_id))
            if result["status"] in ("done", "error", "interrupted"):
                break
            time.sleep(.5)
        assert result["status"] == "done", (result["status"], result.get("error_code"))
        assert not (library / job_id / "acquisition").exists()
        assert path.read_bytes() == body
        archive = request("/api/jobs/" + job_id + "/evidence.zip")
        with zipfile.ZipFile(BytesIO(archive)) as pack:
            assert pack.testzip() is None
            manifest = json.loads(pack.read(job_id + "/manifest.json"))
            assert manifest["configuration"]["outputs"] == ["frames"]
            assert manifest["completeness"]["ocr"] == manifest["completeness"]["transcript"] == "skipped"
            frames = [name for name in pack.namelist() if name.endswith(".jpg")]
            assert 0 < len(frames) == manifest["counts"]["preview_visual_states"] <= 24
            assert not any(name.endswith((".mp4", ".wav")) for name in pack.namelist())
            print(f"Extracted {len(frames)} images. ZIP checked. No temporary media remained.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--library", type=Path, required=True)
    args = parser.parse_args()
    check(args.port, args.library)
