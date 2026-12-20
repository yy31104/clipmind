"""Build the static demo. Add --fetch-xous or --xous-source for offline playback."""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import subprocess
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PAGES = ("index.html", "reader.html", "demo.js", "reader.js", "xous.js", "talk.js",
         "pack-zip.js", "site.css", "reader.css", "talk.css")
STILL = "real-talk-search.png"
SOURCE = "https://github.com/yy31104/clipmind/releases/download/v1.4.0/clipmind-v1.4.0-xous-input.mp4"
SOURCE_SHA256 = "d1b4e900afe2b12b9636ffdb498a809d0cba38eba011abad9f5fbc630a1bd01a"
START = """ClipMind · Offline demo

Unzip the whole folder and open index.html in a browser. No installation or
server is needed. Search for borrow, then compare Screen and Speech results.
{playback}
The second example is a scripted, silent lesson.
Open reader.html to search an existing ClipMind export. It stays in your browser.

Excerpt and screenshot from Xous: A Pure-Rust Rethink of the Embedded Operating
System by bunnie and Sean “xobs” Cross, 39C3, published by CCC.
https://media.ccc.de/v/39c3-xous-a-pure-rust-rethink-of-the-embedded-operating-system
CC BY 4.0 https://creativecommons.org/licenses/by/4.0/
ClipMind trimmed the talk and added transcription, OCR and a search view.
The clock shows timestamps in the original talk.

Source and instructions at https://github.com/yy31104/clipmind
The MIT license in LICENSE covers the ClipMind code.
"""


def excerpt(source: Path, work: Path) -> dict[str, bytes]:
    """Only distribute the attributed public example, never an arbitrary local video."""
    with source.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != SOURCE_SHA256:
            raise ValueError(f"Expected the Xous recording from {SOURCE}")
    # Original H.264 keyframe at 11:50.56. Stop after the last complete sentence.
    clip = work / "xous.mp4"
    poster = work / "xous.jpg"
    subprocess.run(["ffmpeg", "-v", "error", "-ss", "710.56", "-i", source,
                    "-t", "35.68", "-map", "0:v:0", "-map", "0:a:0", "-c", "copy",
                    "-movflags", "+faststart", "-map_chapters", "-1", "-map_metadata", "-1",
                    clip], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-ss", "3.44", "-i", clip, "-frames:v", "1",
                    "-vf", "scale=1280:-2", "-q:v", "2", "-update", "1", poster], check=True)
    return {path.name: path.read_bytes() for path in (clip, poster)}


def build(destination: Path, *, source: Path | None = None, fetch: bool = False,
          site_dir: Path | None = None) -> str:
    files = {path: (ROOT / "site" / path).read_bytes() for path in PAGES}
    if fetch or source:
        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)
            if fetch:
                source = work / "input.mp4"
                subprocess.run(["curl", "-fsSL", "--proto", "=https", "--proto-redir", "=https",
                                "--retry", "2", SOURCE, "-o", source], check=True)
            files.update(excerpt(source, work))
    # Export an allowlist, keeping local packs, credentials and build files out.
    ref = f"../docs/images/{STILL}".encode()
    for name in ("reader.js", "index.html"):
        if files[name].count(ref) != 1:
            raise ValueError(f"Check the talk still in {name}")
        image = b"xous.jpg" if name == "index.html" and source else STILL.encode()
        files[name] = files[name].replace(ref, image)
    if source:
        files["index.html"] = (files["index.html"]
                               .replace(b'data-clip=""', b'data-clip="xous.mp4"')
                               .replace(b"media-src 'self' https: blob:", b"media-src 'self' blob:"))
    files[STILL] = (ROOT / "docs" / "images" / STILL).read_bytes()
    files["LICENSE"] = (ROOT / "LICENSE").read_bytes()
    files["START_HERE.txt"] = START.format(
        playback="The 36-second Xous excerpt plays offline." if source else
        "Search works offline. Pressing Play streams from the conference media host."
    ).encode()

    if site_dir:
        if site_dir.exists() and any(site_dir.iterdir()):
            raise ValueError("Choose an empty directory for the static site")
        site_dir.mkdir(exist_ok=True, parents=True)
        for name, data in files.items():
            (site_dir / name).write_bytes(data)

    destination.parent.mkdir(exist_ok=True, parents=True)
    with zipfile.ZipFile(destination, "w") as archive:
        for path, data in sorted(files.items()):
            info = zipfile.ZipInfo(path)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(destination) as archive:
        if archive.testzip() is not None:
            raise ValueError("Damaged archive")
    return hashlib.sha256(destination.read_bytes()).hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "dist" / "ClipMind-offline-demo.zip")
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument("--xous-source", type=Path, help="Local copy of the pinned Xous MP4")
    inputs.add_argument("--fetch-xous", action="store_true", help="Download the 346 MiB source temporarily")
    parser.add_argument("--site-dir", type=Path, help="Also write the site to an empty folder")
    args = parser.parse_args()
    print(build(args.out, source=args.xous_source, fetch=args.fetch_xous, site_dir=args.site_dir), args.out.name)
