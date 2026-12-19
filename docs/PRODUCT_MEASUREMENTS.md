# How often does a search find the right moment?

**18 of 20** scripted targets appeared among the first three jumps, up from **14 of 20**. The first jump was correct for 13 of 20 in both runs. Identical OCR lines from consecutive frames could occupy every jump. The new list collapses repeats within five seconds of the first displayed match. Raw evidence and the recording score stay intact.

| Search mode | First hit, before → after | First three | Mean reciprocal rank |
| --- | ---: | ---: | ---: |
| Speech | 9 → 9 | 10 → 10 | .475 → .475 |
| Screen | 6 → 6 | 6 → 9 | .3125 → .3875 |
| Both | 13 → 13 | 14 → 18 | .6875 → .7875 |

Four scripts were used for development and four for evaluation. Each mode uses the same 20 positive intents. The combined list missed two of ten screen-only targets, down from five. One of five negative queries still jumped to an OCR error. Check numbers against the frame.

The [original decision](data/timestamp-search/decision-lock.json) predates the held run. The comparison used base `2754e29` and the search change ported in `7dc9210`. These generated cards and scripted transcripts test retrieval. They do not measure real users, extraction accuracy or the later cache changes. The [real talk demonstration](REAL_TALK_DEMO.md) and [screen benchmark](SCREEN_QUALITY.md) measure different things.

[Method](TIMESTAMP_SEARCH.md) · [Per query](data/timestamp-search/BY_CASE.md) · [All splits](data/timestamp-search/summary.csv) · [Raw reports](data/timestamp-search/) · [Score checks](data/timestamp-search/score-audit.json)

## Query time

The short scripted index ran in under a millisecond at warm p95 for both combined runs (0.4482 → 0.5962 ms). This lookup alone became slower. The library also has to discover packs and synchronize SQLite.

On a larger generated library, cached SDK searches now skip parsing unchanged JSONL. A change to the source, manifest, transcript or OCR file invalidates its fingerprint. On an M4 Pro, 24 packs with 400 transcript and 400 OCR rows each returned identical hit hashes. One cold call and 30 warm calls per version:

| SDK search | First call | Warm median | Warm p95 |
| --- | ---: | ---: | ---: |
| [Before](data/timestamp-search/search-before.json) | 66.47 ms | 35.65 ms | 38.85 ms |
| [After](data/timestamp-search/search-final.json) | 87.27 ms | 23.08 ms | 30.74 ms |

Run `python -m scripts.measure_product`. The first call includes index construction. It regressed in this run. Timing depends on filesystem caches and concurrent work.

## How much work do the checkboxes skip?

One 22.4-second generated clip, four repeating slides and local synthesized English speech. Each row used a fresh Python process on the same Mac, with cached model files and default MLX Whisper and Apple Vision. Runs are listed in order.

| Output | Seconds | Main process peak RSS (MiB) | Pack bytes | Speech segments | OCR records |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Everything](data/timestamp-search/extract-all.json) | 22.37 | 748.69 | 204,493 | 4 | 12 |
| [Speech](data/timestamp-search/extract-speech.json) | 4.99 | 1,824.64 | 13,915 | 4 | 0 |
| [Quick frames](data/timestamp-search/extract-frames.json) | 0.15 | 182.05 | 139,143 | 0 | 0 |
| [On-screen text](data/timestamp-search/extract-ocr.json) | 2.38 | 288.56 | 198,688 | 0 | 12 |

Quick frames kept 10 images. The full path kept 12 visual states but selected no previews for these sparse slides. Speech-only wrote a smaller pack and had a higher measured peak RSS. The measurement excludes worker processes, GPU allocations and source media. One run per mode cannot isolate cache warmup or guarantee resource savings.

Run `python -m scripts.measure_product --video recording.mp4` in a fresh process for each selection. Add `--output speech`, `--output frames` or `--output ocr`. The RSS probe uses the Unix resource module. For an end-to-end loopback test of two distinct URLs, a duplicate, a local upload and three downloads, run `python -m scripts.check_batch_ui --out build/checks` with Chrome, FFmpeg and OCR installed.
