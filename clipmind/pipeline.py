"""Run acquisition, speech recognition, and visual analysis for one video.

Speech and vision run concurrently before the Evidence Pack is written.
"""
from __future__ import annotations

import asyncio
import shutil
import time
from dataclasses import dataclass, field, replace
from functools import partial
from pathlib import Path
from urllib.parse import quote

from . import acquisition, evidence, media, preflight, render, screen_rank, visual_content, visual_states
from .config import Settings, settings
from .fetch import fetch
from .asr import Transcript
from . import outputs
from .providers import ProviderBundle, default_providers

# (label, share of the bar) - fetch and the two analysis legs dominate.
STAGES = (
    ("fetching", 0.20),
    ("sampling", 0.12),
    ("analysing", 0.55),
    ("writing", 0.13),
)
TEMPORARY_FRAME_DIRECTORIES = ("samples", "evidence_samples", "native_onsets")


def _apply_uploaded_filename(item, options: dict) -> None:
    """Replace randomized upload storage names with safe user-facing provenance."""
    uploaded = Path(str(options.get("uploaded_filename") or "")).name
    if not uploaded:
        return
    title = Path(uploaded).stem.strip()
    if title:
        item.info["title"] = title
    item.info["webpage_url"] = f"local:///{quote(uploaded)}"


@dataclass
class Pools:
    """Separate limits per resource so one heavy stage cannot starve the rest."""
    fetch: asyncio.Semaphore = field(
        default_factory=lambda: asyncio.Semaphore(settings.max_fetch))
    asr: asyncio.Semaphore = field(
        default_factory=lambda: asyncio.Semaphore(settings.max_asr))
    ocr: asyncio.Semaphore = field(
        default_factory=lambda: asyncio.Semaphore(settings.max_ocr))

    @classmethod
    def from_settings(cls, config: Settings) -> Pools:
        return cls(
            fetch=asyncio.Semaphore(config.max_fetch),
            asr=asyncio.Semaphore(config.max_asr),
            ocr=asyncio.Semaphore(config.max_ocr),
        )


def cleanup_temporary(workdir: Path, keep_source: bool = False) -> None:
    """Remove pipeline-owned temporary files without touching final artifacts.

    This is the single cleanup contract. Completion, failure, cancellation and
    restart recovery all arrive here, and only the first three still hold the
    ``MediaAsset``, so what acquisition owns is read back from disk rather than
    from the caller.
    """
    for name in TEMPORARY_FRAME_DIRECTORIES:
        shutil.rmtree(workdir / name, ignore_errors=True)
    if keep_source:
        return
    acquisition.purge(workdir)
    # Job directories written before acquisition owned its own directory still
    # hold media at the top level, next to the Evidence Pack's ``source.json``.
    for path in [workdir / "audio.wav", *workdir.glob("source.*")]:
        if path.name == "source.json":
            continue
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass


async def _frame_work(function, *args, **kwargs):
    """Keep long image scans off the server loop and join before file cleanup."""
    loop = asyncio.get_running_loop()
    work = loop.run_in_executor(None, partial(function, *args, **kwargs))
    try:
        return await asyncio.shield(work)
    except asyncio.CancelledError:
        # A cancelled await cannot stop the native reader. Keep its input files
        # alive even if a second cancellation arrives during shutdown.
        while not work.done():
            try:
                await asyncio.wait({work})
            except asyncio.CancelledError:
                continue
        if not work.cancelled():
            work.exception()
        raise


def _select_preview(canonical, spoken, include_frames):
    # These measurements never decide which source images are retained.
    visual_states.annotate_transcript_alignment(canonical, spoken)
    visual_states.annotate_structure(canonical, spoken_intervals=spoken)
    visual_states.annotate_change_kinds(canonical)
    return visual_content.select_content_frames(canonical, spoken_intervals=spoken) if include_frames else []


