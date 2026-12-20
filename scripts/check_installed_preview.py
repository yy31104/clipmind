"""Smoke-test an installed, running ClipMind preview in an empty test library."""
from __future__ import annotations

import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import json
from pathlib import Path
import subprocess
import tempfile
from threading import Thread
import time
from urllib.request import Request, urlopen
import zipfile


def check(port: int, library: Path, check_ocr: bool = False) -> None:
    origin = f"http://127.0.0.1:{port}"

    def request(endpoint, body=None, content_type="application/octet-stream"):
        req = Request(origin + endpoint, data=body, headers={"Content-Type": content_type})
        with urlopen(req, timeout=15) as response:
            return response.read()

    def verify_job(job_id, headings=()):
        for _ in range(120):
            result = json.loads(request("/api/jobs/" + job_id))
            if result["status"] in ("done", "error", "interrupted"):
                break
            time.sleep(.5)
        assert result["status"] == "done", (result["status"], result.get("error_code"))
        assert not (library / job_id / "acquisition").exists()
        archive = request("/api/jobs/" + job_id + "/evidence.zip")
        with zipfile.ZipFile(BytesIO(archive)) as pack:
            assert pack.testzip() is None
            manifest = json.loads(pack.read(job_id + "/manifest.json"))
            assert manifest["completeness"]["transcript"] == "skipped"
            assert not any(name.endswith((".mp4", ".wav")) for name in pack.namelist())
            if headings:
                assert manifest["configuration"]["outputs"] == ["ocr"]
                assert manifest["completeness"]["ocr"] == "complete", manifest["diagnostics"]
                records = pack.read(job_id + "/ocr.jsonl").splitlines()
                text = " ".join(json.loads(record)["text"] for record in records).upper()
                missing = [word for word in headings if word not in text]
                assert not missing, (missing, text)
                print(f"Found all {len(headings)} slide keywords in the screen-text ZIP.")
                return
            assert manifest["configuration"]["outputs"] == ["frames"]
            assert manifest["completeness"]["ocr"] == "skipped"
            frames = [name for name in pack.namelist() if name.endswith(".jpg")]
            assert 0 < len(frames) == manifest["counts"]["preview_visual_states"] <= 24
            print(f"Extracted {len(frames)} images. ZIP checked. No temporary media remained.")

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
        verify_job(job_id)

        # Serve only the fixture directory. Exercise the packaged downloader
        # without requiring access to any external video or browser profile.
        handler = partial(SimpleHTTPRequestHandler, directory=work)
        with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                url = f"http://127.0.0.1:{server.server_port}/{path.name}"
                payload = json.dumps({"text": url, "outputs": ["frames"]}).encode()
                posted = json.loads(request("/api/jobs", payload, "application/json"))
                linked, = posted["jobs"]
                assert linked["id"] != job_id and linked["url"] == url
                verify_job(linked["id"])
            finally:
                server.shutdown()
                thread.join(5)
        assert path.read_bytes() == body

        if check_ocr:
            from clipmind.demo import SLIDES, build_sample_video
            slide_video = build_sample_video(Path(work) / "Teacher's first lesson")
            slides = json.loads(request(
                "/api/uploads?filename=slides.mp4&outputs=ocr&temporary=true",
                slide_video.read_bytes(),
            ))
            verify_job(slides["id"], [title.split()[0] for title, _ in SLIDES])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--library", type=Path, required=True)
    parser.add_argument("--check-ocr", action="store_true", help="Run with the installed ClipMind interpreter")
    args = parser.parse_args()
    check(args.port, args.library, args.check_ocr)
