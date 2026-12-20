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

The table above is the first cache-only implementation. A second change refreshes the whole library in one SQLite transaction. The [first run](data/timestamp-search/search-session.json) took 52.04 ms to build and query the index, then 7.73 ms at the warm median.

We repeated the comparison in four pairs, switching which build ran first in each pair. The baseline uses the retrieval change in `7dc9210` without caching. Each of the eight processes started with a new library and ran one initial query plus 30 warm queries. All eight hit lists had the same SHA-256. These are medians of the four measurements in each column. [All 248 calls](data/timestamp-search/search-pairs.json)

| 24 packs, 19,200 rows | Build & search | Warm median | Warm p95 |
| --- | ---: | ---: | ---: |
| Original sync | 71.96 ms | 35.83 ms | 42.68 ms |
| Cached, batched sync | 47.62 ms | 6.64 ms | 8.92 ms |

The browser now fetches a cover and counts for each card. The detail view requests the full job only when opened. Run `python -m scripts.measure_product --listing` to serialize 24 synthetic jobs with 400 states each. The [summary measurement](data/timestamp-search/listing-v14.json) used 11,559 bytes of JSON instead of 2,759,583. Peak Python allocations during serialization fell from 5,538,392 to 34,857 bytes. This covers serialization alone. [Earlier run](data/timestamp-search/library-cards.json)

## Quick frames on a 16-minute talk

Quick frames captured **23 of 23 distinct labeled pages**, up from **15 of 23**.
Counting repeat visits, coverage rose from **16/25 to 24/25**. The title
flashed back for one second at 15:01 between two samples. Both runs missed it.

| Same local input, frames only | Samples | Saved JPEGs | JPEG bytes |
| --- | ---: | ---: | ---: |
| Fixed cap of 24 (`44aa0cc`) | 240 | 24 | 381,727 |
| Duration-based cap of 97 | 240 | 63 | 1,033,060 |

This is a development check of page presence, not change detection within
one second. Both runs skipped OCR and speech. The deduplicator kept 63
states, including some speaker views and near-duplicates. Keeping them
all used more disk space.

