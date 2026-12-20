"""Versioned, deterministic Evidence Pack serialization."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable

from . import media
from .asr import Segment, Transcript
from .config import Settings, settings
from .fetch import Media
from .media import Frame
from .outputs import ALL, selected
from .visual_states import INFORMATION_BOUNDARY_ALGORITHM, PREVIEW_ALGORITHM, BuildGroup, ScrollGroup

SCHEMA_NAME = "clipmind-evidence-pack"
SCHEMA_VERSION = "1.3.0"
SELECTIVE_SCHEMA_VERSION = "1.4.0"
# Every v1 minor has been additive. Older packs remain readable; fields added
# later are never synthesized because that would fabricate source evidence.
READABLE_SCHEMA_VERSIONS = frozenset({"1.0.0", "1.1.0", "1.2.0", SCHEMA_VERSION, SELECTIVE_SCHEMA_VERSION})
PACK_ARTIFACTS = (
    "source.json",
    "job.json",
    "transcript.jsonl",
    "transcript.md",
    "ocr.jsonl",
    "visual_timeline.jsonl",
    "evidence.md",
    "visual_states/all/",
    "visual_states/preview/",
)


class EvidencePackError(RuntimeError):
    pass


def load_complete_pack(dest: Path) -> dict:
    """Return a validated completion manifest or reject a partial pack."""
    manifest_path = dest / "manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise EvidencePackError("missing or invalid manifest.json") from exc
    if not isinstance(manifest, dict) or not isinstance(manifest.get("schema"), dict):
        raise EvidencePackError("missing or invalid manifest schema")
    schema = manifest["schema"]
    if (
        schema.get("name") != SCHEMA_NAME
        or not isinstance(schema.get("version"), str)
        or schema["version"] not in READABLE_SCHEMA_VERSIONS
        or manifest.get("status") != "complete"
    ):
        raise EvidencePackError("unsupported or incomplete Evidence Pack")
    if schema["version"] == SELECTIVE_SCHEMA_VERSION:
        config = manifest.get("configuration")
        outputs = config.get("outputs") if isinstance(config, dict) else None
        status = manifest.get("completeness")
        try:
            wanted = selected(outputs)
        except ValueError as exc:
            raise EvidencePackError("invalid output selection") from exc
        if not isinstance(status, dict) or outputs != list(wanted) or wanted == ALL:
            raise EvidencePackError("missing or invalid output selection")
        for key in ("transcript", "word_timing", "speaker_diarization", "ocr"):
            skip = ("ocr" if key == "ocr" else "speech") not in wanted
            if key not in status or (status[key] == "skipped") != skip:
                raise EvidencePackError("inconsistent output selection")
        visual = status.get("visual_states")
        allowed = ("complete", "complete_with_warnings") if "ocr" in wanted else (
            ("compact", "skipped") if "frames" in wanted else ("skipped",)
        )
        if visual not in allowed:
            raise EvidencePackError("inconsistent visual selection")
    missing = [artifact for artifact in PACK_ARTIFACTS if not (dest / artifact).exists()]
    if missing:
        raise EvidencePackError(f"Evidence Pack is missing: {', '.join(missing)}")
    return manifest


def _timestamp(seconds: float) -> str:
    milliseconds = max(round(seconds * 1000), 0)
    hours, remainder = divmod(milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    whole_seconds, milliseconds = divmod(remainder, 1000)
    if hours:
        return f"{hours:02d}:{minutes:02d}:{whole_seconds:02d}.{milliseconds:03d}"
    return f"{minutes:02d}:{whole_seconds:02d}.{milliseconds:03d}"


def _write_json(path: Path, value: object) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _write_jsonl(path: Path, records: Iterable[dict]) -> None:
    path.write_text(
        "".join(
            json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n"
            for record in records
        ),
        encoding="utf-8",
    )


def _transcript_records(transcript: Transcript) -> list[dict]:
    records = []
    for position, segment in enumerate(transcript.segments, start=1):
        record = {
            "id": f"transcript-{position:05d}",
            "start": segment.start,
            "end": segment.end,
            "text": segment.text,
        }
        if segment.words:
            record["words"] = [
                {
                    "start": word.start,
                    "end": word.end,
                    "text": word.text,
                    **(
                        {"probability": round(word.probability, 6)}
                        if word.probability is not None
                        else {}
                    ),
                }
                for word in segment.words
            ]
        if segment.speaker:
            record["speaker"] = segment.speaker
        records.append(record)
    return records


def _ocr_records(frames: list[Frame]) -> list[dict]:
    records = []
    for position, frame in enumerate(frames, start=1):
        record = {
            "id": f"ocr-{position:05d}",
            "visual_state_ref": f"visual-{position:05d}",
            "timestamp": frame.timestamp,
            "lines": list(frame.lines),
            "text": frame.text,
        }
        if frame.ocr_layout:
            record["layout"] = list(frame.ocr_layout)
        if frame.ocr_warning:
            record["error"] = frame.ocr_warning
        records.append(record)
    return records


def _overlapping_transcript_refs(
    segments: list[Segment],
    records: list[dict],
    start: float,
    end: float,
) -> list[str]:
    return [
        record["id"]
        for segment, record in zip(segments, records)
        if segment.end > start and segment.start < end
    ]


def _timeline_records(
    frames: list[Frame],
    preview: list[Frame],
    transcript: Transcript,
    transcript_records: list[dict],
    duration: float,
    dest: Path,
) -> list[dict]:
    preview_by_index = {frame.index: frame for frame in preview}
    records = []
    for position, frame in enumerate(frames, start=1):
        end = (
            frames[position].timestamp
            if position < len(frames)
            else max(duration, frame.timestamp)
        )
        preview_frame = preview_by_index.get(frame.index)
        record = {
            "id": f"visual-{position:05d}",
            "start": frame.timestamp,
            "source_timestamp": frame.source_timestamp,
            "end": end,
            "file": frame.path.relative_to(dest).as_posix(),
            "ocr_ref": f"ocr-{position:05d}",
            "transcript_refs": _overlapping_transcript_refs(
                transcript.segments,
                transcript_records,
                frame.timestamp,
                end,
            ),
            "in_preview": preview_frame is not None,
            "ocr_char_count": frame.ocr_char_count,
            "transcript_novelty_char_count": frame.transcript_novelty,
            "transcript_overlap_ratio": frame.transcript_overlap,
            "observed_sample_count": frame.observed_sample_count,
            "stable_duration_seconds": round(frame.stable_duration, 3),
            "content_hint": frame.content_hint,
            "change_kind": frame.change_kind,
            "change_reason": frame.change_reason,
        }
        if frame.information_boundary is not None:
            record["information_boundary"] = frame.information_boundary
        if preview_frame is not None:
            record["preview_file"] = preview_frame.path.relative_to(dest).as_posix()
        if frame.build_group_id:
            record.update(
                {
                    "build_group_id": frame.build_group_id,
                    "build_position": frame.build_position,
                    "build_size": frame.build_size,
                }
            )
        if frame.scroll_group_id:
            record.update(
                {
                    "scroll_group_id": frame.scroll_group_id,
                    "scroll_position": frame.scroll_position,
                    "scroll_size": frame.scroll_size,
                }
            )
        if frame.scene_id:
            record.update(
                {
                    "scene_id": frame.scene_id,
                    "scene_boundary": frame.scene_boundary,
                    "scene_change_score": frame.scene_change_score,
                }
            )
            if frame.scene_boundary_reason:
                record["scene_boundary_reason"] = frame.scene_boundary_reason
        if frame.dedupe_warning:
            record["dedupe_warning"] = frame.dedupe_warning
        records.append(record)
    return records


def _transcript_markdown(item: Media, transcript: Transcript) -> str:
    lines = [f"# Transcript — {item.title}", ""]
    if transcript.error:
        lines.extend([f"> Transcript unavailable or incomplete: {transcript.error}", ""])
    if transcript.segments:
        lines.extend(
            f"**{_timestamp(segment.start)}–{_timestamp(segment.end)}** "
            f"{f'[{segment.speaker}] ' if segment.speaker else ''}{segment.text}"
            for segment in transcript.segments
        )
    else:
        lines.append("_No transcript segments._")
    return "\n".join(lines) + "\n"


def evidence_markdown(
    item: Media,
    frames: list[Frame],
    transcript: Transcript,
    dest: Path,
    *,
    outputs: tuple[str, ...] = ALL,
) -> str:
    version = SCHEMA_VERSION if outputs == ALL else SELECTIVE_SCHEMA_VERSION
    lines = [
        f"# Evidence — {item.title}",
        "",
        f"- Source: {item.webpage_url or '-'}",
        f"- Uploader: {item.uploader or '-'}",
        f"- Duration: {_timestamp(item.duration)}",
        f"- Schema: `{SCHEMA_NAME}@{version}`",
        *([f"- Requested outputs: {', '.join(outputs)}"] if outputs != ALL else []),
        "",
        "> This view preserves source evidence in time order. It does not decide what is important.",
        "",
    ]
    events = [
        (frame.timestamp, 0, position, "visual", frame)
        for position, frame in enumerate(frames)
    ] + [
        (segment.start, 1, position, "transcript", segment)
        for position, segment in enumerate(transcript.segments)
    ]
    for _time, _kind_order, _position, kind, value in sorted(events):
        if kind == "visual":
            frame = value
            lines.extend(
                [
                    f"## {_timestamp(frame.timestamp)} — Visual state",
                    "",
                    f"![Visual state]({frame.path.relative_to(dest).as_posix()})",
                    "",
                ]
            )
            if frame.build_group_id:
                lines.extend(
                    [
                        f"Build: `{frame.build_group_id}` "
                        f"({frame.build_position + 1}/{frame.build_size})",
                        "",
                    ]
                )
            if frame.content_hint != "visual":
                lines.extend([f"Content hint: `{frame.content_hint}`", ""])
            if frame.lines:
                lines.extend(["### OCR", "", "```text", *frame.lines, "```", ""])
            elif frame.ocr_warning:
                lines.extend([f"> OCR unavailable: {frame.ocr_warning}", ""])
        else:
            segment = value
            lines.extend(
                [
                    f"## {_timestamp(segment.start)}–{_timestamp(segment.end)} — Transcript",
                    "",
                    segment.text,
                    "",
                ]
            )
    if not events:
        lines.extend(["_No visual or speech evidence was extracted._", ""])
    return "\n".join(lines)


def write_pack(
    dest: Path,
    item: Media,
    transcript: Transcript,
    visual_states: list[Frame],
    visual_preview: list[Frame],
    build_groups: list[BuildGroup],
    *,
    candidate_frame_count: int,
    scroll_groups: list[ScrollGroup] | None = None,
    ocr_error: str | None = None,
    timings: dict[str, float] | None = None,
    config: Settings = settings,
    preflight_result: dict | None = None,
    preview_algorithm: str = PREVIEW_ALGORITHM,
    boundary_algorithm: str = INFORMATION_BOUNDARY_ALGORITHM,
    outputs: tuple[str, ...] = ALL,
    effective_fps: float | None = None,
) -> dict:
    """Write every canonical artifact, with manifest.json written last."""
    outputs = selected(outputs)
    dest.mkdir(parents=True, exist_ok=True)
    canonical = sorted(
        visual_states, key=lambda frame: (frame.timestamp, frame.index)
    )
    preview = sorted(
        visual_preview, key=lambda frame: (frame.timestamp, frame.index)
    )
    transcript_records = _transcript_records(transcript)
    ocr_records = _ocr_records(canonical) if "ocr" in outputs else []
    timeline_records = _timeline_records(
        canonical,
        preview,
        transcript,
        transcript_records,
        item.duration,
        dest,
    )

    source = {
        "platform": item.platform,
        "source_id": item.source_id,
        "url": item.webpage_url,
        "title": item.title,
        "uploader": item.uploader,
        "duration": item.duration,
        "acquisition_strategy": item.info.get("_clipmind_strategy"),
        "source_adapter": item.info.get("_clipmind_source_adapter"),
    }
    _write_json(dest / "source.json", source)
    if "ocr" not in outputs:
        for record in timeline_records:
            record["ocr_ref"] = None
    _write_jsonl(dest / "transcript.jsonl", transcript_records)
    (dest / "transcript.md").write_text(
        _transcript_markdown(item, transcript), encoding="utf-8"
    )
    _write_jsonl(dest / "ocr.jsonl", ocr_records)
    _write_jsonl(dest / "visual_timeline.jsonl", timeline_records)
    (dest / "evidence.md").write_text(
        evidence_markdown(item, canonical, transcript, dest, outputs=outputs), encoding="utf-8"
    )

    ocr_failures = sum(frame.ocr_warning is not None for frame in canonical)
    manifest = {
        "schema": {"name": SCHEMA_NAME, "version": SCHEMA_VERSION},
        "source": {"platform": item.platform, "id": item.source_id},
        "status": "complete",
        "artifacts": list(PACK_ARTIFACTS),
        "counts": {
            "candidate_frames": candidate_frame_count,
            "canonical_visual_states": len(canonical),
            "preview_visual_states": len(preview),
            "progressive_build_groups": len(build_groups),
            "scroll_groups": len(scroll_groups or []),
            "scenes": len({frame.scene_id for frame in canonical if frame.scene_id}),
            "transcript_segments": len(transcript_records),
            "ocr_records": len(ocr_records),
        },
        "completeness": {
            "transcript": "unavailable" if transcript.error else "complete",
            "word_timing": "complete" if transcript.has_word_timing else "unavailable",
            "speaker_diarization": "complete" if transcript.has_speakers else "unavailable",
            "ocr": (
                "unavailable"
                if canonical and ocr_failures == len(canonical)
                else "partial"
                if ocr_failures or ocr_error
                else "complete"
            ),
            "visual_states": (
                "complete_with_warnings"
                if any(frame.dedupe_warning for frame in canonical)
                else "complete"
            ),
        },
        "diagnostics": {
            "asr_error": transcript.error,
            "diarization_error": transcript.diarization_error,
            "ocr_error": ocr_error,
            "ocr_failure_count": ocr_failures,
            "dedupe_failure_count": sum(
                frame.dedupe_warning is not None for frame in canonical
            ),
        },
        "timings": dict(sorted((timings or {}).items())),
        "configuration": {
            "sample_fps": config.sample_fps if effective_fps is None else effective_fps,
            "change_detection_width": config.sample_width,
            "evidence_width": config.evidence_width,
            "dedupe_threshold": config.dedupe_threshold,
            "dedupe_algorithm": media.DEDUPE_ALGORITHM,
            "information_boundary_algorithm": boundary_algorithm,
            "asr_guards": {
                "vad_filter": config.asr_vad_filter,
                "hallucination_silence_threshold": config.asr_hallucination_silence_threshold,
            },
            "preview_algorithm": preview_algorithm,
            "preflight": preflight_result,
        },
    }
    if outputs != ALL:
        manifest["schema"]["version"] = SELECTIVE_SCHEMA_VERSION
        manifest["configuration"]["outputs"] = list(outputs)
        status = manifest["completeness"]
        if "speech" not in outputs:
            status.update(transcript="skipped", word_timing="skipped", speaker_diarization="skipped")
        if "ocr" not in outputs:
            status.update(ocr="skipped", visual_states="compact" if canonical else "skipped")
            manifest["configuration"]["information_boundary_algorithm"] = "skipped"
    _write_json(dest / "manifest.json", manifest)
    return manifest
