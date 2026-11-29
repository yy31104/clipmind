"""Retain canonical visual states and derive a compact, uncapped preview."""
from __future__ import annotations

import asyncio
import difflib
import re
import shutil
import statistics
import unicodedata
from collections import Counter
from dataclasses import dataclass, replace
from functools import cache
from pathlib import Path
from typing import Iterable

import numpy as np
from PIL import Image

from . import media, ocr, screen_faces, screen_motion, screen_projection, screen_viewport
from .media import Frame
from .providers import TextRecognizer

PREVIEW_ALGORITHM = "adaptive-scene-text-v2"
INFORMATION_BOUNDARY_ALGORITHM = "anchored-display-v5"
SIDE_DETAIL_REASON = "Visible detail appeared on a separate surface."
NO_READABLE_TEXT_REASON = "No new readable text; image-only change remains unresolved."
NOVEL_MIN_CHARACTERS = 5
NOVEL_MIN_SHARE = 0.04
RETURN_MAX_CHANGED_SHARE = 0.012
TRANSITION_MAX_SECONDS = 0.6
MISREAD_SIMILARITY = 0.6
TRANSIENT_WINDOW_SECONDS = 6.0
TRANSIENT_MAX_CHANGED_SHARE = 0.012
SAME_PAGE_SIMILARITY = 0.8
CHANGE_MIN_CONFIDENCE = 0.5
SAME_TEXT_MAX_CHANGED_SHARE = 0.03


def _confident_lines(frame: Frame) -> tuple[str, ...]:
    """Recognized lines, without low-confidence fragments when confidences exist.

    Camera views and animated diagrams produce short, low-confidence garbage
    that differs from one sample to the next. It stays in the OCR record; it
    only does not count as new screen text here.
    """
    blocks = [block for block in frame.ocr_layout if isinstance(block, dict)]
    if not blocks or not any(isinstance(block.get("confidence"), (int, float)) for block in blocks):
        return tuple(frame.lines)
    def kept(block: dict) -> bool:
        confidence = block.get("confidence")
        if not isinstance(confidence, (int, float)):
            return True
        letters = sum(character.isalnum() for character in str(block.get("text") or ""))
        return confidence >= CHANGE_MIN_CONFIDENCE or (confidence >= 0.3 and letters > 6)

    return tuple(str(block.get("text") or "") for block in blocks if kept(block))


def _screen_lines(frame: Frame, overlays: set[str]) -> tuple[str, ...]:
    return tuple(text for line in _confident_lines(frame)
                 if (text := "".join(unicodedata.normalize("NFKC", line).split()))
                 and text not in overlays
                 and not (len(text) <= 8 and any(value.startswith(text) for value in overlays if len(value) <= 8)))


def _screen_layout(frame: Frame, lines: tuple[str, ...]) -> dict[str, tuple]:
    return {text: tuple(block["bbox"]) for block in frame.ocr_layout
            if (text := "".join(unicodedata.normalize("NFKC", block.get("text", "")).split())) in lines
            and isinstance(block.get("bbox"), (list, tuple)) and len(block["bbox"]) == 4}


def _same_viewport(earlier: Frame, later: Frame, old_layout: dict, layout: dict) -> bool:
    """Confirm unchanged image content under the text's camera transform."""
    common = old_layout.keys() & layout.keys()
    if len(common) < 2:
        return False
    try:
        import cv2
        sx = statistics.median(layout[text][2] / old_layout[text][2] for text in common if old_layout[text][2] > 0)
        sy = statistics.median(layout[text][3] / old_layout[text][3] for text in common if old_layout[text][3] > 0)
        tx = statistics.median(layout[text][0] - sx * old_layout[text][0] for text in common)
        ty = statistics.median(layout[text][1] - sy * old_layout[text][1] for text in common)
        before, after = media._detail_signature(earlier.path), media._detail_signature(later.path)
        transform = np.array([[sx, 0, tx*320], [0, sy, ty*180]], dtype=np.float32)
        aligned = cv2.warpAffine(before.astype(np.float32), transform, (320, 180))
        overlap = cv2.warpAffine(np.ones_like(before, dtype=np.uint8), transform, (320, 180)).astype(bool)
        for x, y, width, height in (*screen_faces.boxes(earlier.path), *screen_faces.boxes(later.path)):
            overlap[max(0, int((y-height)*180)):min(180, int((y+6*height)*180)+1),
                    max(0, int((x-width)*320)):min(320, int((x+2*width)*320)+1)] = False
        return np.count_nonzero(overlap) >= overlap.size * 0.4 and np.mean(np.abs(aligned[overlap]-after[overlap]) > 32) < 0.002
    except (ImportError, OSError, ValueError):
        return False


_STROKE_GLYPHS = frozenset("一二三丨丶")


