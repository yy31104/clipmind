# Paired source labels and historical baseline

AI-assisted annotations; human review pending.

The frozen development set contains **156 required events and 40 disputed timestamps** across eight source recordings. The revised pass A and B files supply Kotlin, µCAD and R03. The initial pass A and B files supply the other five recordings. The source videos, annotation JSON and available source adjudications are bound by SHA-256 in [labels.json](labels.json). The original annotation files are the provenance for every event.

| Recording | Scope in elapsed seconds | Required | Disputed |
|---|---:|---:|---:|
| GIMP | 1.499–192.499 | 7 | 1 |
| Kotlin / OPENRNDR | 237.68–1228.76 | 36 | 17 |
| µCAD | 0–240.36673177116668 | 32 | 14 |
| Inkscape | 6–321.201 | 18 | 3 |
| R03 / Emacs and C | 0–1242.133333 | 27 | 4 |
| SunPinyin | 0–83.384 | 12 | 1 |
| LibreOffice Calc | 0–110 | 13 | 0 |
| Eshell | 0–127 | 11 | 0 |
| **Total** | | **156** | **40** |

An event requires one marker from each pass within ±1 s for the same substantive outcome. The scoring anchor is the existing native timestamp selected in the source adjudication or direct review. Other Kotlin and µCAD pairs use the earlier of the two existing markers. An unmatched marker stays disputed even when an adjudication recognized the event. In R03, the two markers for the revised-file save are over one second apart and both stay disputed.

The timestamp-only replay had 157 required pairs and 38 unmatched markers. At 1141.640 s in Kotlin, the source shows the newly loaded pixel-font preview of `2.png`. At 1142.240 s it shows the newly loaded condensed-font preview of `3.png`. Each becomes one disputed event. The GIMP adjudication pairs the shared completed scale repaint at 188.455 s in both passes and leaves 187.606 s disputed. The timestamp-only procedure had paired the earlier dialog dismissal with the repaint. The GIMP counts stay 7 and 1. Direct checks of the Kotlin listener and µCAD edit-to-render timing are recorded with native frame PTS and checksums. [Direct source review](source-review.json)

For scoring, match predictions against required events first in chronological, one-to-one order at ±1 s. Match remaining predictions against disputed timestamps at the same tolerance, also one-to-one. The second match removes at most one prediction per disputed timestamp from the precision denominator. Recall uses the required events. Recording windows use strictly interior timestamps.

## Historical baseline reproduction

The existing `agreed_labels.py` reproduces the earlier timing-only result from both backends’ `dad771a` dumps. All 16 dumps have 174 features per candidate and are linked to eight original publisher recording groups. Each leave-one-recording-out fold holds the Mac and Docker runs together. Calc and Eshell use their full publisher-media hashes for grouping and their prepared-clip hashes for source identity, as verified in both extraction reports and the development corpus. [Input and tool receipts](baseline-inputs.json)

| Random forest, ±1 s onset matching | Weaker recall | Weaker precision | Equal-count clock recall | Equal-count clock precision |
|---|---:|---:|---:|---:|
| Leave one recording out | 14.6% | 50.0% | 2.6% | 8.7% |
| Train and score on the same recordings | 70.7% | 50.5% | 19.1% | 13.3% |

The historical script uses A/B timestamp midpoints, scans 250 pooled score quantiles from 0 to .998 and chooses one cutoff at pooled precision of at least 50% on each backend. It maximizes the lower of the two backend recalls. The equal-count clock spaces the chosen number of predictions uniformly in each recording and backend window and averages 32 phase offsets. The weaker-backend recall and precision can come from different backends. The train-and-score row measures in-sample fit.

The historical replay applied warning suppression when selecting points and omitted warning predictions from the score. The current score includes extraction warnings as eligible predictions. Neither backend's 174-feature dumps contained a warning-tagged row. The historical numbers use the old timing-only intersection and quantile cutoff scan. The frozen score uses source agreement and exact score cutoffs.

From the screen work directory, run the archived replay with the pinned extractor checkout and native environment. The saved log omits the initial environment line, which prints internal absolute paths.

```sh
set -o pipefail
PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 \
  native-venv/bin/python evaluation/chance-baseline-2026-11-30/agreed_labels.py \
  development-extract-dad771a | sed '1d'
```

The full preserved replay, including the historical appendix, is available in [historical-replay.log](historical-replay.log). To regenerate the frozen artifact, run [freeze_labels.py](freeze_labels.py) with the native Python environment in a clean workspace copy with the same relative paths. The script verifies source, rules, annotation and adjudication hashes before creating `labels.json` and uses exclusive creation to protect the existing freeze.

## Frozen-label forest control

The same forest fitter and 174-feature dumps were rerun in eight paired development folds using the frozen labels. The exercise checked all 1,991 cutoff decision points, including the point above the largest retained score. One shared cutoff of **0.5610593714809585** maximizes weaker-backend recall subject to the historical pooled precision floor of 50% per backend. The cutoff is calibrated on the same pooled out-of-fold predictions that it scores. The clock uses 256 evenly offset phases and the forest's raw prediction count in each recording and backend.

| Backend | Forest recall | Forest precision | Raw predictions | Neutralized | Clock recall | Clock precision |
|---|---:|---:|---:|---:|---:|---:|
| Mac / Vision | 33/156 (21.15%) | 33/66 (50.00%) | 69 | 3 | 4.82% | 11.16% |
| Docker / Tesseract | 32/156 (20.51%) | 32/62 (51.61%) | 65 | 3 | 4.27% | 10.46% |

This control uses native source anchors and exact cutoff search. Its recall differs from the historical timestamp-midpoint and quantile replay. The recorded cutoff, every per-recording count and the scorer hash are in [forest-control.json](forest-control.json). The same native environment can replay this control with [forest_control.py](forest_control.py) in a clean workspace copy with the verified input and label receipts.

## Appendix

The `old` rows in the archived replay predate the two independent source passes and use the original 344 scoped reference events. They provide historical context.
