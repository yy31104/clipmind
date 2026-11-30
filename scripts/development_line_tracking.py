"""Track positioned text and settled graphics on actual development samples."""
from __future__ import annotations

from bisect import bisect_left
from collections import Counter, defaultdict, deque
from dataclasses import dataclass
from functools import lru_cache
from hashlib import blake2b
import math
import re
import unicodedata

import cv2
import numpy as np


DWELL_SECONDS = 1.
MAX_SAMPLE_GAP = .75
OVERLAY_SECONDS = 3.
ALIGN_RADIUS_SECONDS = 1.
_PROMPT = re.compile(r"^(?:[$%>#]|\S*[@:~]\S*[$%>#])(?:\s|$)")
FEATURE_NAMES = (
    "line_tracking_readable_lines",
    "line_tracking_changed_lines",
    "line_tracking_settled_lines",
    "line_tracking_terminal_lines",
    "line_tracking_scroll_share",
    "line_tracking_render_share",
    "line_tracking_reverted_share",
    "line_tracking_seen_view",
    "line_tracking_selection",
    "line_tracking_ocr_pair_available",
    "line_tracking_event_nearby",
    "line_tracking_event_offset_seconds",
)


@dataclass(frozen=True)
class Line:
    text: str
    box: tuple[int, int, int, int]

    @property
    def y(self):
        return (self.box[1] + self.box[3]) / 2

    @property
    def x(self):
        return self.box[0]

    @property
    def height(self):
        return self.box[3] - self.box[1]


class Layout:
    def __init__(self, blocks, width, height):
        self.available = blocks is not None
        self.by_text = defaultdict(list)
        for block in blocks or ():
            box = block.get("bbox")
            confidence = block.get("confidence")
            text = " ".join(unicodedata.normalize("NFC", block["text"]).split())
            if (not text or not box or len(box) != 4 or not all(map(math.isfinite, box))
                    or (confidence is not None and confidence < .4)):
                continue
            x, y, w, h = box
            left, right = max(0, round(x * width)), min(width, round((x + w) * width))
            top, bottom = max(0, round(y * height)), min(height, round((y + h) * height))
            if right > left and 3 <= bottom - top <= .22 * height:
                self.by_text[text].append(Line(text, (left, top, right, bottom)))
        self.lines = tuple(line for group in self.by_text.values() for line in group)

    def contains(self, line):
        return any(_same_slot(line, other) for other in self.by_text.get(line.text, ()))


def _same_slot(first, second):
    return (abs(first.y - second.y) <= max(2, min(first.height, second.height) * .45)
            and abs(first.x - second.x) <= max(7, min(first.height, second.height) * .85))


def _region(first, second=None):
    left, top, right, bottom = first.box
    if second is not None:
        x1, y1, x2, y2 = second.box
        left, top, right, bottom = min(left, x1), min(top, y1), max(right, x2), max(bottom, y2)
    return np.s_[max(0, top - 1):bottom + 1, max(0, left - 1):right + 1]


def _pixel_delta(before, after):
    blue, green, red = cv2.split(cv2.absdiff(before, after))
    return cv2.max(cv2.max(blue, green), red)


def _ink_strength(image):
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    return cv2.absdiff(gray, cv2.GaussianBlur(gray, (5, 5), 1.0))


def _line_deltas(before, current, pixels, old_ink, new_ink):
    if not before.available or not current.available:
        return []
    # A tint or whole-row fill can change RGB values without altering text strokes.
    ink = pixels & ((old_ink >= 17) != (new_ink >= 17))
    changes = []
    old_unmatched = {line for line in before.lines if not current.contains(line)}
    for new in current.lines:
        if before.contains(new):
            continue
        old = min((line for line in old_unmatched if _same_slot(line, new)),
                  key=lambda line: (abs(line.y - new.y), abs(line.x - new.x), line.box, line.text),
                  default=None)
        if old is not None:
            old_unmatched.remove(old)
        if np.count_nonzero(ink[_region(new, old)]) >= 5:
            changes.append((old, new))
    for old in sorted(old_unmatched, key=lambda line: (line.y, line.x, line.text)):
        if np.count_nonzero(ink[_region(old)]) >= 5:
            changes.append((old, None))
    return changes