def _meaningful(token: str) -> bool:
    """Ignore fragments that recognizers produce from lines, dots and noise."""
    if token in _STROKE_GLYPHS:
        return False
    return len(token) >= 3 or token.isdigit() or "\u3400" <= token[0] <= "\u9fff"


def _text_novelty(anchor: tuple[str, ...], lines: tuple[str, ...]) -> tuple[int, int, int]:
    """Characters in tokens added and removed relative to the anchor.

    Tokens are Latin words and single CJK ideographs, compared as multisets.
    Order is ignored on purpose: recognizers reorder columns and split lines
    differently from one sample to the next, which is not new information. An
    added word that closely resembles a word that disappeared is a misread of
    the same text, not an addition.
    """
    old = Counter(token for token in _tokens(" ".join(anchor)) if _meaningful(token))
    new = Counter(token for token in _tokens(" ".join(lines)) if _meaningful(token))
    added, removed = new - old, old - new
    spare = [token for token in removed.elements() if len(token) >= 3]
    novel = 0
    for token in sorted(added.elements(), key=len, reverse=True):
        match = None
        if len(token) >= 3:
            match = next((other for other in spare
                          if difflib.SequenceMatcher(None, token, other).ratio() >= MISREAD_SIMILARITY), None)
        if match is None:
            novel += len(token)
        else:
            spare.remove(match)
    size = lambda counts: sum(len(token) * count for token, count in counts.items())
    return novel, size(removed), size(new)


def _adds_information(added: int, total: int) -> bool:
    # A pointer, a speaker inset or a person in front of the screen changes a
    # few recognized characters; a build or a new page adds a line or more.
    return added >= NOVEL_MIN_CHARACTERS and added >= NOVEL_MIN_SHARE * total


def _signature(frame: Frame) -> np.ndarray | None:
    try:
        pixels = media._detail_signature(frame.path).astype(np.float32)
    except (OSError, ValueError):
        return None
    # Exposure drift in camera recordings shifts every pixel; compare shape.
    return pixels - pixels.mean()


def _changed_share(first: np.ndarray | None, second: np.ndarray | None) -> float | None:
    if first is None or second is None:
        return None
    return float(np.mean(np.abs(first - second) > 28))


def _novel_or_empty(anchor_lines: tuple[str, ...], lines: tuple[str, ...]) -> bool:
    """True when the frame adds no readable information to the anchor."""
    return not lines or not _adds_information(*_text_novelty(anchor_lines, lines)[::2])


def _persistent_change(frames: list[Frame], position: int, signature) -> float | None:
    """Share of pixels whose typical value differs before and after this state.

    Medians over the neighbouring states within a few seconds suppress people
    and pointers that keep moving; a new page or diagram stays different.
    """
    moment = frames[position].timestamp
    before = [signature(frame) for frame in frames[:position]
              if moment - TRANSIENT_WINDOW_SECONDS <= frame.timestamp < moment]
    after = [signature(frame) for frame in frames[position:]
             if frame.timestamp <= moment + TRANSIENT_WINDOW_SECONDS]
    if not before and position:
        before = [signature(frames[position - 1])]
    before = [value for value in before if value is not None]
    after = [value for value in after if value is not None]
    if not before or len(after) < 2:
        return None
    return float(np.mean(np.abs(np.median(before, axis=0) - np.median(after, axis=0)) > 28))


def _same_page_misread(anchor: Frame, anchor_lines: tuple[str, ...],
                       frame: Frame, lines: tuple[str, ...]) -> bool:
    """Small-text pages are misread differently in each sample.

    The page is the same when the text is still largely similar and nothing
    was recognized outside the areas the anchor's text already occupied.
    """
    old, new = "".join(anchor_lines), "".join(lines)
    if not old or difflib.SequenceMatcher(None, old, new, autojunk=False).ratio() < SAME_PAGE_SIMILARITY:
        return False
    boxes = [tuple(block["bbox"]) for block in anchor.ocr_layout
             if isinstance(block.get("bbox"), (list, tuple)) and len(block["bbox"]) == 4]
    current = [(block, tuple(block["bbox"])) for block in frame.ocr_layout
               if isinstance(block.get("bbox"), (list, tuple)) and len(block["bbox"]) == 4]
    if not boxes or not current:
        return False

    def overlaps(box: tuple, other: tuple) -> bool:
        width = min(box[0] + box[2], other[0] + other[2]) - max(box[0], other[0])
        height = min(box[1] + box[3], other[1] + other[3]) - max(box[1], other[1])
        return width > 0 and height > 0.5 * min(box[3], other[3])

    outside = sum(len("".join(unicodedata.normalize("NFKC", block.get("text", "")).split()))
                  for block, box in current if not any(overlaps(box, other) for other in boxes))
    return outside < NOVEL_MIN_CHARACTERS


