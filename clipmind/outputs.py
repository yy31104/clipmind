"""An output selection travels with a job, including retries and cache hits."""
from __future__ import annotations

import math
from typing import Literal

from .media import Frame

Output = Literal["speech", "ocr", "frames"]
ALL = ("speech", "ocr", "frames")
QUICK_ALGORITHM = "compact-duration-v2"


def selected(outputs=None) -> tuple[str, ...]:
    if outputs is None:
        return ALL
    if not isinstance(outputs, (list, tuple, set, frozenset)) or not outputs or any(
        name not in ALL for name in outputs
    ):
        raise ValueError("Choose speech, ocr, frames, or a combination.")
    return tuple(name for name in ALL if name in outputs)


def quick_frame_limit(duration: float) -> int:
    """Budget six frames per minute, with room for short clips and a hard disk cap."""
    return min(720, max(24, math.ceil(duration / 10))) if math.isfinite(duration) else 24


def quick_sample_fps(duration: float, configured: float) -> float:
    # Preserve the short-video sample density. Longer recordings need more
    # candidates too, otherwise a higher retention limit would do nothing.
    if not math.isfinite(duration) or duration <= 0:
        return min(configured, 0.5)
    candidates = max(240, 2 * quick_frame_limit(duration))
    return min(configured, 0.5, candidates / max(1.0, duration))


def compact_frames(unique: list[Frame], limit: int) -> list[Frame]:
    """Keep the entire deduplicated sequence when it fits. Always keep both ends."""
    if limit < 2:
        raise ValueError("The quick frame limit must allow both endpoints.")
    if len(unique) <= limit:
        return unique
    result = [unique[0]]
    middle = len(unique) - 2
    groups = limit - 2
    for i in range(groups):
        start = 1 + i * middle // groups
        stop = 1 + (i + 1) * middle // groups
        group = unique[start:stop]
        result.append(max(group, key=lambda frame: (
            min(frame.stable_duration, 2),
            (frame.phash ^ result[-1].phash).bit_count(),
        )))
    result.append(unique[-1])
    return result
