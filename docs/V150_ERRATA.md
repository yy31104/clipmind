# v1.5.0 benchmark errata

## Holdout annotation coverage

Visual review of the one-second source contact sheets covered 16 of 16 COSCUP 2022 sheets, 3 of 31 PyCon Taiwan 2024 sheets, and 3 of 23 FOSDEM 2026 sheets. Review of the remaining material used pixel-change lists and before-and-after stills. The FOSDEM code reference around 400 seconds remains unverified against a zoomed source frame. These limits apply to the original annotations used in the [published v1.5.0 results](SCREEN_QUALITY_V150.md).

## Development attribution

Visual review covered 11 of the 42 development boundary contact sheets. Coverage for the layout category was zero. The boundary causes are group-level estimates based on measured signals, recording type, and the reviewed sheets. Code error causes were assigned from the scored OCR output and a subset of the source images. [Boundary attribution](data/v150-development-boundary-attribution.json) · [Code attribution](data/v150-development-code-attribution.json)

## Execution

The first native macOS development candidate run hung and was terminated. The repeat completed and supplied the reported development results. Each holdout path completed its single attempt. The cause of the long Docker wall time is unverified, including whether the host slept. Per-recording times use a monotonic clock. [Execution record](data/v150-holdout-execution.json)

## Regression check

On 13 original development inputs, the restored image-only check kept the same boundary classification for all 990 retained states when replayed with fixed frames and Vision OCR. Recall remained 126/138 (91.30%) and precision remained 126/279 (45.16%). [Replay counts](data/v150-errata-development-replay.json)

AI-assisted annotations; human review pending.