def annotate_change_kinds(frames: list[Frame]) -> None:
    """Distinguish information from camera/motion without deleting any frame.

    Each state is compared with the last information state (the anchor), not
    only with its neighbour, so a pointer, a speaker shot or a person walking
    past does not turn the unchanged screen into a new boundary when it comes
    back. OCR failure and image-only changes that persist stay uncertain and
    therefore count as information boundaries. Repeated headers are ignored for
    this comparison only; the original OCR and images stay in the pack.
    """
    if not frames:
        return
    frequency = Counter(text for frame in frames for text in set(_screen_lines(frame, set())))
    edge_text = {text for frame in frames for text, box in _screen_layout(frame, _screen_lines(frame, set())).items()
                 if box[1] < 0.06 or box[1] + box[3] > 0.94 or (box[0] + box[2] > 0.94 and box[2] < 0.25 and box[1] < 0.3)}
    overlays = {text for text, count in frequency.items()
                if len(text) <= 32 and text in edge_text and count >= max(3, 0.4 * len(frames))}
    face_boxes = cache(screen_faces.boxes)
    motion = screen_motion.screen_motion_evidence(frames, face_boxes=face_boxes)
    display = screen_viewport.DisplayEvidence(frames)
    signatures: dict[int, np.ndarray | None] = {}

    def signature(frame: Frame) -> np.ndarray | None:
        if frame.index not in signatures:
            signatures[frame.index] = _signature(frame)
        return signatures[frame.index]

    anchor: Frame | None = None
    anchor_position = -1
    anchor_lines: tuple[str, ...] = ()
    for position, frame in enumerate(frames):
        frame.information_boundary = None
        frame.change_kind, frame.change_reason = "uncertain", "Unresolved visual change."
        lines = _screen_lines(frame, overlays)
        if position == 0:
            frame.change_kind, frame.change_reason = "content", "Initial screen."
        elif frame.ocr_warning or frame.dedupe_warning:
            frame.change_reason = "Recognition or comparison failed; boundary retained."
        elif motion[frame.index].kind == "speaker":
            frame.change_kind = "speaker"
            frame.change_reason = motion[frame.index].reason
        elif signature(frame) is None or signature(frames[position - 1]) is None:
            frame.change_reason = "Image comparison unavailable; boundary retained."
        elif display.unchanged(position, anchor_position):
            frame.change_kind = "layout"
            frame.change_reason = "The display stayed the same while the surrounding image changed."
        elif display.outside_detail:
            frame.change_kind, frame.change_reason = "content", SIDE_DETAIL_REASON
        # Motion confined to the same pane at the next state corroborates persistence.
        elif (anchor is not None and lines == anchor_lines
              and (regions := motion[frame.index].regions)
              and position + 1 < len(frames)
              and 0 < (following := frames[position + 1]).timestamp - frame.timestamp <= TRANSIENT_WINDOW_SECONDS
              and (witness := motion[following.index]).kind == "speaker"
              and witness.regions == regions
              and screen_motion.changed_outside_pane(anchor, frame, regions[0])):
            frame.change_reason = "Visual change outside the recurring speaker pane persisted."
        elif (anchor is not None and not _adds_information(*_text_novelty(anchor_lines, lines)[::2])
              and (share := _changed_share(signature(anchor), signature(frame))) is not None
              and share < RETURN_MAX_CHANGED_SHARE):
            frame.change_kind = "layout" if lines == anchor_lines or not lines else "animation"
            frame.change_reason = "The preceding information screen is back; the change in between was transient."
        elif (_novel_or_empty(anchor_lines, lines)
              and (persistent := _persistent_change(frames, position, signature)) is not None
              and persistent < TRANSIENT_MAX_CHANGED_SHARE):
            frame.change_kind = "speaker"
            frame.change_reason = "Transient motion in front of an unchanged screen; it does not persist."
        elif not lines:
            # Empty OCR, or a repeated title alone, cannot prove a speaker:
            # a new diagram may have no readable text at all.
            frame.change_reason = NO_READABLE_TEXT_REASON
        elif anchor is not None and anchor_lines:
            added, removed, total = _text_novelty(anchor_lines, lines)
            common = set(anchor_lines) & set(lines)
            layout = _screen_layout(frame, lines)
            old_layout = _screen_layout(anchor, anchor_lines)
            offsets = [abs(layout[text][axis] - old_layout[text][axis])
                       for text in common & layout.keys() & old_layout.keys() for axis in (0, 1, 2, 3)]
            if _adds_information(added, total) and _same_page_misread(anchor, anchor_lines, frame, lines):
                frame.change_kind = "animation"
                frame.change_reason = "Same page; recognition differs only inside the existing text areas."
            elif _adds_information(added, total):
                old_length = len("".join(anchor_lines))
                if removed <= max(3, 0.1 * old_length) and old_length:
                    frame.change_kind, frame.change_reason = "build", "Persistent text added to the preceding screen."
                else:
                    frame.change_kind, frame.change_reason = "content", "Screen text changed."
            elif offsets and max(offsets) > 0.04 and _same_viewport(anchor, frame, old_layout, layout):
                frame.change_kind, frame.change_reason = "layout", "Same screen text in a different camera layout."
            elif removed > max(3, 0.1 * len("".join(anchor_lines))):
                if screen_faces.boxes(frame.path):
                    frame.change_kind = "speaker"
                    frame.change_reason = "Speaker view hides part of the preceding screen; no new text."
                else:
                    frame.change_reason = "Screen text was removed without new text; change remains unresolved."
            elif (share := _changed_share(signature(anchor), signature(frame))) is not None \
                    and share < SAME_TEXT_MAX_CHANGED_SHARE:
                frame.change_kind = "animation"
                frame.change_reason = "Same screen text; only a pointer, highlight or overlay changed."
            elif screen_faces.boxes(frame.path):
                frame.change_kind = "speaker"
                frame.change_reason = "Same screen text; the larger image change is in a speaker view."
            else:
                frame.change_reason = "Same screen text with a larger image-only change; unresolved."
        else:
            frame.change_kind, frame.change_reason = "content", "Screen information appears."
        if frame.change_kind in {"content", "build", "uncertain"}:
            if lines or anchor is None or not anchor_lines:
                anchor, anchor_lines = frame, lines
                anchor_position = position
    _settle_transitions(frames)
    unchanged = screen_projection.unchanged_projection_indices(frames)
    for frame in frames:
        if frame.index in unchanged and frame.change_reason != SIDE_DETAIL_REASON:
            frame.change_kind = "layout"
            frame.change_reason = "The projected image stayed the same after camera registration."
    _annotate_full_frame_speakers(frames, face_boxes=face_boxes)