[Source](https://commons.wikimedia.org/wiki/File:OSMxWikidata_COSCUP_2020_04.webm)
by Mok, Wikidata Taiwan, COSCUP 2020, [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).
The existing [annotations](data/v140-holdout-labels.json) mark 25 slide visits
in `coscup2020-python`, including a second visit to the title and closing slides.
We counted image timestamps from each onset up to the next, excluding the
blank projector at 47–49 s and the desktop from 933 s. We also checked
the retained frames against a contact sheet. This does not measure text legibility.
Use `python scripts/check_quick_frames.py BEFORE_PACK AFTER_PACK` with
frames-only packs from the [same input](data/quick-frames-coscup.json).
The script checks its SHA-256 against the label file.

### Waiting for a long job

The first full run from the mounted Mac app stopped when a progress request
exceeded the test client's ten-second timeout. The next run allowed the
request to finish. Preview selection took 10.52 s and held up the server.
Deduplication and preview analysis now run off the server loop. Cancellation
waits for readers to finish before deleting their input files.

| Same COSCUP upload | Wall time | Slowest job status request | Status requests |
| --- | ---: | ---: | ---: |
| Full, synchronous preview | 73.63 s | 10.226 s | 62 |
| Full, background preview | 77.02 s | 0.3093 s | 77 |
| Quick frames, background deduplication | 7.16 s | 0.0088 s | 8 |

Both full runs kept the same 221 image timestamps, 221 OCR records and 305
speech segments. We measured one completed run per row on an M4 Pro.
The later build also disabled two optional OpenCV build dependencies.
The interface responded sooner but total extraction time did not improve.
[Per-request times and timestamp checksums](data/coscup-desktop.json)

## Public links

A Chrome batch on macOS with yt-dlp 2026.8.19 and browser cookies disabled produced three ZIPs in 4.61 seconds. The input was two public direct links, a duplicate of the first link and a temporary upload of the local sample deck. The repeat produced no extra job. Each run used **Quick frames** and **Process one video at a time**. [Both runs](data/timestamp-search/public-links.json)

| Input | Direct file | Page URL for the same clip |
| --- | --- | --- |
| [MDN flower MP4](https://interactive-examples.mdn.mozilla.net/media/cc0-videos/flower.mp4) | 3 images | [HTML example](https://interactive-examples.mdn.mozilla.net/pages/tabbed/video.html) failed with `link_unavailable` |
| [OJjnr’s Elephant WebM](https://upload.wikimedia.org/wikipedia/commons/7/74/Elephant.webm) | 3 images | [Wikimedia Commons](https://commons.wikimedia.org/wiki/File:Elephant.webm) produced 3 images |
| Local sample upload | 4 images | 4 images |

The page run changed only the two links. yt-dlp reported an unsupported URL for the MDN code example. The other jobs finished. Both batches left the local file intact and no temporary media in the job directories. The two public clips are [CC0](https://creativecommons.org/publicdomain/zero/1.0/). The checks cover acquisition and ZIP integrity. They skip transcription and OCR and do not establish platform-wide support.

## How much work do the checkboxes skip?

One 22.4-second generated clip, four repeating slides and local synthesized English speech. Each row used a fresh Python process on the same Mac, with cached model files and default MLX Whisper and Apple Vision. Runs are listed in order.

| Output | Seconds | Main process peak RSS (MiB) | Pack bytes | Speech segments | OCR records |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Everything](data/timestamp-search/extract-all.json) | 22.37 | 748.69 | 204,493 | 4 | 12 |
| [Speech](data/timestamp-search/extract-speech.json) | 4.99 | 1,824.64 | 13,915 | 4 | 0 |
| [Quick frames](data/timestamp-search/extract-frames.json) | 0.15 | 182.05 | 139,143 | 0 | 0 |
| [On-screen text](data/timestamp-search/extract-ocr.json) | 2.38 | 288.56 | 198,688 | 0 | 12 |

This first run caught duplicate JPEGs. Quick frames now use one file per image for both viewing and export. The same 10 frames took [85,609 bytes](data/timestamp-search/quick-reuse.json) after the change. The full path kept 12 states and selected no previews for these sparse slides.

### Repeated measurements

We rotated the four modes so each went first once. Each selection ran in a fresh process. The [first series](data/timestamp-search/extraction-matrix.json) preceded the selective pack format. Its medians were 6.19 s for full extraction and 4.64 s for speech. The table shows the [second series](data/timestamp-search/extraction-matrix-v14.json) with the final pack format. Each cell reports a median over four runs.

| Mode | Seconds | Main process peak RSS (MiB) | Pack (KiB) |
| --- | ---: | ---: | ---: |
| Everything | 5.365 | 1,800.5 | 199.7 |
| Transcript only | 3.890 | 1,874.6 | 13.6 |
| Quick frames | 0.140 | 155.6 | 83.7 |
| Screen text only | 2.275 | 269.9 | 194.1 |

Speech-only skipped image work and wrote a much smaller result. Its main-process peak RSS was higher in both series. These figures exclude worker RSS, GPU allocations and source bytes. One short generated video with cached weights is a poor predictor of long recordings on other computers.

The same fixture also went through all seven checkbox combinations and three ZIP profiles. All [21 archives](data/timestamp-search/output-archives.json) passed manifest and CRC checks and opened in the offline reader. The test checks skipped channels, the transcript count and image decoding where images exist.

Run the repeated comparison with `python -m scripts.measure_product --video recording.mp4 --compare-modes`. For the ZIP check, install `jsonschema` in the test environment and run `python -m scripts.check_output_roundtrip --video recording.mp4 --out build/archives.json`. Use a short local video with speech and readable screen text.

Run `python -m scripts.measure_product --video recording.mp4` in a fresh process for each selection. Add `--output speech`, `--output frames` or `--output ocr`. The RSS probe uses the Unix resource module. For an end-to-end loopback test of two HTTP origins serving different videos with the same filename, a duplicate, a temporary upload and three search export formats, run `python -m scripts.check_batch_ui --out build/checks` with Chrome, FFmpeg and OCR installed.