def _scroll_share(before, after):
    count = min(len(before.lines), len(after.lines))
    if count < 3:
        return 0.
    offsets = {"vertical": [], "horizontal": []}
    for text, old in before.by_text.items():
        nearby = after.by_text.get(text, ())
        # Repeated labels give no unambiguous identity for the direction vote.
        if len(old) != 1 or len(nearby) != 1:
            continue
        old, = old
        new, = nearby
        dx, dy = new.x - old.x, new.y - old.y
        if abs(dx) <= 3 and abs(dy) >= max(3, .5 * old.height):
            offsets["vertical"].append(dy)
        if abs(dy) <= 2 and abs(dx) >= max(4, .5 * old.height):
            offsets["horizontal"].append(dx)
    votes = max((sum(value * other > 0 and abs(value - other) <= 2 for other in axis)
                 for axis in offsets.values() for value in axis), default=0)
    return votes / count


def _selection_regions(pixels, before, after, old_ink, new_ink):
    same = [line for line in before.lines if after.contains(line)]
    if not same:
        return []
    merged = cv2.morphologyEx(pixels.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((3, 5), np.uint8))
    _, _, stats, _ = cv2.connectedComponentsWithStats(merged)
    regions = []
    for x, y, w, h, area in stats[1:]:
        if w < 24 or h < 6 or area < .5 * w * h:
            continue
        inside = [line for line in same if y <= line.y <= y + h and x - 3 <= line.x < x + w]
        if not inside:
            continue
        stable_ink = 0
        total_ink = 0
        for line in inside:
            patch = _region(line)
            old, new = old_ink[patch] >= 17, new_ink[patch] >= 17
            stable_ink += np.count_nonzero(old & new)
            total_ink += np.count_nonzero(old | new)
        if total_ink >= 12 and stable_ink >= .64 * total_ink:
            regions.append(np.s_[y:y + h, x:x + w])
    return regions


def _render_regions(pixels, before, after, selection):
    artwork = pixels.copy()
    for region in selection:
        artwork[region] = False
    for line in (*before.lines, *after.lines):
        artwork[_region(line)] = False
    merged = cv2.dilate(artwork.astype(np.uint8), np.ones((3, 5), np.uint8))
    _, _, stats, _ = cv2.connectedComponentsWithStats(merged)
    regions = []
    for x, y, w, h, _ in stats[1:]:
        if min(w, h) < 16 or max(w, h) < 23:
            continue
        region = np.s_[y:y + h, x:x + w]
        patch = artwork[region]
        count = np.count_nonzero(patch)
        if count < max(72, .0005 * pixels.size):
            continue
        # A thin rectangular outline can be a selection box. Require changed
        # material in its interior for the unrecognized-graphics rule.
        inset = np.count_nonzero(patch[5:-5, 5:-5])
        if inset >= .14 * count:
            regions.append((region, count))
    return regions


