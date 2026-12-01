# Software screen ranking results

At the original seed, the best eligible weaker-backend recall was **16.67%**
with at least 50% pooled precision on both backends. Software-screen ranking
remains experimental.

## Source agreement

The eight development recordings contain 156 required events and 40 disputed
markers. Both passes had to describe the same outcome within one second. The
rough timing-only total was 157 and 38. The source frames show two different
font previews in the contested Kotlin pair, so both markers are disputed.
The clarified timing agreement was .831 on Kotlin and .821 on µCAD.
AI-assisted annotations; human review pending.

Required events are scored first using chronological one-to-one onset
matches at ±1 s. Each remaining disputed marker can neutralize at most one
prediction. Disputed markers supply no training targets. A single cutoff
applies to both backends. Each fold holds both runs of one original software
recording together. The clock uses each arm's raw prediction count in each
recording and backend, spaced evenly over the same window and averaged over
256 phases. [Labels, historical replay, and input hashes](agreed-screen/STEP_ZERO.md)

## Development results

Each score is recall / precision. The forest rows use the best shared cutoff
with pooled precision ≥50% on each backend. The fixed rule row shows the
outputs of the single frozen rule set at its measured precision.

| Method | Mac | Docker | Mac clock | Docker clock |
| --- | ---: | ---: | ---: | ---: |
| 1 · Base forest | 14.10% / 55.00% | 14.10% / 55.00% | 1.98% / 7.60% | 2.02% / 7.76% |
| 1 · Context forest | 16.67% / 52.00% | 17.31% / 51.92% | 2.98% / 9.27% | 3.08% / 9.04% |
| 2 · Fixed line rules | 76.92% / 8.85% | 82.69% / 6.44% | 71.80% / 8.25% | 74.40% / 5.79% |
| 2 · Base forest | 12.18% / 51.35% | 12.18% / 54.29% | 2.33% / 9.28% | 2.32% / 9.71% |
| 2 · Line-feature forest | 7.69% / 57.14% | 7.69% / 57.14% | 1.20% / 8.25% | 1.35% / 9.31% |

Method 1 compares 174 and 179 features on the same folds. Both arms train on
seven software recording pairs and 21 historical slide pairs per fold. The
five added features track recurring views and signs of completed edits. At
the original seed, the base forest scored 14.10% weaker recall and the context
forest scored 16.67%.

Method 2 uses the same seven software pairs in the same row order for both
arms. It compares 174 rank features with 186 features, including the 12 dense
line features.
At the original seed, the base forest scored 12.18% weaker recall and the line
forest scored 7.69%, with 19 and 12 matches per backend, respectively. All
software predictions are out of fold. The shared cutoff is chosen on these
development predictions.

The line rules emitted 1,392 Mac and 2,039 Docker predictions in the scored
windows. After dispute handling, they matched 120 of 1,356 and 129 of 2,003
charged predictions. At the same raw density, the clock already covered
71.80% and 74.40% of required changes. R03 had 245 source sampling gaps longer
than 0.75 seconds, leaving line dwell unverified across those gaps.

Each method has one original scored attempt. The Docker launcher pilot exited on
argument parsing before OCR. In the scored experiment each backend made
6,388 OCR calls, reused 401 exact decoded images, and reported zero failures.
The experiment consumed the archived v1.6.0 boundary lists. All 42 timestamp
sequences match the original packs and rank receipts. The optional scripts
leave the production package untouched.

## Seed sensitivity

Each forest arm was rerun with the 20 fixed seeds 1–20 on the same frozen
development inputs and paired folds, using the same cutoff selection. A replay
of the original seed, 20261129, reproduced the four forest scores above. The
table summarizes weaker-backend recall at the 50% pooled precision floor per
backend.

| Forest | Median | Minimum | Maximum |
| --- | ---: | ---: | ---: |
| 1 · Base forest | 14.42% | 12.18% | 19.87% |
| 1 · Context forest | 14.42% | 12.18% | 17.95% |
| 2 · Base forest | 10.90% | 3.21% | 25.00% |
| 2 · Line-feature forest | 7.69% | 4.49% | 25.00% |

Paired differences (augmented forest minus base) ranged from −5.77 to +3.85
percentage points for context and from −20.51 to +12.82 points for line features.
The augmented forest scored higher on 9 of 20 context seeds and 10 of 20 line
seeds. Each original-seed difference falls within its corresponding range.

The earlier software-only control used the same base training rows as Method 2
in a different order. The forest samples row positions, so ordering can change
the fitted trees. Its 20.51% weaker recall falls within the range of Method 2's
base forest across seeds. [Earlier control scores](agreed-screen/forest-control.json)

The highest eligible recall across all seeds was 25.00%, below the 40% gate.
The study ended on the original development cohort, before the next cohort and
a fresh holdout.

[Method 1 scores](agreed-screen/context-attempt-1.json) ·
[Method 2 scores](agreed-screen/line-attempt-1.json) ·
[Dense input hashes](agreed-screen/line-inputs.json) ·
[Sampling receipt](agreed-screen/line-sampling-receipt.json) ·
[Archived v1.6.0 boundaries](agreed-screen/default-boundaries.json) ·
[Earlier slide and software metrics](FOLLOW_UP.md)
