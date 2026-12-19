# ClipMind local launcher

This package launches the v1.6.2 release from GitHub with uv. It does not install
the unrelated PyPI package named `clipmind`. The first launch needs a network
connection to download the runtime and dependencies. Install FFmpeg first,
and Tesseract on Windows and Linux.

Run `clipmind-local doctor` and `clipmind-local serve`. The launcher pins the
application wheel, not its transitive dependencies. It does not include preview
features from a source checkout.
