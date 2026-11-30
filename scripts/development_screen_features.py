"""Development measurements over retained screenshots and positioned OCR."""
from __future__ import annotations

from collections import Counter, defaultdict, deque
from dataclasses import dataclass
from functools import lru_cache
from hashlib import blake2b
import math
from pathlib import Path

import cv2
import numpy as np


FEATURE_NAMES = (
    "prior_view_similarity",
    "prior_view_age_seconds",
    "edited_line_persistence",
    "edited_line_continuation",
    "edited_line_terminal_support",
)
_VIEW_GAP_SECONDS = 3.
_EDIT_WINDOW_SECONDS = 24.
_EDIT_NEXT_STATES = 6
_MAX_POSITIONED_LINES = 192
_WIDTH, _HEIGHT = 768, 576


@dataclass(frozen=True)
class Observation:
    timestamp: float
    path: Path
    layout: tuple[dict, ...] = ()


def _view_keys(image):
    coarse = cv2.resize(image, (16, 12), interpolation=cv2.INTER_AREA)
    # Query multiple fixed regions to keep a changing overlay from hiding a match.
    tiles = coarse.reshape(3, 4, 4, 4, 3).transpose(0, 2, 1, 3, 4).reshape(12, 48)
    for offset in (0, 16):
        for position, tile in enumerate((tiles.astype(np.uint16) + offset) // 32):
            yield (offset, position, tile.astype(np.uint8).tobytes())


def _view_similarity(current, previous):
    blue, green, red = cv2.split(cv2.absdiff(current, previous))
    delta = cv2.max(cv2.max(blue, green), red)
    tiles = np.sort(delta.reshape(6, 20, 8, 20).mean(axis=(1, 3)).ravel())
    distance = .86 * tiles[:-4].mean() + .14 * tiles[-4:].mean()
    return math.exp(-distance / 6.)


def _previous_views(observations, raster):
    views = []
    pending = deque()
    exact = {}
    oldest = defaultdict(list)
    recent = defaultdict(lambda: deque(maxlen=6))
    for i, observation in enumerate(observations):
        image = raster(i)
        thumbnail = cv2.resize(image, (160, 120), interpolation=cv2.INTER_AREA)
        query = tuple(_view_keys(thumbnail))
        signature = blake2b(image, digest_size=16).digest()
        views.append(thumbnail)
        while (pending
               and observation.timestamp - observations[pending[0][0]].timestamp >= _VIEW_GAP_SECONDS):
            ready, saved_signature, keys = pending.popleft()
            exact.setdefault(saved_signature, ready)
            for key in keys:
                if len(oldest[key]) < 2:
                    oldest[key].append(ready)
                else:
                    recent[key].append(ready)
        pending.append((i, signature, query))
        if signature in exact:
            yield 1., observation.timestamp - observations[exact[signature]].timestamp
            continue
        votes = Counter(past for key in query
                        for past in (*oldest.get(key, ()), *recent.get(key, ())))
        candidates = sorted(votes, key=lambda past: (-votes[past], past))[:12]
        if not candidates:
            yield 0., 0.
            continue
        similarity, past = max((_view_similarity(thumbnail, views[past]), -past)
                               for past in candidates)
        yield similarity, observation.timestamp - observations[-past].timestamp


@dataclass(frozen=True)
class _Line:
    text: str
    confidence: float
    box: tuple[int, int, int, int]

    @property
    def center(self):
        return (self.box[1] + self.box[3]) / 2

    @property
    def height(self):
        return self.box[3] - self.box[1]


def _lines(layout):
    lines = []
    for item in layout:
        text = " ".join(item["text"].split())
        box = item.get("bbox")
        confidence = item.get("confidence")
        if (not text or confidence is None or not 0 < confidence <= 1
                or not isinstance(box, (list, tuple)) or len(box) != 4
                or not all(map(math.isfinite, box))):
            continue
        x, y, width, height = box
        left, top = max(0, round(x * _WIDTH)), max(0, round(y * _HEIGHT))
        right = min(_WIDTH, round((x + width) * _WIDTH))
        bottom = min(_HEIGHT, round((y + height) * _HEIGHT))
        if right > left and 2 <= bottom - top <= _HEIGHT / 10:
            lines.append(_Line(text, confidence, (left, top, right, bottom)))
    if len(lines) > _MAX_POSITIONED_LINES:
        return sorted(lines, key=lambda line: -line.confidence)[:_MAX_POSITIONED_LINES]
    return lines


def _aligned(line, others):
    def gap(other):
        return abs(line.center - other.center), abs(line.box[0] - other.box[0])

    return min(
        (other for other in others
         if abs(line.center - other.center) <= .55 * max(line.height, other.height)
         and abs(line.box[0] - other.box[0]) <= max(.027 * _WIDTH, 1.2 * line.height)),
        key=lambda other: (other.text != line.text, *gap(other), -other.confidence),
        default=None,
    )


def _region(first, other=None):
    left, top, right, bottom = first.box
    if other:
        x1, y1, x2, y2 = other.box
        left, top, right, bottom = min(x1, left), min(y1, top), max(x2, right), max(y2, bottom)
    return np.s_[max(0, top - 2):bottom + 2, max(0, left - 2):right + 2]


def _edited_lines(position, observations, gray, layouts):
    if not position or not layouts[position] or position + 1 == len(observations):
        return 0., 0., 0.
    now = observations[position].timestamp
    future = [
        i for i in range(position + 1, min(len(observations), position + 1 + _EDIT_NEXT_STATES))
        if now < observations[i].timestamp <= now + _EDIT_WINDOW_SECONDS
    ]
    if not future:
        return 0., 0., 0.
    current = gray(position)
    previous = gray(position - 1)
    changed = cv2.absdiff(current, previous) >= 24
    # Broad screen changes give less evidence that a single line was edited.
    locality = math.exp(-12. * changed.mean())
    persistence, continuation, terminal = 0., 0., 0.
    for line in layouts[position]:
        before = _aligned(line, layouts[position - 1])
        if before and before.text == line.text:
            continue
        region = _region(line, before)
        edited = changed[region]
        strength = locality * min(1., int(edited.sum()) / 12.)
        if strength == 0.:
            continue
        for i in future:
            after = _aligned(line, layouts[i])
            if after is None:
                if before is None:
                    later = gray(i)
                    near_previous = cv2.absdiff(previous[region], later[region]) <= 16
                    restored = near_previous[edited].mean()
                    outside = cv2.absdiff(current[::8, ::8], later[::8, ::8]) >= 24
                    if restored >= .8 and outside.mean() < .08:
                        continuation = max(continuation, strength * line.confidence * restored)
                        break
                continue
            confidence = strength * min(line.confidence, after.confidence)
            if after.text == line.text:
                stable = cv2.absdiff(current[region], gray(i)[region]) <= 16
                agreement = stable[edited].mean()
                support = confidence * max(0., 2. * agreement - 1.)
                persistence = max(persistence, support)
                if line.text[-1] in ";)]}" and (before is None or before.text[-1] != line.text[-1]):
                    right = line.box[2] - region[1].start
                    glyph_width = math.ceil(1.5 * (line.box[2] - line.box[0]) / len(line.text))
                    suffix = (edited & stable)[:, max(0, right - glyph_width):right]
                    if suffix.any():
                        terminal = max(terminal, support)
            else:
                after_region = _region(line, after)
                later_changes = cv2.absdiff(current[after_region], gray(i)[after_region]) >= 24
                changed_text = min(1., int(later_changes.sum()) / max(8., .04 * later_changes.size))
                continuation = max(continuation, confidence * changed_text)
                if changed_text >= .5:
                    break
    return persistence, continuation, terminal


def features(observations):
    """Yield the five finite features in timeline order."""
    if (any(not math.isfinite(item.timestamp) for item in observations)
            or any(a.timestamp > b.timestamp for a, b in zip(observations, observations[1:]))):
        raise ValueError("Screenshot observations must be in chronological order.")

    @lru_cache(maxsize=_EDIT_NEXT_STATES + 2)
    def raster(position):
        path = observations[position].path
        image = cv2.imread(str(path))
        if image is None:
            raise ValueError(f"Could not read the saved screenshot {path}.")
        return cv2.resize(image, (_WIDTH, _HEIGHT), interpolation=cv2.INTER_AREA)

    @lru_cache(maxsize=_EDIT_NEXT_STATES + 2)
    def gray(position):
        return cv2.cvtColor(raster(position), cv2.COLOR_BGR2GRAY)

    layouts = [_lines(item.layout) for item in observations]
    for position, previous in enumerate(_previous_views(observations, raster)):
        row = (*previous, *_edited_lines(position, observations, gray, layouts))
        yield tuple(round(float(value), 7) for value in row)
