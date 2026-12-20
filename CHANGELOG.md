# Changelog

## Unreleased

- Select transcripts, screen text or quick frames for a batch of links and files. Process jobs sequentially or discard temporary upload copies.
- Group adjacent OCR matches and refresh the search index in one transaction. Keep videos from different servers separate even when their filenames match.
- Export captions, notes and flashcards. Read saved ZIPs in an offline browser.
- Add source builds for Apple Silicon and Windows x64, with a working Vision worker in the Mac app. [Preview guide](docs/FIRST_VIDEO.md)

## v1.6.2

- Update Pillow 12.3.0 → 13.0.0, certifi 2026.7.22 → 2026.11.20, urllib3 2.7.0 → 2.8.0 and filelock 3.32.5 → 4.3.2. The runtime image removes pip and uv after installation. The release notes list all 59 advisory IDs and the copy of the old CA bundle in Python's offline ensurepip wheel.
- Pillow 13 can resize in a different order. Both hashes matched on all 184 saved frames. Scene boundaries, information boundaries and screenshot times matched on two development clips on Mac and Docker. One Mac Vision request timed out. The published holdout scores are from v1.6.0.

[Dependency and regression details](docs/releases/v1.6.2.md)

## v1.6.1

- Settings stays responsive while speech and OCR are checked. Vision can wait up to 300 seconds on its first request.
- On macOS 27.2 (26B123), nine v1.6.0 Vision requests timed out. The candidate passed all nine. First requests took 30.83, 29.86, 30.22 seconds; the other six took 0.03 seconds each.
- Those six groups used renamed Python executables with new app identities (one-minute load 25.46–39.68). Reboot behavior remains untested. Vision can read the same image differently across runs, including in v1.6.0.
- On Mac, the slowest health and jobs responses went from 25.525/25.525 seconds to 0.026/0.026 seconds (candidate load 22.01–32.62). Docker took 0.018/0.018 seconds.
- Change selection in software screen recordings remains experimental.

[Vision repeat results](docs/data/v161-vision-variance.json).

## v1.6.0

- Rank information changes separately from retained screenshots and show them in the frames view.
- Improve OCR on dark code panels and light overlays, and keep complete screen states available for search.

## v1.5.0

- Compare each screen state with the last information screen; speaker, camera, pointer and transition states stay saved but are typed separately instead of counting as new information.
- Keep trailing code comments in line order, recover thin small text missed by high-contrast preparation on Mac, and binarize dark code panels inside light slides for Tesseract.
- Move the used v1.4.0 holdout to development with a corrected label copy, freeze a new three-talk holdout before code changes, and publish its single-campaign results and a blank review package.

## v1.4.0

- Retain settled progressive builds with actual screenshot times and distinguish supported speaker motion from information changes.
- Improve code contrast, small-text recognition and reading order; bound native OCR worker health, cancellation and shutdown.
- Detect speech language automatically, prefer English first in multilingual Tesseract defaults, and show an analysis-time range.
- Publish development ablations, a frozen full-talk holdout, CPU Docker measurements, default-tool comparisons and editable annotation review packs.


## v1.3.0

Changes since `v1.2.0`. Downloads are on the [GitHub release](https://github.com/yy31104/clipmind/releases/tag/v1.3.0).
See the [release notes](docs/releases/v1.3.0.md) for evidence and limitations.

### Added

- Adapter-owned source identity, an acquisition engine with per-source success
  memory, structured failure classification and an offline adapter conformance
  kit.
- Persistent acquisition ownership and cleanup retries after interrupted work,
  plus a bounded metadata-probe API that explains local resource-limit refusals
  separately from source unavailability.
- A temporary Chrome browser-session fallback for Douyin when ordinary
  acquisition fails; requested-video identity and cancellation are checked.
- Recoverable multi-select removal of terminal tasks and Library versions,
  reading-oriented results, complete-frame browsing, compact reading exports,
  aligned Library cards and a return-to-top control.
- A real public-talk search demonstration, a recorded AI-agent MCP session,
  and a reproducible ten-talk excerpt evaluation with source-bound annotations.
- Version-pinned GitHub installation, a frozen-lock Docker build and versioned
  GHCR publication workflow for Linux amd64/arm64. Python release wheels,
  source distributions and checksums remain part of the release workflow.

### Fixed

- Bilibili part identity and cache reuse: an unspecified-part result cannot
  satisfy a different explicit-part request; same canonical URL results retain
  valid downloader-resolved IDs.
- Spawned-tool shutdown, repeated cancellation, cleanup ownership boundaries,
  failed-removal index restoration and restart cleanup retries.
- Apple Vision parameter compatibility on current macOS, explicit OCR-failure
  warnings and a guarded tool for refreshing OCR/reading previews in old packs.
- Silence-hallucination guards for local ASR. Real portable-Whisper decoding
  exposed an empty-alignment incompatibility; dependencies pin the immutable
  official upstream fix rather than hiding the failure.
- The low-contrast synthetic Linux OCR fixture and its real Tesseract CI gate;
  the four-label assertion is preserved. The original failed measurements
  remain available.

### Boundaries

- No new social-platform adapter is promoted to verified support. See
  [platform evidence](docs/PLATFORMS.md).
- The ten-talk benchmark compares predictions with model-assisted annotations
  and publisher captions. These references have no independent human grading.
  Complete packs can still contain transcription or frame selection errors.
- Temporary acquisition media are cleaned; saved results, exported ZIPs and
  model caches remain. Library removal moves data to `.trash` and does not
  itself free disk space.
- No PyPI publication, signed/notarized macOS installer or hosted service is
  introduced. The PyPI name `clipmind` belongs to another project.