def _annotate_full_frame_speakers(
    frames: list[Frame], *, face_boxes: screen_motion.FaceReader | None = None,
) -> None:
    # Apply only after anchor-based classification and projection checks.
    candidates = [
        position for position, frame in enumerate(frames)
        if frame.change_kind == "uncertain" and frame.change_reason == NO_READABLE_TEXT_REASON
        and not (frame.ocr_warning or frame.dedupe_warning)
    ]
    for position in screen_motion.full_frame_speaker_positions(frames, candidates, face_boxes=face_boxes):
        frames[position].change_kind = "speaker"
        frames[position].change_reason = screen_motion.FULL_FRAME_SPEAKER_REASON


def _settle_transitions(frames: list[Frame]) -> None:
    """A one-sample state between two pages is a transition frame.

    The page that settles right after it keeps the information boundary.
    """
    information = {"content", "build", "uncertain"}
    for current, following in zip(frames, frames[1:]):
        if (current.change_kind in information and following.change_kind in information
                and current.change_reason not in {"Initial screen.", SIDE_DETAIL_REASON}
                and not (current.ocr_warning or current.dedupe_warning)
                and current.observed_sample_count <= 1
                and 0 < following.timestamp - current.timestamp <= TRANSITION_MAX_SECONDS):
            added, _, total = _text_novelty(tuple(following.lines), tuple(current.lines))
            if not _adds_information(added, total):
                current.change_kind = "animation"
                current.change_reason = "Transition frame; the settled page follows within a sample."


@dataclass(frozen=True)
class BuildGroup:
    """A monotonic sequence in which each state adds visible text."""

    id: str
    frames: tuple[Frame, ...]

    @property
    def representative(self) -> Frame:
        return self.frames[-1]


@dataclass(frozen=True)
class ScrollGroup:
    """Adjacent states that preserve a text viewport while replacing edges."""

    id: str
    frames: tuple[Frame, ...]


def _characters(frame: Frame) -> set[str]:
    return {
        character
        for character in "".join(frame.lines)
        if not character.isspace()
    }


def _terms(frame: Frame) -> set[str]:
    return set(
        re.findall(
            r"[a-z0-9_]+|[\u3400-\u9fff]",
            " ".join(frame.lines).casefold(),
        )
    )


_TOKEN_RE = re.compile(r"[a-z0-9_]+|[\u3400-\u9fff]")


def _tokens(text: str) -> list[str]:
    """Information-bearing tokens: one per CJK ideograph, one per latin word.

    Normalises width and case first so that full-width digits, latin letters
    and casing differences between OCR and ASR do not read as novel text.
    Returns a list, not a set: repeated terms carry weight.
    """
    return _TOKEN_RE.findall(unicodedata.normalize("NFKC", text).casefold())


def _spoken_tokens(
    spoken_intervals: tuple[tuple[float, float, str], ...],
    start: float,
    end: float,
    padding: float,
) -> list[str]:
    return [
        token
        for interval_start, interval_end, text in spoken_intervals
        if interval_end > start - padding and interval_start < end + padding
        for token in _tokens(text)
    ]


