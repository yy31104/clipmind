# Minimal candidate visual acceptance

Candidate `7634390d0d82dd862be22cce2d70b9b3973741e5` passed the revised Mac rule and the original Docker rule against v1.6.0 (`02c842b68e46de7ed46b1d8dbf97f5e191d979c5`) on two previously exposed development excerpts.

## Visual boundaries and frame association

Within each backend, all compared runs agreed exactly on ordered canonical state starts and ends, source-capture timestamps, retained JPEG bytes, and information-boundary inclusion decisions. Each frame had one OCR row with matching state ID, OCR ID, and timestamp. The two excerpts had distinct input digests. Each pack had unique frame and OCR record identities, and repeated OCR payloads were compared at every frame where they occurred.

| Excerpt | States and capture times | Canonical boundaries after the initial state | Information boundaries on Mac | Information boundaries on Docker |
| --- | ---: | ---: | ---: | ---: |
| `r02-a02` | 38 | 37 | 22 | 28 |
| `b03` | 54 | 53 | 47 | 50 |

## Literal OCR comparison

Each match requires exact equality of the saved text string and ordered line array, including whitespace. The revised Mac rule accepts a candidate payload if both fields match together in either of the two measured v1.6.0 runs for that same frame. The rule was adopted after the original strict comparison failed and the baseline repeat showed variation. Docker retains strict pairwise equality.

| Comparison | `r02-a02` | `b03` | Result |
| --- | ---: | ---: | --- |
| Mac candidate vs original baseline | 37/38 | 54/54 | Original strict failure |
| Mac candidate vs repeat baseline | 37/38 | 54/54 | Strict mismatch |
| Mac original vs repeat baseline | 36/38 | 54/54 | Baseline variation |
| Mac candidate vs either baseline at each frame | 38/38 | 54/54 | Pass under revised rule |
| Docker candidate vs baseline | 38/38 | 54/54 | Strict pass |

On Mac `r02-a02`, the candidate matched the original baseline at state start `537.966666667 s` (capture `538.0 s`) and the repeat at state start `564.5 s` (capture `565.0 s`). The two baseline texts and line arrays differed at both positions, with byte-identical saved JPEGs across all three runs at each position. The original strict failure and raw evidence remain archived.

## Run provenance

This reassessment reused five completed runs with real Apple Vision OCR on Mac and real Tesseract OCR in the same pinned arm64 Docker image. All five runs exited successfully with zero failed or unfinished OCR calls. The saved run and evidence digests matched the archived comparison records. Fixture bytes and frozen annotations matched across runs, and recorded configuration, dependencies, and tool versions matched within each backend. Runtime manifests matched the tracked Python and web bytes from each exact Git commit.

| Revision | Runtime SHA-256 |
| --- | --- |
| v1.6.0 | `a3364116f5a0c025898508e6dd40fb4bb64f954b522e69f52b92cfcf788ed707` |
| Minimal candidate | `54b682be633cab53b3ab7a3effbe0113572aba221d5e9685da474436b25a8e8f` |
