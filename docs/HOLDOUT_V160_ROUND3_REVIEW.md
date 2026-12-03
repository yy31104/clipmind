# Round 3 annotation review

On December 3, 2026, two models independently checked the v1.6.0 screen
benchmark annotations against the four original publisher recordings.
Both supported 172 of 174 marked changes and reproduced the reference
text in all 15 code regions. The two remaining changes raised timing
questions. The pooled result still clears all three targets under the
interpretations tested below.
[Original results](HOLDOUT_V160_ROUND3_RESULTS.md)

| Backend | Published recall | Published precision | Code CER | Lowest recall tested | Lowest precision tested |
| --- | ---: | ---: | ---: | ---: | ---: |
| Mac / Vision | 154/174 (88.51%) | 154/274 (56.20%) | 171/1,675 (10.21%) | 86.86% | 55.47% |
| Docker / Tesseract | 154/174 (88.51%) | 154/271 (56.83%) | 131/1,675 (7.82%) | 86.86% | 56.09% |

The targets are 85% recall, 50% precision and at most 15% code character
error rate. The two right columns give the minimum for each metric
across 32 alternative scoring scenarios on these recordings. The
calculation uses the original saved predictions and one-to-one
matching within one second.
[Frozen labels](data/v160-round3-labels.json) ·
[Mac predictions](data/v160-round3-mac-results.json) ·
[Docker predictions](data/v160-round3-docker-results.json)

## What the models reviewed

GPT-6.2 Sol and GPT-6.2 Astra each saw source frames before, at and after
every marked timestamp. They saw the 15 crop rectangles without the
published transcriptions, system predictions or the other review.
Sol supported all 174 changes. Astra supported 172 and flagged the
timing of two. Both transcribed the same 1,675 scored characters after
Unicode NFKC normalization and whitespace removal. The metric excludes
spacing and indentation. The four source files matched the benchmark
SHA-256 hashes. [Source files, credits and licenses](SCREEN_V160_ROUND3_SOURCES.md)

| Recording and time | Source observation |
| --- | --- |
| Flat ODF, 478.400–479.500 s | Parts of the new slide are readable on the room projector by 478.400 s. The full-screen slide appears at 479.500 s. Moving the reference earlier leaves both backends at 154 matches. |
| Flat ODF, 1,357.467 s | The pre-commit script is readable at the cut. The viewport scrolls within the first second while the script remains visible. Scoring the change as a miss accounts for a stricter onset rule. |
| Flat ODF, 316.000–317.000 s | The question slide is visible for exactly one second before the Markdown slide returns. |
| Inkscape, 75.700 s | The status bar shows six paths after ungrouping. The result remains visible for more than one second. |

## Check for missed changes

A separate model pass reviewed 16 forty-second windows, four from each
recording, selected at evenly spaced points using duration alone. The
review used 1,280 samples at 2 Hz and checked native frames where
needed. All 32 clear changes found in those windows matched existing
labels and descriptions within one second. The windows span 640
seconds, or 15.14% of the recordings. Two frozen changes were too close
to a window edge to confirm within it. A third, the Emacs buffer list
at 793.2 s, was recorded as ambiguous because it also serves as a
navigation menu.

The 32 scoring scenarios combine five choices. They count or skip two
partial edits in C/Make (483.593 s and 775.233 s), keep or drop the buffer
list, count the AppImage helper bullet as its own reveal at 499.542 s,
and keep or discount the script hit. Each scenario uses 478.400 s as
the projector onset. Code CER stays the same throughout.

## What the scores cover

On the Inkscape and C/Make software demonstrations alone, recall and
precision were 76.12% and 38.35% for Mac, and 74.63% and 39.68% for
Docker. The pooled scores include both lecture recordings. The
omission check covers sampled windows, so changes elsewhere may still
be missing from the labels. This was an AI-assisted review of the
v1.6.0 round-three annotations. The frozen scores retain their
original references.
