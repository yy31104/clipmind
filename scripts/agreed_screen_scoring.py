"""Score agreed and disputed source boundaries with one-second matches."""

TOLERANCE_SECONDS = 1.0


def _matched_predictions(reference, predictions):
    """Return indices of chronological one-to-one matches."""
    i = j = 0
    matched = set()
    while i < len(reference) and j < len(predictions):
        truth, guess = reference[i], predictions[j]
        if abs(truth - guess) <= TOLERANCE_SECONDS:
            matched.add(j)
            i += 1
            j += 1
        elif guess < truth:
            j += 1
        else:
            i += 1
    return matched


def _score(matched, raw, neutralized, reference):
    charged = raw - neutralized
    return {
        "matched": matched,
        "prediction_count": charged,
        "raw_prediction_count": raw,
        "neutralized_count": neutralized,
        "reference_count": reference,
        "recall": matched / reference if reference else 0.0,
        "precision": matched / charged if charged else 0.0,
    }


def score_times(run, predicted):
    """Match required events before neutralizing extra predictions."""
    start, end = run["start"], run["end"]
    predictions = sorted(t for t in predicted if start < t < end)
    reference = run["reference"]
    matched = _matched_predictions(reference, predictions)
    extra = [t for i, t in enumerate(predictions) if i not in matched]
    neutralized = _matched_predictions(run["disputed"], extra)
    return _score(len(matched), len(predictions), len(neutralized), len(reference))


def score_run(run, selection_indices):
    return score_times(run, (run["times"][i] for i in selection_indices))


def with_agreed_labels(run, label):
    import numpy as np

    from scripts.cross_validate_screen_rank import training_targets

    start, end = label["review_window_seconds"]
    if (start, end) != (run["start"], run["end"]):
        raise ValueError(f"Original scoring window differs for {run['case_id']}.")
    required = sorted(label["required"])
    disputed = sorted(label["disputed"])
    times = np.asarray([run["times"][i] for i in run["indices"]])
    in_scope = (times > start) & (times < end)
    target, ambiguous = training_targets(required, times, in_scope)
    near_disputed = (np.abs(times[:, None] - np.asarray(disputed)) <= TOLERANCE_SECONDS).any(axis=1)
    trainable = (target | ~(ambiguous | near_disputed)) & in_scope
    return dict(run, reference=required, disputed=disputed, target=target, trainable=trainable)


def clock_score(run, prediction_count, phases=256):
    """Average equally spaced predictions over uniformly offset phases."""
    if prediction_count < 0 or phases < 1:
        raise ValueError("The clock requires a nonnegative prediction count and at least one phase.")
    if not prediction_count:
        return _score(0, 0, 0, len(run["reference"]))
    start, end = run["start"], run["end"]
    interval = (end - start) / prediction_count
    matched = neutralized = 0
    for k in range(phases):
        offset = (k + 0.5) / phases
        timestamps = (start + (i + offset) * interval for i in range(prediction_count))
        phase = score_times(run, timestamps)
        matched += phase["matched"]
        neutralized += phase["neutralized_count"]
    return _score(matched / phases, prediction_count, neutralized / phases, len(run["reference"]))
