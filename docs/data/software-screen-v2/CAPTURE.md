# Canonical screenshot coverage on development recordings

Each source matches the SHA-256 associated with its labels. The primary metric uses the real source timestamp of each saved screenshot and matches each reference at most once within one second. The interval-start column uses the published boundary metric. Counts and rates cover the full input, with matches scored in the labeled software window where one exists.

9 of 9 measured recordings met the 90% screenshot coverage gate.

| Recording | Screenshot PTS matches | Interval-start matches | Screenshots | Screenshots/min |
| --- | ---: | ---: | ---: | ---: |
| derbeth-sunpinyin | 31/32 → 32/32 | 32/32 → 32/32 | 49 → 49 | 35.26 → 35.26 |
| distrotube-calc-charts | 15/16 → 16/16 | 16/16 → 16/16 | 58 → 60 | 31.64 → 32.73 |
| howard-abrams-eshell | 10/12 → 12/12 | 10/12 → 12/12 | 17 → 19 | 8.03 → 8.98 |
| mucad-parametric-bricks | 60/61 → 59/61 | 60/61 → 61/61 | 239 → 245 | 59.65 → 61.14 |
| ocdp-inkscape | 60/62 → 61/62 | 59/62 → 60/62 | 206 → 209 | 38.47 → 39.03 |
| r02-a04 | 42/67 → 64/67 | 58/67 → 64/67 | 307 → 335 | 15.71 → 17.14 |
| r03-a03 | 40/47 → 44/47 | 42/47 → 44/47 | 145 → 183 | 7.00 → 8.84 |
| software-gimp | 14/19 → 18/19 | 16/19 → 18/19 | 55 → 59 | 16.73 → 17.95 |
| software-live-kotlin | 89/95 → 91/95 | 90/95 → 91/95 | 971 → 976 | 42.65 → 42.87 |

GIMP records a separate screenshot for the floating-selection row at 84.515 s and for the linked 942 × 1416 dimensions at 174.515 s. The resize value at 182.848 s remains unmatched. The 1280 px evidence pass preserved the selected sample indices and source timestamps.

## Capture change isolation

Each replay restores one previous rule. Match counts use screenshot PTS.

| Recording | Candidate | Previous local edit test | Previous representative selection |
| --- | ---: | ---: | ---: |
| mucad-parametric-bricks | 59 | 57 | 60 |
| ocdp-inkscape | 61 | 60 | 60 |
| r02-a04 | 64 | 59 | 44 |
| r03-a03 | 44 | 42 | 42 |
| software-gimp | 18 | 16 | 15 |
| software-live-kotlin | 91 | 91 | 89 |

Restoring the prior dwell deadline loses the GIMP layer row at 84.515 s. Restoring the prior scroll handling loses the Kotlin post-scroll screenshot at 1068.5 s.

The evidence JSON includes the complete canonical onset and screenshot PTS lists, reference matches and misses, and the newly matched and unmatched event times.

[Capture receipt](capture-receipt.json) · [Development sources](development-corpus.json) · [Labels](development-labels.json)

AI-assisted annotations; human review pending.
