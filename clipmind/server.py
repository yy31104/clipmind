"""FastAPI app for video extraction, progress updates, and Evidence Pack access."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import uuid
from contextlib import asynccontextmanager
from functools import partial
from pathlib import Path
from threading import Lock, Thread

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import compact, handoff
from .outputs import Output, selected
from .config import WEB_DIR
from .jobs import JobStore
from .links import extract_sources, guess_title, normalize_url
from .evidence import EvidencePackError
from .ocr import _close_vision_worker, _worker_exiting
from .providers import TextRecognizer, TranscriptProvider
from .sdk import PackLibrary
from .sources import supported_sources

store = JobStore()


class _DownloadResponse(FileResponse):
    """Delete an owned export even after invalid ranges or disconnected clients."""

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            Path(self.path).unlink(missing_ok=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _asr_health
    _asr_health = _ASRHealthProbe()
    _worker_exiting.clear()
    store.start()
    try:
        yield
    finally:
        _worker_exiting.set()
        await asyncio.to_thread(_asr_health.close)
        await store.close()
        await asyncio.to_thread(_close_vision_worker)


app = FastAPI(title="ClipMind", lifespan=lifespan)


class SubmitBody(BaseModel):
    serial: bool = False
    outputs: list[Output] | None = Field(default=None, min_length=1)
    text: str
    reprocess: bool = False
    force: bool = False


class ReprocessBody(BaseModel):
    force: bool = False


class DeleteJobsBody(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=500)


@app.post("/api/jobs/delete")
async def delete_jobs(body: DeleteJobsBody, request: Request):
    # A page on another origin must not be able to remove local evidence.
    origin = request.headers.get("origin")
    if request.headers.get("sec-fetch-site") == "cross-site" or (
        origin and origin != str(request.base_url).rstrip("/")
    ):
        raise HTTPException(403, "Deletion requires a same-origin request.")
    deleted, failed = [], []
    for job_id in dict.fromkeys(body.ids):
        try:
            store.remove(job_id)
            deleted.append(job_id)
        except KeyError:
            failed.append({"id": job_id, "message": "Task not found. Refresh the list."})
        except ValueError:
            failed.append({"id": job_id, "message": "The task is running, or its directory cannot be moved safely."})
        except (OSError, sqlite3.Error):
            failed.append({"id": job_id, "message": "Files are in use or permission was denied. The task was not removed; try again shortly."})
    return {"deleted": deleted, "failed": failed, "recoverable": True}


MEDIA_EXTENSIONS = frozenset(
    {
        ".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v",
        ".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus",
    }
)


def _workdir(job_id: str) -> Path:
    job = store.jobs.get(job_id)
    if not job:
        raise HTTPException(404, "no such job")
    return store.workdir(job.id)


def _library() -> PackLibrary:
    return PackLibrary(store.storage.root)


def _pack(pack_id: str):
    try:
        return _library().get(pack_id)
    except EvidencePackError as exc:
        raise HTTPException(404, str(exc)) from exc


@app.post("/api/jobs")
async def submit(body: SubmitBody, summary: bool = False):
    urls = extract_sources(body.text)
    if not urls:
        raise HTTPException(400, "No supported URL or local media source was found.")
    outputs = selected(body.outputs)
    active = {
        normalize_url(j.url)
        for j in store.jobs.values()
        if j.status in ("queued", "running") and selected(j.options.get("outputs")) == outputs
    }
    jobs, skipped, reused = [], 0, 0
    for url in urls:
        cache_key = normalize_url(url)
        if cache_key in active:
            skipped += 1
            continue
        cached = None if body.reprocess else store.reusable(url, outputs=outputs)
        if cached is not None:
            jobs.append(cached.public(summary=summary))
            reused += 1
            continue
        jobs.append(
            store.submit(
                url,
                guess_title(body.text, url) or url,
                options={"force": body.force, "outputs": list(outputs), "serial": body.serial},
            ).public()
        )
        active.add(cache_key)
    return {
        "jobs": jobs,
        "found": len(urls),
        "skipped": skipped,
        "reused": reused,
    }


@app.post("/api/uploads")
async def upload(request: Request, filename: str, force: bool = False,
                 outputs: str | None = None, serial: bool = False):
    """Stream one browser-selected local file into the durable local library."""
    try:
        selection = selected(outputs.split(",") if outputs is not None else None)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    safe_name = Path(filename).name
    suffix = Path(safe_name).suffix.casefold()
    if not safe_name or suffix not in MEDIA_EXTENSIONS:
        raise HTTPException(
            415,
            "Unsupported media type. Choose a video or audio file supported by FFmpeg.",
        )
    upload_root = store.storage.root / ".uploads"
    upload_root.mkdir(parents=True, exist_ok=True)
    destination = upload_root / f"{uuid.uuid4().hex}{suffix}"
    maximum = store.config.max_upload_mb * 1024 * 1024
    written = 0
    try:
        with destination.open("xb") as handle:
            async for chunk in request.stream():
                written += len(chunk)
                if written > maximum:
                    raise HTTPException(
                        413,
                        f"File exceeds the configured {store.config.max_upload_mb} MB upload limit.",
                    )
                handle.write(chunk)
        if written == 0:
            raise HTTPException(400, "The uploaded file is empty.")
        job = store.submit(
            str(destination),
            Path(safe_name).stem,
            options={"force": force, "uploaded_filename": safe_name,
                     "outputs": list(selection), "serial": serial},
        )
        return job.public()
    except Exception:
        destination.unlink(missing_ok=True)
        raise


@app.post("/api/jobs/{job_id}/reprocess")
async def reprocess(job_id: str, body: ReprocessBody | None = None):
    source = store.jobs.get(job_id)
    if not source:
        raise HTTPException(404, "no such job")
    if source.status in {"queued", "running"}:
        raise HTTPException(409, "This job is already processing.")
    return store.submit(
        source.url,
        source.title,
        options={**source.options, "force": bool(body and body.force)},
    ).public()


@app.get("/api/jobs")
async def listing(summary: bool = False):
    return {"jobs": store.listing(summary=summary), "capacity": store.config.max_videos}


@app.get("/api/search")
async def search(q: str, limit: int = 20):
    return {"query": q, "results": store.search(q, limit=limit)}


@app.get("/api/packs")
async def packs():
    return {"packs": [pack.summary() for pack in _library().list()]}


@app.get("/api/packs/{pack_id}")
async def pack_detail(pack_id: str):
    return _pack(pack_id).summary()


@app.get("/api/packs/{pack_id}/transcript")
async def pack_transcript(pack_id: str):
    return {"pack_id": pack_id, "segments": _pack(pack_id).transcript}


@app.get("/api/packs/{pack_id}/timeline")
async def pack_timeline(pack_id: str):
    return {"pack_id": pack_id, "visual_states": _pack(pack_id).visual_timeline}


@app.get("/api/packs/{pack_id}/ocr")
async def pack_ocr(pack_id: str):
    return {"pack_id": pack_id, "records": _pack(pack_id).ocr}


@app.get("/api/packs/{pack_id}/search")
async def pack_search(pack_id: str, q: str, limit: int = 50):
    pack = _pack(pack_id)
    try:
        hits = pack.search(q, limit=limit)
    except EvidencePackError as exc:
        raise HTTPException(422, "Invalid search evidence in this pack") from exc
    return {
        "pack_id": pack.id,
        "query": q,
        "hits": hits,
    }


@app.get("/api/packs/{pack_id}/frame")
async def pack_frame(
    pack_id: str,
    visual_state_id: str | None = None,
    timestamp: float | None = None,
    preview: bool = False,
):
    try:
        path, _record = _pack(pack_id).frame(
            visual_state_id=visual_state_id,
            timestamp=timestamp,
            preview=preview,
        )
    except EvidencePackError as exc:
        raise HTTPException(404, str(exc)) from exc
    return FileResponse(path)


@app.get("/api/jobs/{job_id}")
async def detail(job_id: str):
    job = store.jobs.get(job_id)
    if not job:
        raise HTTPException(404, "no such job")
    data = job.public()
    note = store.workdir(job_id) / "note.md"
    data["note_markdown"] = note.read_text(encoding="utf-8") if note.exists() else None
    transcript = store.workdir(job_id) / "transcript.json"
    data["transcript"] = (
        json.loads(transcript.read_text(encoding="utf-8")) if transcript.exists() else []
    )
    return data


@app.get("/api/jobs/{job_id}/keyframes/{name}")
async def keyframe(job_id: str, name: str):
    root = (_workdir(job_id) / "keyframes").resolve()
    path = (root / name).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise HTTPException(404, "no such frame")
    return FileResponse(path)


@app.get("/api/jobs/{job_id}/visual_states/preview/{name}")
async def visual_preview(job_id: str, name: str):
    root = (_workdir(job_id) / "visual_states" / "preview").resolve()
    path = (root / name).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise HTTPException(404, "no such visual state")
    return FileResponse(path)


@app.get("/api/jobs/{job_id}/visual_states/all/{name}")
async def visual_state(job_id: str, name: str):
    root = (_workdir(job_id) / "visual_states" / "all").resolve()
    path = (root / name).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise HTTPException(404, "no such visual state")
    return FileResponse(path)


@app.get("/api/jobs/{job_id}/evidence.md")
async def evidence_file(job_id: str):
    path = _workdir(job_id) / "evidence.md"
    if not path.is_file():
        raise HTTPException(404, "evidence pack not ready")
    return FileResponse(
        path,
        media_type="text/markdown",
        filename=f"{job_id}-evidence.md",
    )


@app.get("/api/jobs/{job_id}/evidence.zip")
async def evidence_zip(job_id: str, profile: str = "full"):
    workdir = _workdir(job_id)
    if profile not in {"compact", "full", "text"}:
        raise HTTPException(400, "profile must be compact, full or text")
    # Concurrent downloads must not replace a ZIP another Windows response is
    # still reading. Each response owns a separate archive, removed after send.
    descriptor, temporary = tempfile.mkstemp(
        prefix=".clipmind-download-", suffix=".zip", dir=workdir.parent,
    )
    os.close(descriptor)
    destination = Path(temporary)
    exporter = compact.export_compact_zip if profile == "compact" else handoff.export_zip
    if profile == "text":
        exporter = partial(compact.export_compact_zip, image_policy="text")
    build = asyncio.create_task(asyncio.to_thread(exporter, workdir, destination))
    try:
        path = await asyncio.shield(build)
    except handoff.EvidencePackError as exc:
        destination.unlink(missing_ok=True)
        raise HTTPException(409, str(exc)) from exc
    except BaseException:
        # Cancelling a coroutine cannot stop its filesystem worker. Arrange
        # cleanup after that worker finishes rather than racing its ZIP writer.
        def discard_finished(task):
            try:
                task.result()
            except BaseException:
                pass
            destination.unlink(missing_ok=True)

        build.add_done_callback(discard_finished)
        raise
    return _DownloadResponse(
        path,
        media_type="application/zip",
        filename=f"{job_id}-{profile + '-' if profile != 'full' else ''}evidence.zip",
    )


@app.post("/api/jobs/{job_id}/handoff")
async def send_to_knowledge_base(job_id: str):
    if store.config.knowledge_base_inbox is None:
        raise HTTPException(
            409,
            "Knowledge Base Inbox is not configured. Set CLIPMIND_KB_INBOX and restart.",
        )
    try:
        return handoff.send_to_inbox(
            _workdir(job_id), store.config.knowledge_base_inbox
        )
    except handoff.EvidencePackError as exc:
        raise HTTPException(409, str(exc)) from exc


@app.get("/api/jobs/{job_id}/note.md")
async def note_file(job_id: str):
    path = _workdir(job_id) / "note.md"
    if not path.exists():
        raise HTTPException(404, "note not ready")
    return FileResponse(path, media_type="text/markdown",
                        filename=f"{job_id}.md")


@app.get("/api/events")
async def events(summary: bool = False):
    async def stream():
        queue = store.subscribe(summary=summary)
        try:
            yield f"data: {json.dumps({'type': 'hello'})}\n\n"
            while True:
                try:
                    payload = await asyncio.wait_for(queue.get(), timeout=15)
                    yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            store.unsubscribe(queue)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache",
                                      "X-Accel-Buffering": "no"})


_ocr_health_lock = Lock()
_ocr_health_started = False
_ocr_health_result: bool | None = None
_ASR_HEALTH_TIMEOUT = 300


class _ASRHealthProbe:
    def __init__(self):
        self.lock = Lock()
        self.thread: Thread | None = None
        self.process: subprocess.Popen | None = None
        self.result: bool | None = None
        self.closing = False
        self.frozen = getattr(sys, "frozen", False)
        self.subprocess_command: str | None = None
        self.deadline = 0.0

    def status(self, provider: TranscriptProvider) -> bool | None:
        with self.lock:
            if self.closing:
                return False
            if self.thread is None:
                if not self.frozen:
                    self.subprocess_command = {
                        "mlx-whisper": "import mlx_whisper",
                        "faster-whisper": "import faster_whisper",
                    }.get(provider.name)
                self.deadline = time.monotonic() + _ASR_HEALTH_TIMEOUT
                self.thread = Thread(target=self._check, args=(provider,), daemon=True)
                self.thread.start()
            if self.result is None and time.monotonic() >= self.deadline:
                return False
            return self.result

    def _check(self, provider: TranscriptProvider) -> None:
        try:
            if self.subprocess_command is None:
                ready = bool(provider.available())
            else:
                with subprocess.Popen(
                    [sys.executable, "-P", "-c", self.subprocess_command], stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                ) as child:
                    with self.lock:
                        self.process = child
                        if self.closing:
                            child.kill()
                    try:
                        ready = child.wait(timeout=max(0, self.deadline - time.monotonic())) == 0
                    except subprocess.TimeoutExpired:
                        child.kill()
                        ready = False
        except Exception:
            logging.getLogger(__name__).exception("ASR availability check failed")
            ready = False
        with self.lock:
            self.result = ready and time.monotonic() < self.deadline
            self.process = None

    def close(self) -> None:
        with self.lock:
            self.closing = True
            if self.process is not None:
                self.process.kill()
        # A child still being spawned will observe closing and be reaped by its owner.
        if self.thread is not None and self.subprocess_command is not None:
            self.thread.join()


_asr_health = _ASRHealthProbe()


def _check_ocr_health(provider: TextRecognizer) -> None:
    global _ocr_health_result
    try:
        _ocr_health_result = bool(provider.available())
    except Exception:
        logging.getLogger(__name__).exception("OCR availability check failed")
        _ocr_health_result = False


@app.get("/api/health")
async def health():
    import shutil

    global _ocr_health_started
    text = store.providers.text
    with _ocr_health_lock:
        if not _ocr_health_started:
            Thread(target=_check_ocr_health, args=(text,), daemon=True).start()
            _ocr_health_started = True
    ocr = _ocr_health_result
    asr = _asr_health.status(store.providers.transcript)
    diarizer = getattr(store.providers, "diarization", None)
    return {
        "yt_dlp": bool(getattr(sys, "frozen", False) or shutil.which("yt-dlp")),
        "ffmpeg": bool(shutil.which("ffmpeg")),
        "ocr": bool(ocr),
        "ocr_checking": ocr is None,
        "asr": bool(asr),
        "asr_checking": asr is None,
        "ocr_provider": text.name,
        "asr_provider": store.providers.transcript.name,
        "diarization": bool(diarizer and diarizer.available()),
        "diarization_provider": diarizer.name if diarizer else "none",
        "knowledge_base_inbox": store.config.knowledge_base_inbox is not None,
        "supported_sources": supported_sources(),
        "max_upload_mb": store.config.max_upload_mb,
    }


@app.get("/", response_class=HTMLResponse)
async def index():
    return (WEB_DIR / "index.html").read_text(encoding="utf-8")


app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")
