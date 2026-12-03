# ClipMind facts

ClipMind builds a searchable local pack of timestamped speech, screen text and frames from videos. The web app, CLI, Python SDK, REST API and MCP tools read the same pack. [Usage](USAGE.md) · [Real talk demo](REAL_TALK_DEMO.md)

## Installation

Use the versioned Docker image for a packaged CPU runtime, install the Git tag with `uv tool install` for a native CLI, or clone the source and run `uv sync --frozen --python 3.12` for development. FFmpeg and the platform OCR backend are required for native installs. [Installation commands](INSTALL.md) · [Release downloads](https://github.com/yy31104/clipmind/releases/tag/v1.6.2)

## Measured screen quality

v1.6.0 processed four complete recordings totaling 70 minutes 28 seconds. The table pools 174 annotated changes. The code samples span 15 regions in two recordings, with 1,675 reference characters.

| Backend | Change recall | Boundary precision | Code character error rate |
| --- | ---: | ---: | ---: |
| Mac, Apple Vision | 88.51% | 56.20% | 10.21% |
| Docker, Tesseract | 88.51% | 56.83% | 7.82% |

The first two holdout rounds missed their targets. A single slide talk supplied 69 of the final round’s 174 changes. Software-screen change selection still misses edits and produces extra boundaries. Two independent models supported 172 of the 174 round-three changes and agreed on all 15 code regions after normalization. [Annotation review](HOLDOUT_V160_ROUND3_REVIEW.md) · [Results by recording](SCREEN_QUALITY.md) · [v1.5.0 annotation errata](V150_ERRATA.md)

## Maintenance updates

v1.6.1 kept the web UI responsive during speech and OCR checks and extended the first Vision request deadline to 300 seconds. v1.6.2 updated four Python dependencies and removed pip and uv from the runtime image. The published holdout scores are from v1.6.0. [v1.6.1 notes](releases/v1.6.1.md) · [v1.6.2 notes](releases/v1.6.2.md) · [Known issues](LIMITATIONS.md#known-issues)