def transcript_alignment(
    frame: Frame,
    spoken_intervals: Iterable[tuple[float, float, str]],
    *,
    end: float | None = None,
    padding: float = 2.0,
) -> tuple[int, int, float]:
    """Measure how much on-screen text the nearby speech does not already carry.

    Burned-in captions repeat what is being said, so the transcript already
    holds that information. A slide, document or code pane shows text nobody is
    reading aloud, and the frame is the only place it exists. This returns
    ``(ocr_char_count, novelty_char_count, overlap_ratio)`` over tokens rather
    than raw characters, and compares as a multiset so a term repeated on
    screen but spoken once is not treated as fully covered.

    It describes information novelty, not importance: a silent video makes
    every frame novel, and code identifiers are novel because nobody says them
    out loud. Callers decide what that is worth.
    """
    visible = _tokens(" ".join(frame.lines))
    total = sum(len(token) for token in visible)
    if not visible:
        return 0, 0, 0.0

    start = frame.timestamp
    spoken = Counter(
        _spoken_tokens(tuple(spoken_intervals), start, end if end is not None else start, padding)
    )
    novel_chars = 0
    for token, count in Counter(visible).items():
        unmatched = count - min(count, spoken.get(token, 0))
        novel_chars += unmatched * len(token)
    overlap = (total - novel_chars) / total if total else 0.0
    return total, novel_chars, round(overlap, 4)


def annotate_transcript_alignment(
    frames: list[Frame],
    spoken_intervals: Iterable[tuple[float, float, str]],
) -> None:
    """Attach the alignment measurements to each frame, in place."""
    intervals = tuple(spoken_intervals)
    ordered = sorted(frames, key=lambda frame: (frame.timestamp, frame.index))
    for position, frame in enumerate(ordered):
        end = (
            ordered[position + 1].timestamp
            if position + 1 < len(ordered)
            else frame.timestamp
        )
        total, novel, overlap = transcript_alignment(frame, intervals, end=end)
        frame.ocr_char_count = total
        frame.transcript_novelty = novel
        frame.transcript_overlap = overlap


def _extends(
    earlier: Frame,
    later: Frame,
    *,
    window: float,
    coverage: float,
) -> bool:
    earlier_chars = Counter(character for character in "".join(earlier.lines) if not character.isspace())
    later_chars = Counter(character for character in "".join(later.lines) if not character.isspace())
    # Repeated punctuation/keywords do not establish a monotonic build: the
    # earlier lines must still occur in the same order, with their values.
    later_lines = [re.findall(r"\w+|[^\w\s]", unicodedata.normalize("NFKC", line)) for line in later.lines]
    offset = 0
    for line in earlier.lines:
        value = re.findall(r"\w+|[^\w\s]", unicodedata.normalize("NFKC", line))
        found = next((i for i in range(offset, len(later_lines))
                      if value and later_lines[i][:len(value)] == value), None)
        if found is None:
            return False
        offset = found + 1
    return (
        bool(earlier_chars)
        and later.timestamp - earlier.timestamp <= window
        and later_chars.total() > earlier_chars.total()
        and (earlier_chars & later_chars).total() >= coverage * earlier_chars.total()
    )


def _caption_like(
    frame: Frame,
    spoken_intervals: tuple[tuple[float, float, str], ...],
    *,
    padding: float = 2.0,
    coverage: float = 0.6,
) -> bool:
    visible = _characters(frame)
    if not visible:
        return False
    nearby = {
        character
        for start, end, text in spoken_intervals
        if end > frame.timestamp - padding and start < frame.timestamp + padding
        for character in text
        if not character.isspace()
    }
    return len(visible & nearby) >= coverage * len(visible)


def _replaces_visible_text(
    earlier: Frame,
    later: Frame,
    spoken_intervals: tuple[tuple[float, float, str], ...],
    *,
    minimum_characters: int = 5,
    overlap: float = 0.35,
) -> bool:
    earlier_chars = _characters(earlier)
    later_chars = _characters(later)
    smaller = min(len(earlier_chars), len(later_chars))
    if smaller < minimum_characters:
        return False
    earlier_terms = _terms(earlier)
    later_terms = _terms(later)
    smaller_terms = min(len(earlier_terms), len(later_terms))
    if not smaller_terms:
        return False
    if len(earlier_terms & later_terms) >= overlap * smaller_terms:
        return False
    return not (
        _caption_like(earlier, spoken_intervals)
        and _caption_like(later, spoken_intervals)
    )


def _sharpness(frame: Frame) -> float | None:
    """Return a simple edge-energy score, or None when the image is unreadable."""
    try:
        with Image.open(frame.path) as image:
            pixels = np.asarray(image.convert("L"), dtype=np.float32)
    except (OSError, ValueError):
        return None
    if min(pixels.shape, default=0) < 2:
        return None
    horizontal = np.diff(pixels, axis=1)
    vertical = np.diff(pixels, axis=0)
    return float(np.mean(horizontal * horizontal) + np.mean(vertical * vertical))


