"""In-process job registry: bounded concurrency plus a broadcast for live UI."""
from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from contextlib import contextmanager, nullcontext, suppress
from dataclasses import asdict, dataclass, field, fields, replace
from pathlib import Path

from . import acquisition, evidence
from .config import OUT_DIR, Settings, settings
from .links import cache_identity, source_id_from_url
from .index import EvidenceIndex
from .outputs import QUICK_ALGORITHM, selected
from .pipeline import Pools, cleanup_temporary, process
from .providers import ProviderBundle, default_providers
from .sources.identity import allows_source_reuse
from .storage import JobStorage


STATUSES = {"queued", "running", "done", "error", "interrupted"}
logger = logging.getLogger(__name__)
logger.addHandler(logging.NullHandler())


@dataclass
class Job:
    id: str
    url: str
    title: str
    status: str = "queued"       # queued | running | done | error | interrupted
    stage: str = "queued"
    progress: float = 0.0
    note: str = ""
    error: str | None = None
    error_code: str | None = None
    error_action: str | None = None
    error_details: dict | None = None
    options: dict = field(default_factory=dict)
    result: dict | None = None
    created_at: float = field(default_factory=time.time)
    started_at: float | None = None
    finished_at: float | None = None
    processing_estimate: dict | None = None

    @property
    def elapsed(self) -> float:
        if self.started_at is None:
            return 0.0
        return (self.finished_at or time.time()) - self.started_at

    def public(self, *, summary: bool = False) -> dict:
        if summary and self.result:
            # The browser only needs the cover until a reader opens this job.
            # Project first so asdict never deep-copies thousands of OCR rows.
            modern = isinstance(self.result.get("visual_preview"), list)
            previews = (self.result.get("visual_preview") if modern else self.result.get("keyframes")) or []
            frames = previews or self.result.get("visual_states") or []
            cover = frames[len(frames) // 2] if isinstance(frames, list) and frames else {}
            brief = {key: self.result.get(key) for key in ("id", "platform", "duration")}
            if brief["platform"] == "web":
                brief["url"] = self.result.get("url")
            brief.update(
                cover=cover.get("file") if isinstance(cover, dict) else None,
                preview_frame_count=len(previews),
                modern_frames=modern,
            )
            data = asdict(replace(self, result=brief))
        else:
            data = asdict(self)
        if self.status == "error" and not self.error_code:
            data.update(
                error="A previous processing attempt failed.",
                error_code="legacy_error",
                error_action="Reprocess the video to get an actionable diagnosis.",
            )
        data["elapsed"] = round(self.elapsed, 1)
        return data

    def record(self) -> dict:
        return asdict(self)

    @classmethod
    def from_record(cls, record: dict) -> Job:
        names = {item.name for item in fields(cls)}
        return cls(**{name: value for name, value in record.items() if name in names})


class JobStore:
    def __init__(
        self,
        out_dir: Path | None = None,
        *,
        config: Settings | None = None,
        providers: ProviderBundle | None = None,
    ) -> None:
        self.config = config or settings
        self.providers = providers or default_providers(self.config)
        self.jobs: dict[str, Job] = {}
        self.storage = JobStorage(out_dir if out_dir is not None else OUT_DIR)
        self.index = EvidenceIndex(self.storage.root / ".evidence-index.sqlite3")
        self.pools = Pools.from_settings(self.config)
        self._slots = asyncio.Semaphore(self.config.max_videos)
        self._serial = asyncio.Semaphore(1)
        self._subscribers: set[asyncio.Queue] = set()
        self._summary_queues: set[asyncio.Queue] = set()
        self._tasks: set[asyncio.Task] = set()
        self._started = False
        for record in self.storage.load():
            try:
                job = Job.from_record(record)
            except (TypeError, ValueError):
                continue
            if job.status in STATUSES:
                self.jobs[job.id] = job

    # --- pub/sub ----------------------------------------------------------
    def subscribe(self, *, summary: bool = False) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=256)
        self._subscribers.add(queue)
        if summary:
            self._summary_queues.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue) -> None:
        self._subscribers.discard(queue)
        self._summary_queues.discard(queue)

    async def pending_events(self, queue: asyncio.Queue, pending: set[str]):
        """CLI and SDK consumers remove IDs as they handle terminal status."""
        while pending:
            event = await queue.get()
            if event.get("type") == "resync":
                # A batch can fill a bounded queue before the consumer runs.
                for job_id in sorted(pending):
                    yield self.jobs[job_id].public()
            elif event.get("id") in pending:
                yield event

    def _publish(self, job: Job) -> None:
        payloads = {}
        for queue in list(self._subscribers):
            summary = queue in self._summary_queues
            if summary not in payloads:
                payloads[summary] = job.public(summary=summary)
            try:
                queue.put_nowait(payloads[summary])
            except asyncio.QueueFull:
                # A stalled listener must not block the pipeline.
                while True:
                    try:
                        queue.get_nowait()
                    except asyncio.QueueEmpty:
                        break
                queue.put_nowait({"type": "resync"})

    # --- lifecycle --------------------------------------------------------
    def start(self) -> None:
        """Apply restart recovery once the application event loop is running."""
        if self._started:
            return
        self._started = True
        for job in list(self.jobs.values()):
            if job.status == "queued":
                self._schedule(job)
                continue
            if job.status == "running":
                cleanup_temporary(self.workdir(job.id), keep_source=False)
                job.status = job.stage = "interrupted"
                job.note = "interrupted by application restart"
                job.error = job.error or "processing was interrupted by application restart"
                job.finished_at = time.time()
                self._persist(job)
                self._publish(job)
                continue
            if job.status == "done":
                self._sync_index(job)
            # Reaching a terminal state is not evidence the media is gone. A
            # cleanup that could not finish is retried on every start until it
            # does, without reprocessing the job or changing what it ended as.
            if acquisition.cleanup_pending(self.workdir(job.id)):
                cleanup_temporary(self.workdir(job.id), keep_source=False)

    def submit(self, url: str, title: str, *, options: dict | None = None) -> Job:
        job = Job(
            id=uuid.uuid4().hex[:12],
            url=url,
            title=title or url,
            options=dict(options or {}),
        )
        self._enqueue(job)
        return job

    def _enqueue(self, job: Job) -> None:
        self._persist(job)
        self.jobs[job.id] = job
        self._schedule(job)
        self._publish(job)

    @contextmanager
    def upload(self, filename: str, *, temporary: bool, options: dict):
        """Queue only a completed stream. Recovery discards interrupted transfers."""
        job_id = uuid.uuid4().hex[:12]
        suffix = Path(filename).suffix.casefold()
        workdir = self.workdir(job_id)
        if temporary:
            workdir.mkdir(parents=True, exist_ok=False)
            root = acquisition.open_workspace(workdir, strategy="temporary upload")
            destination = root / f"source{suffix}"
            options = {**options, "temporary_upload": True}
        else:
            root = self.storage.root / ".uploads"
            root.mkdir(parents=True, exist_ok=True)
            destination = root / f"{uuid.uuid4().hex}{suffix}"

        job = Job(id=job_id, url=str(destination), title=Path(filename).stem,
                  options={**options, "uploaded_filename": filename})
        created = False
        try:
            if temporary:
                # The durable state precedes any bytes, but a half-uploaded file
                # is never eligible for scheduling or displayed as queued.
                job.status, job.stage = "running", "uploading"
                self._persist(job)
            with destination.open("xb") as stream:
                created = True
                yield job, stream
            job.status = job.stage = "queued"
            self._enqueue(job)
        except BaseException:
            if job_id not in self.jobs:
                if temporary:
                    if acquisition.purge(workdir):
                        (workdir / "job.json").unlink(missing_ok=True)
                        with suppress(OSError):
                            workdir.rmdir()
                elif created:
                    destination.unlink(missing_ok=True)
            raise

    def reusable(self, url: str, *, outputs=None) -> Job | None:
        """Find the newest complete Evidence Pack for the same known source."""
        key = cache_identity(url)
        source_id = source_id_from_url(url)
        candidates = sorted(
            (job for job in self.jobs.values() if job.status == "done"),
            key=lambda job: job.finished_at or 0,
            reverse=True,
        )
        wanted = selected(outputs)
        for job in candidates:
            if selected(job.options.get("outputs")) != wanted:
                continue
            media_id = str((job.result or {}).get("id") or "")
            try:
                stored = cache_identity(job.url)
            except ValueError:
                continue
            if key[1] != stored[1]:
                continue
            same_url = stored == key
            if not allows_source_reuse(url, job.url, media_id, same_canonical=same_url):
                continue
            same_source = bool(
                source_id
                and media_id == source_id
            )
            if not same_url and not same_source:
                continue
            try:
                manifest = evidence.load_complete_pack(self.workdir(job.id))
                config = manifest.get("configuration", {})
                if not isinstance(config, dict) or "compact" in config:
                    continue
                if "outputs" in config and selected(config["outputs"]) != wanted:
                    continue
                if ("frames" in wanted and "ocr" not in wanted
                        and config.get("preview_algorithm") != QUICK_ALGORITHM):
                    continue
            except (evidence.EvidencePackError, ValueError):
                continue
            return job
        return None

    def remove(self, job_id: str) -> None:
        """Remove a terminal job from the library, retaining its recoverable files."""
        job = self.jobs.get(job_id)
        if job is None:
            raise KeyError(job_id)
        if job.status not in {"done", "error", "interrupted"}:
            raise ValueError("Running or queued tasks cannot be removed. Wait for them to finish.")
        # Remove derived rows first: a crash before the rename is repaired by
        # normal startup indexing; a crash after it cannot resurrect the pack.
        self.index.remove(job_id)
        try:
            self.storage.move_to_trash(job_id)
        except (OSError, ValueError):
            if job.status == "done":
                self._sync_index(job)
            raise
        del self.jobs[job_id]
        for queue in list(self._subscribers):
            while True:
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    break
            queue.put_nowait({"type": "resync"})

    def _schedule(self, job: Job) -> None:
        task = asyncio.create_task(self._run(job))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _run(self, job: Job) -> None:
        # Waiting serial jobs must not reserve normal capacity.
        sequence = self._serial if job.options.get("serial") else nullcontext()
        async with sequence, self._slots:
            job.status = "running"
            job.started_at = time.time()
            job.finished_at = None
            self._persist(job)
            self._publish(job)

            def report(stage: str, progress: float, note: str = "") -> None:
                job.stage = stage
                job.progress = max(job.progress, min(float(progress), 1.0))
                job.note = note
                if stage == "preflight":
                    try:
                        value = json.loads((self.workdir(job.id) / "preflight.json").read_text(encoding="utf-8"))
                        if isinstance(value, dict):
                            job.processing_estimate = value
                    except (OSError, ValueError):
                        logger.warning("Could not read a job's processing-time estimate")
                # pipeline reports the resolved title as the 'sampling' note
                if stage == "sampling" and note:
                    job.title = note
                self._persist(job)
                self._publish(job)

            try:
                job.result = await process(
                    job.url,
                    self.workdir(job.id),
                    self.pools,
                    report,
                    config=self.config,
                    providers=self.providers,
                    options=job.options,
                )
                job.title = job.result.get("title") or job.title
                job.status, job.stage, job.progress = "done", "done", 1.0
                self._sync_index(job)
            except asyncio.CancelledError:
                # Leave the durable state as running; restart recovery owns the
                # transition to interrupted and must not accidentally requeue it.
                raise
            except Exception as exc:  # noqa: BLE001
                logger.exception("Job %s failed", job.id)
                job.status, job.stage = "error", "error"
                job.error = getattr(exc, "user_message", "Processing failed.")
                job.error_code = getattr(exc, "code", "processing_failed")
                job.error_action = getattr(
                    exc,
                    "action",
                    "Check the local server log, then retry.",
                )
                job.error_details = getattr(exc, "details", None)
            job.finished_at = time.time()
            self._persist(job)
            self._publish(job)

    async def close(self) -> None:
        tasks = list(self._tasks)
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    def _persist(self, job: Job) -> None:
        self.storage.save(job.id, job.record())

    def listing(self, *, summary: bool = False) -> list[dict]:
        return [j.public(summary=summary) for j in sorted(
            self.jobs.values(), key=lambda j: j.created_at, reverse=True)]

    def workdir(self, job_id: str) -> Path:
        return self.storage.workdir(job_id)

    def search(self, query: str, *, limit: int = 20) -> list[dict]:
        eligible = self.index.sync_many(
            (j.id, self.workdir(j.id)) for j in self.jobs.values() if j.status == "done"
        )
        return self.index.search(query, limit=limit, eligible_ids=eligible)

    def _sync_index(self, job: Job) -> None:
        try:
            self.index.sync(job.id, self.workdir(job.id))
        except Exception:  # noqa: BLE001 - search is a rebuildable derived view
            logger.exception("Could not update the search index for job %s", job.id)
