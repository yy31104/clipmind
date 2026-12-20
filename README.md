# ClipMind

![Python](https://img.shields.io/badge/Python-3.12-2E7D6E?style=flat-square&labelColor=25292E)
[![CI](https://github.com/yy31104/clipmind/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/yy31104/clipmind/actions/workflows/tests.yml?query=branch%3Amain)

ClipMind finds the moment a word was spoken or appeared on screen. It transcribes the audio, reads text from video frames and saves a searchable index on your machine.

Open a local file or a supported video link in the web app. Search for a phrase, inspect the matching frame and jump to the timestamp. Python, CLI, REST and MCP clients can query the same index.

[Try the Xous demo](site/index.html) · [First video](docs/FIRST_VIDEO.md) · [Run locally](#run-locally) · [Measured quality](docs/SCREEN_QUALITY.md) · [MCP demo](docs/REAL_TALK_DEMO.md#a-real-agent-used-the-mcp-tools) · [Docs](#docs)

![Search a real Xous talk and jump to the corresponding code slide](docs/images/real-talk-search.gif)

Search for **“a string that is moved”** to jump to **12:01** and see the matching slide on Rust ownership.
The 39-minute recording took 6 minutes and 8 seconds to process on an Apple M4 Pro. The linked demo also shows how an MCP client found the matching slide using the local index. [Source, attribution, captured calls and reproduction](docs/REAL_TALK_DEMO.md).

In **Frames**, choose **Information changes** to browse the marked changes.
All retained frames stay available, and search still uses their recognized text.

## Try the preview

Open [site/index.html](site/index.html) in a local checkout. Search `borrow` in the Xous talk, then switch between **Screen** and **Speech**. The first result points to code at 11:54. The speaker explains it a few seconds later. Search works offline. Press Play to stream from CCC, or [build a self-contained copy](docs/FIRST_VIDEO.md#build-the-static-demo) with a 36-second clip. The [offline reader](site/reader.html) also opens a saved ClipMind ZIP.

In the [source build](docs/FIRST_VIDEO.md), paste several links and drop files into the same batch. Choose speech, screen text, quick frames or all three. Process one recording at a time and discard upload copies to save disk space. Save transcripts as TXT, SRT or WebVTT and export search results to Obsidian, Anki or JSON. These controls are newer than v1.6.2.

On four scripted test lessons, the intended moment landed in the first three jumps for **18 of 20** queries, up from 14. First-hit accuracy stayed at 13 of 20. [Results and limits](docs/PRODUCT_MEASUREMENTS.md)

[Desktop previews](docs/DESKTOP_PREVIEW.md) · [Roadmap](ROADMAP.md) · [Contribute](CONTRIBUTING.md)

## Screen recognition results

The v1.6.0 benchmark covers four held-out public talks in English, Mandarin and German (70 minutes total). Each backend ran once. The [label review](docs/HOLDOUT_V160_ROUND3_REVIEW.md) describes the model-assisted reference labels and sensitivity checks.

| Backend | Change recall | Boundary precision | Code character error rate |
| --- | ---: | ---: | ---: |
| Mac: MLX + Vision | 154/174 (88.51%) | 154/274 (56.20%) | 171/1675 (10.21%) |
| Docker CPU: faster-whisper + Tesseract | 154/174 (88.51%) | 154/271 (56.83%) | 131/1675 (7.82%) |

Rapid screen changes in software tutorials are harder to separate. On eight development recordings the detector fell short of the target metrics.

The scores pool all four recordings. Inkscape and C/Make still produced extra
boundaries. [Per-recording results and earlier rounds](docs/SCREEN_QUALITY.md).

## How it works

1. [sources/registry.py](clipmind/sources/registry.py) selects a source adapter; [acquisition.py](clipmind/acquisition.py) acquires media in a temporary directory.
2. [preflight.py](clipmind/preflight.py) estimates the work before [pipeline.py](clipmind/pipeline.py) starts speech and visual processing.
3. [asr.py](clipmind/asr.py), [ocr.py](clipmind/ocr.py), and [visual_states.py](clipmind/visual_states.py) extract timestamped speech, text, and visual changes.
4. [evidence.py](clipmind/evidence.py) writes the pack and its completion manifest; [index.py](clipmind/index.py) builds a searchable SQLite index.
5. [server.py](clipmind/server.py), [cli.py](clipmind/cli.py), [sdk.py](clipmind/sdk.py), and [mcp.py](clipmind/mcp.py) expose the saved evidence.

The full frame set is retained separately from the smaller reading preview. The completion manifest is written last; interrupted jobs remain visible after restart.

## Project layout

| Path | What | Start here |
| --- | --- | --- |
| `clipmind/` | Acquisition, extraction, storage, and interfaces | [pipeline.py](clipmind/pipeline.py) |
| `clipmind/web/` | Browser interface | [app.js](clipmind/web/app.js) |
| `schemas/` | Evidence Pack format | [JSON Schema](schemas/evidence-pack-v1.schema.json) |
| `tests/` | Offline lifecycle, API, and extraction checks | [test_pipeline.py](tests/test_pipeline.py) |
| `scripts/` | Installation, local samples, and measurement tools | [evaluate_silent_slides.py](scripts/evaluate_silent_slides.py) |
| `docs/` | Installation, usage, architecture, and privacy | [Usage](docs/USAGE.md) |

## Run locally

With Docker installed, one command starts the app with FFmpeg, Tesseract and
portable speech recognition included:

```bash
docker run --rm -p 127.0.0.1:8420:8420 -v clipmind-data:/data ghcr.io/yy31104/clipmind:v1.6.2
```

Open [127.0.0.1:8420](http://127.0.0.1:8420), paste a link or upload a local
video, then search its saved evidence in Library. No ClipMind account or paid
API key is required. Speech models download on first use. Docker uses the CPU;
its image does not include Chrome for Douyin's browser fallback.

For native Apple Silicon acceleration, or an existing Python setup, install
[uv](https://docs.astral.sh/uv/), Git and FFmpeg first (Linux/Windows also need
Tesseract), then run:

```bash
uv tool install --python 3.12 git+https://github.com/yy31104/clipmind.git@v1.6.2
```

Start with `clipmind doctor`, then `clipmind serve`. Speech language is detected
automatically. Set `CLIPMIND_ASR_LANGUAGE=en` (or another language code) to override it.
The PyPI package called `clipmind` belongs to another project; use the GitHub
command above. [Platform setup, updates and Docker persistence](docs/INSTALL.md).

Temporary source media is cleaned after processing; saved screenshots,
transcripts and model weights remain. Removing packs in the UI moves them to
`.trash`, which still occupies disk space. The Docker named volume persists
across restarts. Review [privacy](docs/PRIVACY.md) before using browser cookies.

## Develop and reproduce

```bash
git clone https://github.com/yy31104/clipmind.git
cd clipmind
uv sync --frozen --python 3.12
uv pip install -r requirements-test.txt -r scripts/requirements-eval.txt
```

Offline checks take about a minute locally:

```bash
make test
make eval-synthetic
```

The synthetic slide test passed with both macOS Vision and Linux Tesseract. See the [Linux fixture repair](docs/BENCHMARK.md#synthetic-silent-slides-on-linux-with-tesseract) and [real Whisper comparison](docs/BENCHMARK.md#real-whisper-three-setting-comparison) for results and limits.

## Design notes

Speech and visual processing run separately, then join at pack creation. This preserves screen text that was never spoken and keeps a usable record when one recognition provider is unavailable.

The full frame set and the reading preview serve different purposes. Preview selection changes what a reader sees first while the original retained frames remain addressable by timestamp.

Evidence Pack files are the source of truth. The search index can be rebuilt, and the same saved pack is available through every interface. See the [format](docs/EVIDENCE_PACK.md) and [architecture](docs/ARCHITECTURE.md).

## Limits

- Source sites can reject downloads, change their responses, or remove media. Browser cookies are optional and grant access to the configured cookie store; see [privacy](docs/PRIVACY.md).
- OCR, speech recognition, and preview selection can miss information. Full packs contain states retained by sampling and deduplication; brief changes can be missed. The retained set is uncapped, so long videos can require substantial time and disk space.
- Check [source support](docs/PLATFORMS.md) before relying on extraction from a particular site.
- Selective extractions use Evidence Pack 1.4.0. Open them with this preview. Full extractions still use 1.3.0.
- The web server has no authentication and binds to loopback by default. Keep it local; share exported packs only after reviewing their contents.

## Releases

The stable release is [v1.6.2](https://github.com/yy31104/clipmind/releases/tag/v1.6.2). [Bug reports](https://github.com/yy31104/clipmind/issues) and [private security reports](https://github.com/yy31104/clipmind/security/advisories/new) are welcome.

## Docs

- [First video and offline reader](docs/FIRST_VIDEO.md) · [Search and performance](docs/PRODUCT_MEASUREMENTS.md) · [First-use study](docs/USER_TEST.md)
- [Project facts and known issues](docs/FACTS.md)
- [Installation and platform setup](docs/INSTALL.md)
- [CLI, SDK, REST, and MCP usage](docs/USAGE.md)
- [Real talk demo and MCP question answering](docs/REAL_TALK_DEMO.md)
- [Screen quality: development and holdout results](docs/SCREEN_QUALITY.md)
- [v1.6.0 holdout protocol](docs/SCREEN_V160_ROUND3.md)
- [Default-tool comparison](docs/TOOL_COMPARISON.md)
- [v1.4.0 review packages and facts](docs/V140_FACTS.md)
- [v1.6.2 release notes](docs/releases/v1.6.2.md)
- [v1.6.1 release notes](docs/releases/v1.6.1.md)
- [v1.6.0 release notes](docs/releases/v1.6.0.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Evidence Pack format](docs/EVIDENCE_PACK.md)
- [Privacy](docs/PRIVACY.md)
