# Software screen ranking

The capture update kept a screenshot within one second of at least 90%
of annotated changes in each of 32 development recordings. The screen
ranker still missed too many of those changes. None of the three fitted
models qualified for a new holdout. [Capture results](CAPTURE-TIMED.md)

Eight development videos contributed 344 scored changes per backend.
Each fold held out a full recording from both backends. The shared cutoff
was selected on the out-of-fold predictions, so these are development
estimates. Separate receipts preserve all three attempts for
[the first capture revision](rank-development-b48f267.json) and
[the timed capture revision](rank-development-dad771a.json).

| Capture revision and ranker | Mac recall | Mac precision | Docker recall | Docker precision |
| --- | ---: | ---: | ---: | ---: |
| First revision, existing ranker | 239/344 (69.48%) | 239/523 (45.70%) | 231/344 (67.15%) | 231/509 (45.38%) |
| Timed revision, existing ranker | 230/344 (66.86%) | 230/513 (44.83%) | 227/344 (65.99%) | 227/504 (45.04%) |
| Timed revision, logistic | 135/344 (39.24%) | 135/213 (63.38%) | 142/344 (41.28%) | 142/231 (61.47%) |
| Timed revision, forest | 131/344 (38.08%) | 131/219 (59.82%) | 120/344 (34.88%) | 120/203 (59.11%) |
| Timed revision, pairwise | 114/344 (33.14%) | 114/176 (64.77%) | 135/344 (39.24%) | 135/208 (64.90%) |

The fitted rows maximize the weaker backend's recall while requiring at
least 55% precision on each backend and 40% on each recording. The
development recall target is 88%. The existing ranker rows use its
production decisions and fall below the precision requirement.

In a Mac timing diagnostic, reference-aware selection could match
331/344 events while keeping the one-second spacing. At the precision
floor, 128 of 154 misses in the Mac-only pairwise fit still had an
eligible frame that scored below the cutoff. A repeated rendered title
scored above 0.98. A visible completed editor line scored 0.18, while
an unfinished keystroke scored 0.81. The current features struggle to
distinguish repeated views and intermediate edits from new outcomes.

## Code OCR

| Recording | Characters | Mac errors, first and timed | Docker errors, first and timed |
| --- | ---: | ---: | ---: |
| Kotlin | 467 | 157 | 160 |
| µcad | 3,150 | 102 | 125 |
| GCC and Emacs | 700 | 46 | 84 |
| Eshell | 252 | 50 | 80 |
| Total | 4,569 | 355 (7.77%) | 449 (9.83%) |

Both backends meet the 12% pooled development CER target on these inputs.
Kotlin's parameter hints and small glyphs are still hard to separate from
literal code. Several µcad references have a retained screenshot from
an earlier typing state. The sampled code gutters stayed outside their
regions. Eshell's split pane kept legitimate numeric prefixes, while a
visible result line had no OCR box. In two GCC regions, both engines had
already read the right text as part of a longer line. Selecting by word
geometry recovered all 39 reference characters in a targeted diagnostic.
The benchmark totals still use the original layout scoring.
[Word geometry diagnostic](ocr-word-geometry-diagnostic.json)

SunPinyin is silent and completed OCR and visual extraction on both
backends. The first Docker run retained one timeout outside the
annotated code regions. The timed Docker run had zero OCR timeouts.

No fitted model was promoted. The 21 recovered slide controls are
included in the capture results. The full slide ranking regression and
fresh holdout remain unrun. [Earlier holdout outcomes](prior-panels.json)

AI-assisted annotations; human review pending.
