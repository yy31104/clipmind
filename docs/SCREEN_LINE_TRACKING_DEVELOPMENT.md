# Dense line tracking experiment

This development script reads the verified working videos and retains every image selected by ClipMind’s 2 Hz sampler at 640 pixels wide. Sampling runs once per recording. Both local OCR providers read the same images and timestamps. The OCR collector reuses a result only when the decoded image pixels match exactly. It records individual failures as `layout: null` and increments the `failures` count in the header.

## Run a case

Run from the repository root in an environment with ClipMind’s local dependencies. Use Apple Vision with `en-US` or Tesseract with `eng` for the development rank runs configured with those languages. Create the OCR, native and aligned output directories before running their commands.

```bash
python scripts/collect_development_line_tracking.py sample \
  --corpus "$CORPUS" --case "$CASE" --output "$EXPERIMENT/samples/$CASE"

python scripts/collect_development_line_tracking.py ocr \
  --samples "$EXPERIMENT/samples/$CASE" --provider "$PROVIDER" --languages "$LANGUAGES" \
  --output "$EXPERIMENT/$PROVIDER/ocr/$CASE.jsonl"

python scripts/collect_development_line_tracking.py analyze \
  --samples "$EXPERIMENT/samples/$CASE" --ocr "$EXPERIMENT/$PROVIDER/ocr/$CASE.jsonl" \
  --rank-run "$RANK_RUN" --candidates "$EXPERIMENT/$PROVIDER/native/$CASE.jsonl" \
  --sidecar "$EXPERIMENT/$PROVIDER/aligned/$CASE.jsonl"
```

`RANK_RUN` points to the existing extraction receipt and its `rank` directory. The analyzer checks the corpus, source and OCR provider against that receipt. The native file has one row per actual sample timestamp. A `rule_event` of `line`, `terminal_output` or `render` marks an emitted event. Each aligned row copies the two rank clocks verbatim and contributes the nearest sample’s features plus a nearby rule event indicator and its signed offset. Both associations have a one-second limit. The aligned header includes the original rank dump’s SHA-256.

## Rule and timing

- Confirm a line addition, replacement or deletion by positioned OCR and changed foreground pixels. The changed line must persist from the first observed change through a sample at least one second later, with sample gaps at most 0.75 seconds. Terminal output uses the same onset when a nearby shell prompt supports that classification.
- Suppress transitions when a majority of tracked lines move together, a panel-like change reverts within three seconds, or the view matches an earlier observation. Compact pointer motion and thin selection outlines fall below the graphics criteria. A background selection over unchanged OCR text is identified from its retained strokes.
- Use a separate raster check for rendered graphics. The first depicted patch with a full second of local raster stability supplies the event time. The pre-render image is retained during a short unsettled sequence so a smaller final change can complete it.

Actual source timestamps reflect the 2 Hz observations. A short change between samples can be missed, and OCR can miss small, ambiguous or briefly occluded text. The overlay, cursor, selection and prior-view tests are heuristic. Large cursor indicators, long-lived overlays, small or outline-only renders, several independent changes in one area and scroll during newly printed output are difficult to resolve at this sampling rate.
