# From a video to a timestamp

**No install:** open [the interactive sample](../site/index.html) from a local checkout in a browser. It works offline. On GitHub, download the source first. The example uses a scripted lesson with a silent, interactive timeline.

1. Search for `retry_limit` and choose the second result. The value changes from 1 at 00:04 to 5 at 00:36.
2. Select **Speech**. There are no spoken matches for that field name.
3. Search for `drain` and press Enter. The speech cue starts at 00:27. Use **Copy timestamp** to keep the context.

For real footage, watch [a search inside a conference talk](REAL_TALK_DEMO.md).

## Try your own video

The released app is [v1.6.2](INSTALL.md). Batch output controls and hit exports require this checkout. From its root, with uv and [system dependencies](INSTALL.md) installed, run:

```sh
uv sync --frozen --python 3.12
uv run --frozen clipmind serve
```

Open [the Inbox](http://127.0.0.1:8420). Paste one public media link per line and add local files with **Choose files** or drag and drop. Check the source counts. Remove any unwanted file with ×. All items in one batch share the selection.

| Choose | Work performed | Best for |
| --- | --- | --- |
| Everything | Speech, full screen analysis, OCR, selected previews | Lectures and walkthroughs |
| Transcript only | Speech with timestamps. Requests audio first where available | Podcasts, interviews and audio files |
| Quick frames | One lower-resolution video pass. At most 24 frames, no speech or OCR | Checking which recording to keep |
| On-screen text alone | Full screen analysis and OCR with the corresponding source images, no speech or separate preview | Slides and code |

Combine checkboxes to suit the job. At least one must stay checked. A compact frame pass can miss short changes. Keep on-screen text enabled for the full frame path. Selecting everything still keeps all deduplicated states. The app can reuse a previous result with the same source and selection. Reprocess keeps the original selection.

Choose **Extract**. Files transfer one at a time to the local service. A failed transfer stays in the queue. The maximum number of parallel video jobs defaults to four. For a low-memory computer set `CLIPMIND_MAX_VIDEOS=1` before starting. Model weights can still dominate memory for transcript-only jobs. Browser uploads are retained in the local library. For disk-sensitive work, pass a local path to the CLI to avoid copying the original.

YouTube, Douyin and local files have dedicated adapters. Other HTTP(S) links use yt-dlp. A site can require a login or refuse access. Playlists and live streams are outside this workflow. [Sources](PLATFORMS.md) · [Cookies and privacy](PRIVACY.md)

## Search and take notes

Open **Library**, type a word you remember and pick a timestamp, or Tab to it and press Enter. Use **View all frames** for details outside the selected preview. Check important digits against the image. When speech or OCR was not requested the pack says `skipped`. A missing audio track is reported as unavailable.

**Export visible hits** saves only the current matching timestamps, up to five per returned recording and selection. Title-only results have no timestamps. Download Markdown into an Obsidian vault, or import the TSV into Anki as tab-separated front and back fields with HTML disabled. The front identifies the moment, the back contains its text. JSON keeps numeric seconds and the local reference. Review exported text before sharing. The browser does not write into a third-party app.

## Automate the same selection

```sh
clipmind analyze recording.mp4 --output speech
clipmind analyze recording.mp4 --output speech --output frames
clipmind search retry_limit --json
```

```python
from clipmind.sdk import ClipMind

packs = ClipMind().analyze_sync("recording.mp4", outputs=["ocr"])
print(packs[0].search("retry_limit"))
```

`POST /api/jobs` accepts `{"text": "https://example.org/a.mp4", "outputs": ["speech", "frames"]}`.
Use the query argument `outputs=speech,frames` with `POST /api/uploads?filename=lecture.mp4`. Omitting outputs keeps the full path. The manifest's `configuration.outputs` lists non-default selections. Skipped modalities keep empty artifacts for readers. Compact timelines have `ocr_ref: null` and `visual_states: "compact"` in the completeness report.

[Full API and MCP](USAGE.md) · [Installers](DESKTOP_PREVIEW.md) · [Search results](PRODUCT_MEASUREMENTS.md)