def _replace_blurred_transitions(
    frames: list[Frame],
    preview: list[Frame],
    *,
    window: float = 1.25,
    sharpness_ratio: float = 0.55,
) -> list[Frame]:
    """Replace fleeting, clearly blurrier preview frames with a stable neighbour.

    Canonical evidence is untouched. A brief but sharp slide remains eligible;
    only a one-sample state that is substantially blurrier than a nearby state
    observed more than once is replaced.
    """
    ordered = sorted(frames, key=lambda frame: (frame.timestamp, frame.index))
    scores: dict[int, float | None] = {}

    def score(frame: Frame) -> float | None:
        if frame.index not in scores:
            scores[frame.index] = _sharpness(frame)
        return scores[frame.index]

    chosen: dict[int, Frame] = {}
    for frame in preview:
        if (
            frame.dedupe_warning is not None
            or frame.observed_sample_count > 1
            or frame.stable_duration > 0
        ):
            chosen[frame.index] = frame
            continue
        neighbours = [
            candidate
            for candidate in ordered
            if candidate.index != frame.index
            and abs(candidate.timestamp - frame.timestamp) <= window
            and candidate.dedupe_warning is None
            and (
                candidate.observed_sample_count > 1
                or candidate.stable_duration > 0
            )
        ]
        current = score(frame)
        ranked = [
            (candidate_score, candidate)
            for candidate in neighbours
            if (candidate_score := score(candidate)) is not None
        ]
        if current is None or not ranked:
            chosen[frame.index] = frame
            continue
        neighbour_score, neighbour = max(
            ranked,
            key=lambda value: (
                value[0],
                -abs(value[1].timestamp - frame.timestamp),
            ),
        )
        replacement = neighbour if current < sharpness_ratio * neighbour_score else frame
        chosen[replacement.index] = replacement
    return sorted(chosen.values(), key=lambda frame: (frame.timestamp, frame.index))



async def annotate(
    frames: list[Frame],
    ocr_semaphore: asyncio.Semaphore,
    recognizer: TextRecognizer | None = None,
) -> str | None:
    """Attach OCR text to each frame. Returns an error string if OCR misbehaved.

    A frame that fails to OCR simply carries no text; losing on-screen text
    degrades the note but must never sink a job that still has good audio.
    """
    failures: list[str] = []

    async def run(frame: Frame) -> None:
        frame.ocr_warning = None
        frame.ocr_layout = ()
        async with ocr_semaphore:
            try:
                rich_reader = getattr(recognizer, "recognize", None)
                reader = rich_reader or (recognizer.read_text if recognizer is not None else ocr.read_text)
                reading = asyncio.create_task(asyncio.to_thread(reader, frame.path))
                try:
                    value = await asyncio.shield(reading)
                except asyncio.CancelledError:
                    # The thread owns temporary OCR images until it returns.
                    # Repeated cancellation must not race their cleanup.
                    while not reading.done():
                        try:
                            await asyncio.shield(reading)
                        except asyncio.CancelledError:
                            continue
                        except Exception:
                            break
                    if not reading.cancelled():
                        reading.exception()
                    raise
                if rich_reader is not None:
                    result = value
                    lines = list(result.lines)
                    frame.ocr_layout = tuple(
                        block.public() for block in result.blocks
                    )
                else:
                    lines = value
            except Exception as exc:  # noqa: BLE001
                frame.ocr_warning = (
                    f"{type(exc).__name__}: OCR failed; image retained"
                )
                failures.append(frame.ocr_warning)
                return
        frame.lines = tuple(lines)
        frame.text = "\n".join(lines)

    await asyncio.gather(*(run(f) for f in frames))
    if not failures:
        return None
    return f"OCR failed on {len(failures)}/{len(frames)} frames: {failures[0]}"


