"""An output selection travels with a job, including retries and cache hits."""
from __future__ import annotations

from typing import Literal

from .media import Frame

Output = Literal["speech", "ocr", "frames"]
ALL = ("speech", "ocr", "frames")


def selected(outputs=None) -> tuple[str, ...]:
    if outputs is None:
        return ALL
    if not isinstance(outputs, (list, tuple, set, frozenset)) or not outputs or any(
        name not in ALL for name in outputs
    ):
        raise ValueError("Choose speech, ocr, frames, or a combination.")
    return tuple(name for name in ALL if name in outputs)


def compact_frames(unique: list[Frame], limit: int = 24) -> list[Frame]:
    """Cover the recording, preferring stable, visually distinct states per group."""
    if len(unique) <= limit:
        return unique
    result = [unique[0]]
    for i in range(1, limit):
        group = unique[i * len(unique) // limit:(i + 1) * len(unique) // limit]
        result.append(max(group, key=lambda frame: (
            min(frame.stable_duration, 2),
            (frame.phash ^ result[-1].phash).bit_count(),
        )))
    return result
