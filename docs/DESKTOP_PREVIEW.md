# Desktop previews

These are local builds. GitHub releases still provide Python packages and a container. Do not distribute unsigned binaries or rely on these builds to bypass operating system protections.

## Apple Silicon

Install FFmpeg, uv and Python 3.12. Run `./scripts/build_macos_app.sh` from the checkout. Open the DMG and drag ClipMind to Applications. Launch it, open **Settings** and wait for the local checks. The browser connects to 127.0.0.1. Quit the application to stop the server. Your library stays under `~/Library/Application Support/ClipMind`.

The bundle includes FFmpeg, ffprobe and their libraries. It uses Apple Vision and MLX Whisper. The first transcription downloads model weights. Frozen workers run through dedicated entry points. An Apple Silicon build with a local signature processed a generated spoken slide video with four transcript segments and twelve OCR records. An earlier build logged a semaphore warning after transcription on SIGTERM. The Mac server now uses a process-local progress lock. The same shutdown completed without that warning. The mounted DMG also processed an upload and a loopback HTTP video, created two valid ZIPs and removed both temporary copies. These checks cover local video input and direct links. A public build still needs a dependency and license review, a distribution certificate and notarization.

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