def retain_all(
    frames: list[Frame],
    dest_dir: Path,
    *,
    evidence_sources: dict[int, Path] | None = None,
) -> list[Frame]:
    """Move every deduped candidate into canonical storage in time order."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    retained = sorted(frames, key=lambda frame: (frame.timestamp, frame.index))
    for position, frame in enumerate(retained):
        seconds = max(frame.timestamp, 0.0)
        stamp = f"{int(seconds // 60):02d}-{int(seconds % 60):02d}"
        dest = dest_dir / f"{stamp}-{position:05d}.jpg"
        source = (evidence_sources or {}).get(frame.index, frame.path)
        shutil.move(source, dest)
        frame.path = dest
    return retained


def group_progressive_builds(
    frames: list[Frame],
    *,
    window: float = 30.0,
    coverage: float = 0.8,
) -> list[BuildGroup]:
    """Label adjacent monotonic OCR builds without removing canonical states.

    A replacement or disappearance breaks the chain. This is deliberately
    conservative: compact preview must never erase information that does not
    survive into the next state.
    """
    ordered = sorted(frames, key=lambda frame: (frame.timestamp, frame.index))
    for frame in ordered:
        frame.build_group_id = None
        frame.build_position = None
        frame.build_size = None

    chains: list[list[Frame]] = []
    current: list[Frame] = []
    for frame in ordered:
        if current and _extends(
            current[-1], frame, window=window, coverage=coverage
        ):
            current.append(frame)
            continue
        if len(current) > 1:
            chains.append(current)
        current = [frame]
    if len(current) > 1:
        chains.append(current)

    groups: list[BuildGroup] = []
    for number, chain in enumerate(chains, start=1):
        group_id = f"build-{number:05d}"
        size = len(chain)
        for position, frame in enumerate(chain):
            frame.build_group_id = group_id
            frame.build_position = position
            frame.build_size = size
        groups.append(BuildGroup(group_id, tuple(chain)))
    return groups


def _scrolls(
    earlier: Frame,
    later: Frame,
    *,
    window: float,
    minimum_terms: int,
    minimum_overlap: float,
    maximum_overlap: float,
) -> bool:
    earlier_terms = _terms(earlier)
    later_terms = _terms(later)
    smaller = min(len(earlier_terms), len(later_terms))
    if smaller < minimum_terms or later.timestamp - earlier.timestamp > window:
        return False
    shared = len(earlier_terms & later_terms) / smaller
    return (
        minimum_overlap <= shared < maximum_overlap
        and len(earlier_terms - later_terms) >= 2
        and len(later_terms - earlier_terms) >= 2
    )


def group_scroll_sequences(
    frames: list[Frame],
    *,
    window: float = 6.0,
    minimum_terms: int = 8,
    minimum_overlap: float = 0.4,
    maximum_overlap: float = 0.9,
) -> list[ScrollGroup]:
    """Label conservative OCR-overlap scroll sequences without dropping states."""
    ordered = sorted(frames, key=lambda frame: (frame.timestamp, frame.index))
    for frame in ordered:
        frame.scroll_group_id = None
        frame.scroll_position = None
        frame.scroll_size = None

    chains: list[list[Frame]] = []
    current: list[Frame] = []
    for frame in ordered:
        if current and _scrolls(
            current[-1],
            frame,
            window=window,
            minimum_terms=minimum_terms,
            minimum_overlap=minimum_overlap,
            maximum_overlap=maximum_overlap,
        ):
            current.append(frame)
            continue
        if len(current) > 1:
            chains.append(current)
        current = [frame]
    if len(current) > 1:
        chains.append(current)

    groups = []
    for number, chain in enumerate(chains, start=1):
        group_id = f"scroll-{number:05d}"
        for position, frame in enumerate(chain):
            frame.scroll_group_id = group_id
            frame.scroll_position = position
            frame.scroll_size = len(chain)
        groups.append(ScrollGroup(group_id, tuple(chain)))
    return groups


def annotate_content_hints(frames: list[Frame]) -> None:
    """Attach conservative, non-semantic content hints for humans and agents."""
    code_markers = re.compile(
        r"(?:\b(?:def|class|import|from|return|const|function|async|await)\b|"
        r"[{}();]|</?[a-z][^>]*>|[a-z_][a-z0-9_]*\.[a-z_][a-z0-9_]*)",
        re.IGNORECASE,
    )
    for frame in frames:
        text = "\n".join(frame.lines)
        marker_count = len(code_markers.findall(text))
        if not text.strip():
            frame.content_hint = "visual"
        elif frame.transcript_overlap >= 0.65 and frame.ocr_char_count < 120:
            frame.content_hint = "caption"
        elif marker_count >= 2:
            frame.content_hint = "code_ui"
        elif frame.ocr_char_count >= 80 or len(frame.lines) >= 8:
            frame.content_hint = "document_slide"
        else:
            frame.content_hint = "textual"


def annotate_structure(
    frames: list[Frame],
    *,
    spoken_intervals: Iterable[tuple[float, float, str]] = (),
    scene_floor: float = 24.0,
    activity_margin: float = 14.0,
    scene_ceiling: float = 32.0,
    replacement_visual_floor: float = 6.0,
) -> None:
    """Measure content hints and scenes without selecting any preview images."""
    speech = tuple(spoken_intervals)
    ordered = sorted(frames, key=lambda frame: (frame.timestamp, frame.index))
    annotate_content_hints(ordered)
    for position, frame in enumerate(ordered):
        frame.scene_id = None
        frame.scene_boundary = False
        frame.scene_boundary_reason = None
        frame.scene_change_score = None
        if position and frame.dedupe_warning is None and ordered[position - 1].dedupe_warning is None:
            frame.scene_change_score = round(
                media.hamming(ordered[position - 1].phash, frame.phash) / 64.0,
                4,
            )
    candidates = [
        frame
        for frame in ordered
        if frame.build_group_id is None
        or frame.build_position == frame.build_size - 1
    ]
    if len(candidates) < 2:
        for position, frame in enumerate(ordered):
            frame.scene_id = "scene-00001"
            frame.scene_boundary = position == 0
            frame.scene_boundary_reason = "initial" if position == 0 else None
        return

    comparable_pairs = [
        (earlier, later)
        for earlier, later in zip(candidates, candidates[1:])
        if earlier.dedupe_warning is None and later.dedupe_warning is None
    ]
    activity = statistics.median(
        media.hamming(earlier.phash, later.phash)
        for earlier, later in comparable_pairs
    ) if comparable_pairs else scene_floor
    threshold = min(scene_ceiling, max(scene_floor, activity + activity_margin))

    scenes: list[list[Frame]] = []
    scene_reasons: list[str] = []
    for frame in candidates:
        reason = None
        if not scenes:
            reason = "initial"
        elif frame.dedupe_warning is not None:
            reason = "hash_warning"
        elif scenes[-1][-1].dedupe_warning is not None:
            reason = "hash_recovery"
        elif (
            media.hamming(scenes[-1][-1].phash, frame.phash)
            > replacement_visual_floor
            and _replaces_visible_text(scenes[-1][-1], frame, speech)
        ):
            reason = "text_replacement"
        elif media.hamming(scenes[-1][0].phash, frame.phash) >= threshold:
            reason = "visual_change"
        if reason is not None:
            scenes.append([frame])
            scene_reasons.append(reason)
        else:
            scenes[-1].append(frame)

    for number, (scene, reason) in enumerate(zip(scenes, scene_reasons), start=1):
        scene_id = f"scene-{number:05d}"
        for position, frame in enumerate(scene):
            frame.scene_id = scene_id
            frame.scene_boundary = position == 0
            frame.scene_boundary_reason = reason if position == 0 else None
    group_scenes = {
        frame.build_group_id: frame.scene_id
        for frame in candidates
        if frame.build_group_id and frame.scene_id
    }
    for frame in ordered:
        if frame.scene_id is None and frame.build_group_id in group_scenes:
            frame.scene_id = group_scenes[frame.build_group_id]


def derive_preview(
    frames: list[Frame],
    *,
    spoken_intervals: Iterable[tuple[float, float, str]] = (),
    scene_floor: float = 24.0,
    activity_margin: float = 14.0,
    scene_ceiling: float = 32.0,
    latest_readability_ratio: float = 0.6,
    replacement_visual_floor: float = 6.0,
    novelty_floor: int = 40,
    novelty_overlap: float = 0.5,
) -> list[Frame]:
    """Choose one readable representative per content-driven visual scene.

    Progressive builds first collapse to their completed state. The scene
    threshold then adapts to the video's observed visual activity, but no frame
    count or per-duration budget is applied.
    """
    speech = tuple(spoken_intervals)
    ordered = sorted(frames, key=lambda frame: (frame.timestamp, frame.index))
    annotate_structure(
        ordered, spoken_intervals=speech, scene_floor=scene_floor,
        activity_margin=activity_margin, scene_ceiling=scene_ceiling,
        replacement_visual_floor=replacement_visual_floor,
    )
    candidates = [
        frame
        for frame in ordered
        if frame.build_group_id is None
        or frame.build_position == frame.build_size - 1
    ]
    if len(candidates) < 2:
        return candidates
    scenes: list[list[Frame]] = []
    for frame in candidates:
        if not scenes or frame.scene_id != scenes[-1][0].scene_id:
            scenes.append([frame])
        else:
            scenes[-1].append(frame)

    preview = []
    for scene in scenes:
        richest = max(
            scene,
            key=lambda frame: (
                len(_characters(frame)),
                frame.observed_sample_count,
                frame.stable_duration,
                frame.timestamp,
                frame.index,
            ),
        )
        latest = scene[-1]
        preview.append(
            latest
            if len(_characters(latest))
            >= latest_readability_ratio * len(_characters(richest))
            and latest.observed_sample_count * 2 >= richest.observed_sample_count
            else richest
        )

    # A document shown briefly inside one long visual scene would otherwise be
    # represented by whatever else that scene chose. Any state carrying enough
    # text the speech never covers earns its own slot, unless a selected state
    # already shows substantially the same terms.
    selected = {frame.index for frame in preview}
    for frame in candidates:
        if frame.index in selected or frame.transcript_novelty < novelty_floor:
            continue
        terms = _terms(frame)
        if not terms:
            continue
        if any(
            len(terms & _terms(chosen)) >= novelty_overlap * len(terms)
            for chosen in preview
        ):
            continue
        preview.append(frame)
        selected.add(frame.index)

    return _replace_blurred_transitions(ordered, preview)


def materialize_preview(frames: list[Frame], dest_dir: Path) -> list[Frame]:
    """Copy preview representatives while leaving canonical files untouched."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    preview: list[Frame] = []
    for frame in frames:
        dest = dest_dir / frame.path.name
        shutil.copy2(frame.path, dest)
        preview.append(replace(frame, path=dest))
    return preview
