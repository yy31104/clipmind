# Canonical screenshot coverage on development recordings

Each source matches the SHA-256 associated with its labels. The primary metric uses the real source timestamp of each saved screenshot and matches each reference at most once within one second. The interval-start column uses the published boundary metric. Counts and rates cover the full input, with matches scored in the labeled software window where one exists.

All 32 recordings met the 90% screenshot coverage gate. Matches increased
from 806/1,141 to 1,114/1,141 over 398 minutes. Screenshot density increased
from 17.12 to 18.46 per minute. The intermediate revision matched 1,084
changes at 17.65 screenshots per minute.

| Recording | Screenshot PTS matches | Interval-start matches | Screenshots | Screenshots/min |
| --- | ---: | ---: | ---: | ---: |
| 39c3-1317 | 9/10 → 10/10 | 10/10 → 10/10 | 48 → 52 | 16.00 → 17.33 |
| 39c3-1508 | 12/16 → 16/16 | 15/16 → 16/16 | 53 → 61 | 17.67 → 20.33 |
| 39c3-1611 | 11/12 → 12/12 | 12/12 → 12/12 | 81 → 82 | 27.00 → 27.33 |
| 39c3-1979 | 3/3 → 3/3 | 3/3 → 3/3 | 33 → 41 | 11.00 → 13.67 |
| 39c3-1989 | 4/4 → 4/4 | 4/4 → 4/4 | 46 → 58 | 15.33 → 19.33 |
| 39c3-2274 | 5/5 → 5/5 | 5/5 → 5/5 | 45 → 49 | 15.00 → 16.33 |
| 39c3-2372 | 9/10 → 10/10 | 10/10 → 10/10 | 72 → 75 | 24.00 → 25.00 |
| b01 | 43/53 → 53/53 | 53/53 → 53/53 | 641 → 656 | 34.81 → 35.63 |
| b02 | 56/75 → 68/75 | 65/75 → 67/75 | 827 → 866 | 40.79 → 42.72 |
| b03 | 5/48 → 45/48 | 47/48 → 48/48 | 54 → 82 | 2.63 → 4.00 |
| b04 | 25/35 → 34/35 | 34/35 → 34/35 | 270 → 286 | 12.86 → 13.62 |
| coscup2020-python | 6/25 → 25/25 | 25/25 → 25/25 | 221 → 252 | 13.81 → 15.75 |
| coscup2022-govdata | 41/50 → 47/50 | 47/50 → 47/50 | 471 → 505 | 29.44 → 31.56 |
| derbeth-sunpinyin | 31/32 → 32/32 | 32/32 → 32/32 | 49 → 51 | 35.26 → 36.70 |
| distrotube-calc-charts | 15/16 → 16/16 | 16/16 → 16/16 | 58 → 61 | 31.64 → 33.27 |
| enthusiasticon-shell | 19/32 → 32/32 | 30/32 → 30/32 | 108 → 126 | 6.35 → 7.41 |
| fosdem2026-synctest | 20/45 → 45/45 | 45/45 → 45/45 | 98 → 111 | 4.34 → 4.91 |
| howard-abrams-eshell | 10/12 → 12/12 | 10/12 → 12/12 | 17 → 19 | 8.03 → 8.98 |
| mucad-parametric-bricks | 60/61 → 59/61 | 60/61 → 61/61 | 239 → 248 | 59.65 → 61.89 |
| ocdp-inkscape | 60/62 → 61/62 | 59/62 → 60/62 | 206 → 211 | 38.47 → 39.40 |
| pycontw2024-observability | 61/87 → 86/87 | 85/87 → 85/87 | 561 → 633 | 18.24 → 20.58 |
| r02-a01 | 8/23 → 23/23 | 23/23 → 23/23 | 87 → 94 | 6.93 → 7.49 |
| r02-a02 | 7/22 → 22/22 | 22/22 → 22/22 | 40 → 42 | 2.21 → 2.32 |
| r02-a03 | 17/27 → 27/27 | 27/27 → 27/27 | 602 → 646 | 23.53 → 25.25 |
| r02-a04 | 42/67 → 65/67 | 58/67 → 64/67 | 307 → 339 | 15.71 → 17.34 |
| r03-a01 | 14/38 → 38/38 | 38/38 → 38/38 | 180 → 215 | 7.48 → 8.93 |
| r03-a02 | 19/20 → 20/20 | 20/20 → 20/20 | 103 → 113 | 24.27 → 26.63 |
| r03-a03 | 40/47 → 44/47 | 42/47 → 44/47 | 145 → 186 | 7.00 → 8.98 |
| r03-a04 | 31/69 → 69/69 | 69/69 → 69/69 | 81 → 86 | 3.78 → 4.01 |
| software-gimp | 14/19 → 18/19 | 16/19 → 18/19 | 55 → 63 | 16.73 → 19.17 |
| software-live-kotlin | 89/95 → 92/95 | 90/95 → 91/95 | 971 → 991 | 42.65 → 43.52 |
| wikimania-wikipie | 20/21 → 21/21 | 21/21 → 21/21 | 36 → 38 | 5.14 → 5.43 |

GIMP records a separate screenshot for the floating-selection row at 84.515 s and for the linked 942 × 1416 dimensions at 174.515 s. The resize value at 182.848 s remains unmatched. The 1280 px evidence pass preserved the selected sample indices and source timestamps.

The final change preserves one earlier screenshot within a qualifying interval alongside a delayed settled screenshot. The source sampling rate stays at 2 Hz. On the two remaining Round 1 failures, EmacsConf b02 improved from 66/75 to 68/75 at 42.23 to 42.72 screenshots/min, and WordCamp b03 from 28/48 to 45/48 at 2.83 to 4.00 screenshots/min.

## Capture change isolation

Each replay restores one previous rule in the first capture revision. Match counts use screenshot PTS.

| Recording | First capture revision | Previous local edit test | Previous representative selection |
| --- | ---: | ---: | ---: |
| mucad-parametric-bricks | 59 | 57 | 60 |
| ocdp-inkscape | 61 | 60 | 60 |
| r02-a04 | 64 | 59 | 44 |
| r03-a03 | 44 | 42 | 42 |
| software-gimp | 18 | 16 | 15 |
| software-live-kotlin | 91 | 91 | 89 |

Restoring the prior dwell deadline loses the GIMP layer row at 84.515 s. Restoring the prior scroll handling loses the Kotlin post-scroll screenshot at 1068.5 s.

The evidence JSON includes the complete canonical onset and screenshot PTS lists, reference matches and misses, and the newly matched and unmatched event times.

[Full timed capture receipt](capture-timed-witness-receipt.json) · [Previous capture revision](CAPTURE.md) · [Original media inventory](historical-input-inventory.json)

AI-assisted annotations; human review pending.