async def process(
    url: str,
    workdir: Path,
    pools: Pools,
    report,
    *,
    config: Settings | None = None,
    providers: ProviderBundle | None = None,
    options: dict | None = None,
) -> dict:
    """Run one video end to end. ``report(stage, progress, note)`` drives the UI."""
    config = config or settings
    workdir.mkdir(parents=True, exist_ok=True)
    base = 0.0
    completed = False
    timings: dict[str, float] = {}
    providers = providers or default_providers(config)
    options = dict(options or {})
    wanted = outputs.selected(options.get("outputs"))
    read_text = "ocr" in wanted
    sample = read_text or "frames" in wanted
    compact = sample and not read_text

    try:
        report("fetching", base, "resolving link")
        stage_started = time.perf_counter()
        acquisition_config = config
        if not sample and config.fetch_format == Settings.fetch_format:
            # Prefer an audio stream. Direct video URLs may only offer a muxed file.
            acquisition_config = replace(config, fetch_format="ba/b")
        async with pools.fetch:
            item = await fetch(
                url, workdir,
                on_note=lambda n: report("fetching", base, n),
                config=acquisition_config,
            )
        _apply_uploaded_filename(item, options)
        timings["acquisition_seconds"] = round(time.perf_counter() - stage_started, 3)
        base += STAGES[0][1]
        report("sampling", base, item.title)

        stage_started = time.perf_counter()
        fps = config.sample_fps
        if compact:
            fps = outputs.quick_sample_fps(item.duration, fps)
        candidates = await media.sample_frames(
            item.video_path,
            workdir / "samples",
            fps=fps,
            width=config.sample_width,
        ) if sample else []
        source_samples = [(frame.timestamp, frame.path) for frame in candidates]
        unique = []
        if candidates:
            async with pools.ocr:
                unique = await _frame_work(media.dedupe, candidates, threshold=config.dedupe_threshold)
        if compact:
            unique = outputs.compact_frames(unique, outputs.quick_frame_limit(item.duration))
        estimate = preflight.estimate(
            item.duration,
            candidates,
            unique,
            config,
            forced=bool(options.get("force")),
            asr_provider=providers.transcript.name if "speech" in wanted else "skipped",
            ocr_provider=providers.text.name if read_text else "skipped",
        )
        preflight.write(workdir, estimate)
        report(
            "preflight",
            base,
            f"preflight: ~{estimate.estimated_canonical_states} states, "
            f"~{estimate.estimated_ocr_seconds:g}s OCR, "
            f"~{estimate.estimated_pack_mb:g} MB. {estimate.time_message()}",
        )
        if not estimate.within_budget and not estimate.forced:
            raise preflight.CostLimitExceeded(estimate)

        native_onsets = workdir / "native_onsets"
        try:
            if read_text:
                await media.refine_native_onsets(item.video_path, source_samples, unique, native_onsets)
        finally:
            shutil.rmtree(native_onsets, ignore_errors=True)
        audio_path = (await media.extract_audio(item.video_path, workdir / "audio.wav")
                      if "speech" in wanted else None)
        evidence_candidates = await media.sample_frames(
            item.video_path,
            workdir / "evidence_samples",
            fps=config.sample_fps,
            width=config.evidence_width,
        ) if read_text else []
        canonical = visual_states.retain_all(
            unique,
            workdir / "visual_states" / "all",
            evidence_sources={
                frame.index: frame.path for frame in evidence_candidates
            },
        )
        timings["sampling_seconds"] = round(time.perf_counter() - stage_started, 3)
        dedupe_failure_count = sum(
            frame.dedupe_warning is not None for frame in canonical
        )
        base += STAGES[1][1]
        diagnostic = (
            f", {dedupe_failure_count} dedupe warning(s)"
            if dedupe_failure_count else ""
        )
        report(
            "analysing",
            base,
            f"{len(candidates)} frames -> {len(canonical)} canonical states{diagnostic}",
        )

        async def speech():
            if "speech" not in wanted:
                return Transcript([], engine="skipped"), 0.0
            async with pools.asr:
                report("analysing", base + 0.05, "transcribing speech")
                started = time.perf_counter()
                value = await providers.transcript.transcribe(audio_path)
                diarizer = getattr(providers, "diarization", None)
                if diarizer is not None and diarizer.available():
                    value = await diarizer.assign(audio_path, value)
                return value, round(time.perf_counter() - started, 3)

        async def vision():
            if not read_text:
                return [], [], None, 0.0
            started = time.perf_counter()
            problem = await visual_states.annotate(
                canonical, pools.ocr, providers.text
            )
            ocr_seconds = round(time.perf_counter() - started, 3)
            report("analysing", base + 0.05, problem or "reading on-screen text")
            build_groups = visual_states.group_progressive_builds(canonical)
            scroll_groups = visual_states.group_scroll_sequences(canonical)
            return build_groups, scroll_groups, problem, ocr_seconds

        (transcript, asr_seconds), (
            build_groups,
            scroll_groups,
            ocr_error,
            ocr_seconds,
        ) = await asyncio.gather(speech(), vision())
        stage_started = time.perf_counter()
        spoken = tuple(
            (segment.start, segment.end, segment.text)
            for segment in transcript.segments
        )
        selected = canonical if compact else []
        if read_text:
            report("analysing", base + STAGES[2][1] * 0.8, "Organizing screen changes")
            async with pools.ocr:
                selected = await _frame_work(_select_preview, canonical, spoken, "frames" in wanted)
        preview_dir = workdir / "visual_states" / "preview"
        if compact:
            preview_dir.mkdir(parents=True, exist_ok=True)
            preview = selected  # The same JPEG can serve both roles.
        else:
            preview = visual_states.materialize_preview(selected, preview_dir)
        preview_seconds = round(time.perf_counter() - stage_started, 3)
        rank_started = time.perf_counter()
        ranked = False
        if read_text:
            async with pools.ocr:
                ranked = await _frame_work(
                    screen_rank.annotate_information_boundaries, canonical, item.duration,
                )
        timings.update(
            boundary_rank_seconds=round(time.perf_counter()-rank_started,3),
            asr_seconds=asr_seconds,
            ocr_seconds=ocr_seconds,
            preview_seconds=preview_seconds,
        )
        evidence_manifest = evidence.write_pack(
            workdir,
            item,
            transcript,
            canonical,
            preview,
            build_groups,
            candidate_frame_count=len(candidates),
            scroll_groups=scroll_groups,
            ocr_error=ocr_error,
            timings=timings,
            config=config,
            preflight_result=estimate.public(),
            outputs=wanted,
            effective_fps=fps if sample else 0,
            preview_algorithm=(outputs.QUICK_ALGORITHM if compact else visual_content.CONTENT_ALGORITHM)
                              if "frames" in wanted else "skipped",
            boundary_algorithm=(screen_rank.ALGORITHM if ranked
                                else visual_states.INFORMATION_BOUNDARY_ALGORITHM),
        )
        base += STAGES[2][1]
        report("writing", base, f"{len(preview)} preview states, "
               f"{len(transcript.segments)} speech segments")

        try:
            metadata = render.write_all(
                workdir,
                item,
                transcript,
                ocr_error=ocr_error,
                visual_states=canonical,
                visual_preview=preview,
                build_groups=build_groups,
                candidate_frame_count=len(candidates),
                evidence_manifest=evidence_manifest,
                stage_timings=timings,
                preflight_result=estimate.public(),
            )
        except Exception as exc:  # noqa: BLE001 - legacy output is non-canonical
            metadata = render.build_metadata(
                workdir,
                item,
                transcript,
                ocr_error=ocr_error,
                visual_states=canonical,
                visual_preview=preview,
                build_groups=build_groups,
                candidate_frame_count=len(candidates),
                evidence_manifest=evidence_manifest,
                stage_timings=timings,
                preflight_result=estimate.public(),
            )
            metadata["compatibility_error"] = f"{type(exc).__name__}: {exc}"
        report("done", 1.0, "complete")
        completed = True
        return metadata
    finally:
        try:
            cleanup_temporary(
                workdir,
                keep_source=completed and config.keep_source_video and not options.get("temporary_upload"),
            )
        except Exception:  # noqa: BLE001 - cleanup must not replace the root error
            pass
