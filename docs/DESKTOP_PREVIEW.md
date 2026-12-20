# Desktop previews

These are local builds. GitHub releases still provide Python packages and a container. Do not distribute unsigned binaries or rely on these builds to bypass operating system protections.

## Apple Silicon

Install Xcode Command Line Tools and uv. Run `./scripts/build_macos_app.sh` from
the checkout. It uses Python 3.12 in a disposable build environment. Open the DMG,
drag ClipMind to Applications and launch it. **Settings** shows the local checks.
The browser connects to 127.0.0.1. Quit the app to stop the server. Your library
stays under `~/Library/Application Support/ClipMind`.

The app uses Vision and MLX Whisper. The first transcription downloads model
weights. FFmpeg 9.0.1 and ffprobe are built with shared libraries under
LGPL 2.1 or later. The build disables GPL, nonfree, x264 and x265 components.
It also builds the locked OpenCV source without video I/O, since the macOS
wheel can bring its own copy of those codecs. No system FFmpeg is copied.

The DMG includes the FFmpeg license. In Finder, choose **Show Package Contents**
and open `Contents/Resources/FFmpeg` for the upstream source archive,
checksum, license, configure flags and rebuild script. [Build notes](../packaging/FFMPEG.txt)

To reuse verified sources, set `CLIPMIND_FFMPEG_ARCHIVE` and
`CLIPMIND_OPENCV_ARCHIVE` to local archives matching the [build script](../scripts/build_macos_ffmpeg.sh)
and `uv.lock`. The [bundle check](../scripts/check_macos_bundle.py) runs both
tools, checks the packaged source digest and fails if x264 or x265 libraries
are present anywhere in the app.

The mounted DMG produced all 63 [quick frames](PRODUCT_MEASUREMENTS.md#quick-frames-on-a-16-minute-talk)
from a 16-minute lecture, byte-for-byte identical to the CLI images. Full
extraction produced 305 speech segments and 221 OCR records. The test also
exercised a direct HTTP video, an upload and a page without media. No temporary
media remained. Numba's optional OpenMP backend lacks libomp in the app.
The tested Mac completed extraction without it.

This is a local preview with an ad-hoc signature. Public distribution still
needs a review of the remaining dependencies, a Developer ID signature and
Apple notarization.

## Windows x64

The per-user setup program installs an application shortcut in Start. Allow internet access for managed Python and the locked dependencies. If you already have FFmpeg and Tesseract on PATH, skip the optional Windows Package Manager step. Otherwise review its prompts. Launch from Start, keep the server window open and check Settings. Close the server before uninstalling from Windows Settings. The library under `%LOCALAPPDATA%\ClipMind`, model cache and shared tools are separate from the app.

To reproduce the build, use Python 3.12, Git and NSIS 3 with `makensis` on PATH. Download the [uv 0.11.14 win_amd64 wheel](https://files.pythonhosted.org/packages/94/5d/f8905f9af5cd46af2a688b2246dbb5a4d95b8557eeffd7f241e037659d9e/uv-0.11.14-py3-none-win_amd64.whl) as `uv.whl`. From the checkout run:

```sh
python scripts/build_windows_installer.py uv.whl
```

The builder checks the wheel's SHA-256, includes the uv license files and stages tracked application sources only. [Windows CI](../.github/workflows/desktop-preview.yml) exercises silent setup, starts the installed server, extracts quick frames from a six-second upload and a direct link to the same fixture, checks both ZIPs and uninstalls while preserving a library marker. The runner supplies FFmpeg and [Tesseract](https://github.com/microsoft/winget-pkgs/blob/master/manifests/u/UB-Mannheim/TesseractOCR/5.4.0.20240606/UB-Mannheim.TesseractOCR.installer.yaml) separately and checks for four English keywords in an OCR-only ZIP. SmartScreen, interactive WinGet prompts, GPU support, Windows speech and multilingual OCR still need a clean desktop trial.

## Other distribution experiments

- The [Python launcher](../packaging/launcher/) installs under the separate command `clipmind-local`. Build with `python -m build packaging/launcher` and install the generated wheel in a virtual environment. `clipmind-local --help` uses the pinned official v1.6.2 wheel. This is a local package, unpublished on PyPI.
- The [Homebrew formula](../Formula/clipmind-local.rb) builds the v1.6.2 source distribution with a separate executable. The syntax check passed. The source hash, installation commands and doctor check passed in an isolated prefix using Homebrew Python 3.12 and uv on Apple Silicon. A clean tap install still needs testing. No tap or cask is published.

For stable installs today use [the CLI or Docker](INSTALL.md).
