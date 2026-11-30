# Software screen ranking results

The strongest method reached **16.67% weaker-backend recall** with
at least 50% pooled precision on both backends. The next development stage
required 40%. Software-screen ranking remains experimental.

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

Method 1 compares 174 and 179 features on the same folds, each trained on
seven software recording pairs and 21 historical slide pairs. Recurring
views and completed edits raised weaker recall from 14.10% to 16.67%.
Method 2 trains on the same seven software pairs in both arms. It compares
174 rank features with 186 features, including the 12 dense line features.
All software predictions are out of fold. The shared cutoff is chosen on
these development predictions.

The historical software-only control trains on the same base rows as the
Method 2 control in a different order. The seeded forest samples row
positions, so its 20.51% weaker recall and the Method 2 base's 12.18% are
separate deterministic runs. Both Method 2 arms share the same row order.

The line rules emitted 1,392 Mac and 2,039 Docker predictions in the scored
windows. After dispute handling, they matched 120 of 1,356 and 129 of 2,003
charged predictions. At the same raw density, the clock already covered
71.80% and 74.40% of required changes. Appending line features to the forest
reduced the number of matches at the precision floor from 19 to 12 on each
backend. R03 had 245 source sampling gaps longer than 0.75 seconds, leaving
line dwell unverified across those gaps.

Each method has one scored attempt. The Docker launcher pilot exited on
argument parsing before OCR. In the scored experiment each backend made
6,388 OCR calls, reused 401 exact decoded images, and reported zero failures.
The experiment consumed the archived v1.6.0 boundary lists. All 42 timestamp
sequences match the original packs and rank receipts. The optional scripts
leave the production package untouched.

The best eligible recall was below 40%, so this study ended before the
extra development cohort or a fresh holdout. The historic slide regression
and the original 344-label metrics remain in the earlier report.

[Method 1 scores](agreed-screen/context-attempt-1.json) ·
[Method 2 scores](agreed-screen/line-attempt-1.json) ·
[Dense input hashes](agreed-screen/line-inputs.json) ·
[Sampling receipt](agreed-screen/line-sampling-receipt.json) ·
[Archived v1.6.0 boundaries](agreed-screen/default-boundaries.json) ·
[Earlier slide and software metrics](FOLLOW_UP.md)
