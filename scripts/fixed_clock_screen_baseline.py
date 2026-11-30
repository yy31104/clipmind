"""A content-blind fixed cadence with the same prediction count per recording."""
from bisect import bisect_left


def count_matches(reference, predicted, tolerance=1.0):
    pending = 0
    count = 0
    for time in predicted:
        pending = bisect_left(reference, time - tolerance, lo=pending)
        if pending == len(reference):
            break
        if abs(reference[pending] - time) <= tolerance:
            pending += 1
            count += 1
    return count


def rank_clock(reference, start, end, count, phases=256):
    """Average a fixed count of equally spaced predictions over clock phases."""
    reference = sorted(reference)
    if count < 0 or not start < end:
        raise ValueError("Invalid clock window or prediction count.")
    if not count:
        return 0.0
    gap = (end - start) / count
    return sum(count_matches(
        reference,
        (start + (i + (phase + .5) / phases) * gap for i in range(count)),
    ) for phase in range(phases)) / phases