def _view_keys(image):
    small = cv2.resize(image, (12, 8), interpolation=cv2.INTER_AREA).astype(np.uint16)
    for step in (0, 16):
        bins = ((small + step) // 32).astype(np.uint8)
        for top in (0, 4):
            for left in (0, 6):
                yield step, top, left, bins[top:top + 4, left:left + 6].tobytes()


def _pointer_residual(pixels, first, second):
    if (not first.lines or len(first.lines) != len(second.lines)
            or not all(second.contains(line) for line in first.lines)
            or np.count_nonzero(pixels) > 160
            or any(np.any(pixels[_region(line)]) for line in first.lines)):
        return False
    dilated = cv2.dilate(pixels.astype(np.uint8), np.ones((3, 3), np.uint8))
    _, _, stats, _ = cv2.connectedComponentsWithStats(dilated)
    return len(stats) <= 4 and all(w <= 17 and h <= 23 for _, _, w, h, _ in stats[1:])


class ViewHistory:
    def __init__(self):
        self.exact = set()
        self.first = {}
        self.recent = defaultdict(lambda: deque(maxlen=4))

    def observe(self, index, image, load, layouts, changed):
        signature = blake2b(image, digest_size=16).digest()
        if signature in self.exact:
            return True
        self.exact.add(signature)
        keys = tuple(_view_keys(image))
        votes = Counter(past for key in keys if key in self.first
                        for past in {self.first[key], *self.recent[key]})
        for key in keys:
            self.first.setdefault(key, index)
            self.recent[key].append(index)
        if changed is None or np.count_nonzero(changed) < 5:
            return False
        for past, vote_count in votes.most_common(5):
            if index - past < 2 or vote_count < 3:
                continue
            difference = _pixel_delta(image, load(past))
            residual = difference > 22
            if np.mean(residual) > .008:
                continue
            if (np.mean(difference[changed] <= 17) >= .9
                    or _pointer_residual(residual, layouts[index], layouts[past])):
                return True
        return False


def _future_window(times, index):
    stop = bisect_left(times, times[index] + DWELL_SECONDS - 1.e-9, lo=index + 1)
    if stop == len(times) or any(times[i] - times[i - 1] > MAX_SAMPLE_GAP for i in range(index + 1, stop + 1)):
        return range(0)
    return range(index + 1, stop + 1)


def _stable_line(old, new, future, layouts):
    if new is not None:
        return all(layouts[i].contains(new) for i in future)
    return all(layouts[i].available and not any(_same_slot(old, line) for line in layouts[i].lines)
               for i in future)


def _terminal_line(line, layout):
    return line is not None and not _PROMPT.match(line.text) and any(
        _PROMPT.match(other.text) and 0 < line.y - other.y <= max(48, 7 * line.height)
        and abs(line.x - other.x) <= max(36, 3 * line.height) for other in layout.lines
    )


def _reversion(times, index, previous, current, pixels, load):
    # A rectangular region with a predominantly flat current background is
    # an overlay candidate. An undo of a durable glyph should keep its edit.
    x, y, width, height = cv2.boundingRect(pixels.astype(np.uint8))
    count = np.count_nonzero(pixels)
    if min(width, height) < 14 or max(width, height) < 24 or count < .18 * width * height:
        return 0.
    panel = current[y:y + height, x:x + width].astype(np.int16)
    tone = np.median(panel[::2, ::2], axis=(0, 1))
    if np.mean(np.max(np.abs(panel - tone), axis=2) <= 24) < .57:
        return 0.
    stop = bisect_left(times, times[index] + OVERLAY_SECONDS + 1.e-9, lo=index + 1)
    return max((float(np.mean(_pixel_delta(previous, load(j))[pixels] <= 20))
                for j in range(index + 1, stop)), default=0.)


def _render_share(regions, current, load, future):
    if not regions or not future:
        return 0.
    stable = np.ones(len(regions), dtype=bool)
    for index in future:
        difference = _pixel_delta(current, load(index))
        for position, ((y, x), count) in enumerate(regions):
            # Also check beside the changed material so an expanding render
            # cannot qualify while its first portion is already stationary.
            adjacent = np.s_[max(0, y.start - 14):y.stop + 14, max(0, x.start - 14):x.stop + 14]
            motion = difference[adjacent] > 23
            if np.count_nonzero(motion) > max(32, .08 * count):
                stable[position] = False
    return sum(count for stable_patch, (_, count) in zip(stable, regions) if stable_patch) / (
        current.shape[0] * current.shape[1]
    )


def track(times, layouts, load):
    """Return one evidence row per timed sample. `load` supplies 640px BGR arrays."""
    raster = lru_cache(maxsize=24)(load)
    height, width = raster(0).shape[:2]
    layouts = [Layout(blocks, width, height) for blocks in layouts]
    history = ViewHistory()
    history.observe(0, raster(0), raster, layouts, None)
    rows = [{"timestamp": times[0], "rule_event": None, "suppressed": [], "line_changes": [],
             "features": [len(layouts[0].lines), *([0.] * 9)]}]
    pending_render = None
    for i, t in enumerate(times[1:], 1):
        previous, current = raster(i - 1), raster(i)
        before, after = layouts[i - 1], layouts[i]
        pixels = _pixel_delta(previous, current) >= 24
        enough_change = np.count_nonzero(pixels) >= 5
        known = history.observe(i, current, raster, layouts, pixels) if enough_change else False
        scroll = _scroll_share(before, after) if enough_change else 0.
        future = _future_window(times, i)
        changes, stable_lines = [], []
        selection = []
        reverted = render = 0.
        if enough_change:
            old_ink, new_ink = _ink_strength(previous), _ink_strength(current)
            selection = _selection_regions(pixels, before, after, old_ink, new_ink)
            content = pixels.copy()
            for region in selection:
                content[region] = False
            changes = _line_deltas(before, after, content, old_ink, new_ink)
            if future and t - times[i - 1] <= MAX_SAMPLE_GAP:
                stable_lines = [(old, new) for old, new in changes if _stable_line(old, new, future, layouts)]
            reverted = _reversion(times, i, previous, current, content, raster)

        # When a render settles over several samples, retain the pre-render
        # image until the first stable depiction has a full dwell witness.
        if pending_render is None and enough_change and t - times[i - 1] <= MAX_SAMPLE_GAP:
            if _render_regions(pixels, before, after, selection):
                pending_render = i - 1
        if pending_render is not None:
            anchor = raster(pending_render)
            region_pixels = _pixel_delta(anchor, current) >= 24
            anchor_selection = selection if pending_render == i - 1 else _selection_regions(
                region_pixels, layouts[pending_render], after, _ink_strength(anchor), _ink_strength(current),
            )
            regions = _render_regions(region_pixels, layouts[pending_render], after, anchor_selection)
            render = _render_share(regions, current, raster, future)
            if (render or scroll > .5 or known or reverted >= .88 or not regions or not future
                    or t - times[pending_render] > OVERLAY_SECONDS):
                pending_render = None

        terminal = sum(_terminal_line(new, after) for _, new in stable_lines)
        suppressed = []
        if scroll > .5:
            suppressed.append("scroll")
        if reverted >= .88:
            suppressed.append("reverting_overlay")
        if known:
            suppressed.append("seen_view")
        if selection and not stable_lines and not render:
            suppressed.append("selection")
        event = None
        if not suppressed:
            if stable_lines:
                event = "terminal_output" if terminal else "line"
            elif render:
                event = "render"
        rows.append({
            "timestamp": t, "rule_event": event, "suppressed": suppressed,
            "line_changes": [{"before": old.text if old else None, "after": new.text if new else None,
                              "box": (new or old).box} for old, new in stable_lines],
            "features": [len(after.lines), len(changes), len(stable_lines), terminal, scroll,
                         render, reverted, float(known), float(bool(selection)),
                         float(before.available and after.available)],
        })
    return rows


def _nearest(times, timestamp):
    stop = bisect_left(times, timestamp)
    return min((i for i in (stop - 1, stop) if 0 <= i < len(times)),
               key=lambda i: (abs(times[i] - timestamp), times[i]), default=None)


def align(native, rank_rows):
    """Append matched evidence to untouched, ordered rank clocks."""
    times = [row["timestamp"] for row in native]
    events = [row["timestamp"] for row in native if row["rule_event"] is not None]
    rows = []
    for rank in rank_rows:
        source = rank["source_timestamp"]
        when = rank["timestamp"] if source is None else source
        sample = _nearest(times, when)
        event = _nearest(events, when)
        features = [0.] * (len(FEATURE_NAMES) - 2)
        if sample is not None and abs(times[sample] - when) <= ALIGN_RADIUS_SECONDS:
            features = native[sample]["features"]
        offset = events[event] - when if event is not None else math.inf
        present = abs(offset) <= ALIGN_RADIUS_SECONDS
        rows.append({"timestamp": rank["timestamp"], "source_timestamp": source,
                     "features": [*features, float(present), offset if present else 0.]})
    return rows
