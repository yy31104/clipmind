# From a video to a timestamp

Open [the demo](../site/index.html) from a local checkout. You can search the
indexed excerpt without installing ClipMind. The source checkout contacts the
conference media host only when you press Play.

1. Search for `borrow` and select **Screen**. The code at 11:54 shows a Rust function.
2. Select **Speech** to hear how the speaker describes borrowing. Choose a result, then press Play.
3. Search for `a string that is moved` and press Enter. **Copy timestamp** copies the line at 12:01.76 with the source link.

The clock uses the original recording. [The talk and its license](REAL_TALK_DEMO.md)
cover the excerpt, transcription and slide. The second example, under **Try a
second example**, is a scripted, silent lesson. Search for `retry_limit` to
compare 00:04 with 00:36.

## Build the static demo

For offline playback, use Python 3.11 or later, curl and FFmpeg. From the repository root run

```sh
python scripts/build_offline_demo.py --fetch-xous --site-dir dist/website
```

This downloads the [346 MiB source](https://github.com/yy31104/clipmind/releases/download/v1.4.0/clipmind-v1.4.0-xous-input.mp4)
to a temporary folder, checks its SHA-256 and copies about 36 seconds of video
and audio without re-encoding. If you have the same file, replace `--fetch-xous`
with `--xous-source path/to/recording.mp4`. Omit both flags for a smaller demo
that streams on demand.

Open `index.html` inside the extracted `dist/ClipMind-offline-demo.zip`, or serve
only the contents of `dist/website` on a static host. Use an empty output folder.
The static site includes a precomputed example and a browser-only reader.
It needs no database, keys or server functions. Index your own recordings
in the local app.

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
| Quick frames | One lower-resolution pass that keeps distinct frames up to a duration-based limit. No speech or OCR | Checking which recording to keep |
| Screen text only | Full screen analysis and OCR with the corresponding source images, no speech or separate preview | Slides and code |

Combine checkboxes to suit the job. At least one must stay checked. A compact frame pass can miss short changes. Keep on-screen text enabled for the full frame path. Selecting everything still keeps all deduplicated states. The app can reuse a previous result with the same source and selection. Reprocess keeps the original selection.

For multiple inputs, **Process one video at a time** starts checked. Those jobs share a single queue. Other jobs can still run. Set `CLIPMIND_MAX_VIDEOS=1` before starting to limit the whole server. Speech models can use substantial memory even when all image work is off.

For files, check **Discard upload copies after processing** to avoid keeping a second copy for retries. That copy is temporary even if extraction fails. You will need to choose the file again to reprocess it. Your original stays untouched. Leave the option off to keep the copy. The CLI uses a temporary working copy when given a local path.

Choose **Extract**. Files transfer one at a time to the local service. A failed transfer stays in the file list. For audio files choose **Transcript only**.

**Quick frames** keeps every distinct image up to a budget of six per minute,
rounded up, between 24 and 720. A 16-minute lecture has room for 96 images.
[See what it missed](PRODUCT_MEASUREMENTS.md#quick-frames-on-a-16-minute-talk).
Turn on **Screen text** for smaller changes or searchable slides.

For a small public example, try [MDN’s flower clip](https://interactive-examples.mdn.mozilla.net/media/cc0-videos/flower.mp4) and [OJjnr’s elephant video on Wikimedia Commons](https://commons.wikimedia.org/wiki/File:Elephant.webm) with **Quick frames**. Paste the actual link addresses on separate lines. The [live checks](PRODUCT_MEASUREMENTS.md#public-links) include a page that did not work. Set `CLIPMIND_COOKIE_SOURCES=-` before starting the server to try these without browser cookies.

YouTube, Douyin and local files have dedicated adapters. Other HTTP(S) links use yt-dlp. A site can require a login or refuse access. Playlists and live streams are outside this workflow.

If a site asks you to sign in, check access in the browser you configured for
ClipMind. For a regional block, choose a version available in your region.
For a removed video, ask the publisher for a replacement. Some sites give
the same reply for a deleted video and a regional block. ClipMind shows both
possibilities in that case. [Sources](PLATFORMS.md) · [Cookies and privacy](PRIVACY.md)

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
