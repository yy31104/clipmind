# From a video to a timestamp

**No install:** open [the interactive sample](../site/index.html) from a local checkout in a browser. It works offline. On GitHub, download the source first. The example uses a scripted lesson with a silent, interactive timeline.

1. Search for `retry_limit` and choose the second result. The value changes from 1 at 00:04 to 5 at 00:36.
2. Select **Speech**. There are no spoken matches for that field name.
3. Search for `drain` and press Enter. The speech cue starts at 00:27. Use **Copy timestamp** to keep the context.

## Open a real talk or your own Evidence Pack

Open [site/reader.html](../site/reader.html). The example shows a Rust talk at 12:01.76. The slide starts at 11:54. Choose **ownership** to switch from the spoken line to screen text. Select the image to see the full [original search view](REAL_TALK_DEMO.md).

Drag one ZIP onto the reader or choose **Open ZIP** to read an existing ClipMind export. If desktop Chrome hides the file picker in a narrow window, widen it first. Search a phrase, filter by **Speech** or **Screen**, then copy the citation. Press Enter in the search field to select the first hit. **Close pack** returns to the example. There is no upload or local server. The reader loads one image at a time. Full, compact and text-only packs work. Text-only exports have no images.

For a ZIP64 file or a browser without raw DEFLATE support, unzip the archive and choose **Open folder**. Select the inner folder that contains `manifest.json`. The reader limits input to 64 MiB of text and 32 MiB per screenshot. Use the ClipMind app for larger sets. Open the whole extracted demo folder together so the scripts and still are available.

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
| Screen text only | Full screen analysis and OCR with the corresponding source images, no speech or separate preview | Slides and code |

Combine checkboxes to suit the job. At least one must stay checked. A compact frame pass can miss short changes. Keep on-screen text enabled for the full frame path. Selecting everything still keeps all deduplicated states. The app can reuse a previous result with the same source and selection. Reprocess keeps the original selection.

For multiple inputs, **Process one video at a time** starts checked. Those jobs share a single queue. Other jobs can still run. Set `CLIPMIND_MAX_VIDEOS=1` before starting to limit the whole server. Speech models can use substantial memory even when all image work is off.

For files, check **Discard upload copies after processing** to avoid keeping a second copy for retries. That copy is temporary even if extraction fails. You will need to choose the file again to reprocess it. Your original stays untouched. Leave the option off to keep the copy. The CLI uses a temporary working copy when given a local path.

Choose **Extract**. Files transfer one at a time to the local service. A failed transfer stays in the file list. For audio files choose **Transcript only**.

For a small public example, try [MDN’s flower clip](https://interactive-examples.mdn.mozilla.net/media/cc0-videos/flower.mp4) and [OJjnr’s elephant video on Wikimedia Commons](https://commons.wikimedia.org/wiki/File:Elephant.webm) with **Quick frames**. Paste the actual link addresses on separate lines. The [live checks](PRODUCT_MEASUREMENTS.md#public-links) include a page that did not work. Set `CLIPMIND_COOKIE_SOURCES=-` before starting the server to try these without browser cookies.

YouTube, Douyin and local files have dedicated adapters. Other HTTP(S) links use yt-dlp. A site can require a login or refuse access. Playlists and live streams are outside this workflow. [Sources](PLATFORMS.md) · [Cookies and privacy](PRIVACY.md)

## Search and take notes

Open **Library**, type a word you remember and pick a timestamp, or Tab to it and press Enter. Use **View all frames** for details outside the selected preview. Check important digits against the image. When speech or OCR was not requested the pack says `skipped`. A missing audio track is reported as unavailable.

Under **Transcript**, choose TXT, SRT or WebVTT and click **Save transcript**. Subtitle options require valid cue start and end times. Review names and digits before using the captions.

**Export visible hits** saves only the current matching timestamps, up to five per returned recording and selection. Title-only results have no timestamps. Download Markdown into an Obsidian vault, or import the TSV into Anki as tab-separated front and back fields with HTML disabled. The front identifies the moment, the back contains its text. JSON keeps numeric seconds and the local reference. Review exported text before sharing. The browser does not write into a third-party app.

## Automate the same selection

```sh
clipmind analyze recording.mp4 --output speech
clipmind analyze recording.mp4 --output speech --output frames
clipmind analyze "Lecture 1.mp4" "Lecture 2.mp4" --serial --output frames
clipmind search retry_limit --json
```

```python
from clipmind.sdk import ClipMind

packs = ClipMind().analyze_sync(["recording.mp4", "Lecture 2.mp4"], outputs=["ocr"], serial=True)
print(packs[0].search("retry_limit"))
```

`POST /api/jobs` accepts `{"text": "https://example.org/a.mp4", "outputs": ["speech", "frames"], "serial": true}`.
Use `POST /api/uploads?filename=lecture.mp4&outputs=speech,frames&serial=true&temporary=true` for a one-use copy. Omitting outputs keeps full extraction. See the [pack compatibility notes](EVIDENCE_PACK.md#selective-extractions) for skipped channels and the reader version.

[Full API and MCP](USAGE.md) · [Installers](DESKTOP_PREVIEW.md) · [Search results](PRODUCT_MEASUREMENTS.md)
