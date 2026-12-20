"""Build the stand-alone ClipMind demo with no dependencies or private data."""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PAGES = ("index.html", "reader.html", "demo.js", "reader.js", "pack-zip.js", "site.css", "reader.css")
STILL = "real-talk-search.png"
START = """ClipMind · Offline demo

Unzip the whole folder and open index.html in a browser. No installation or
server is needed. The first example is a scripted, silent lesson.
Open reader.html for a real conference excerpt or a saved ClipMind ZIP.
Nothing you open here gets uploaded. External links require internet access.

The talk excerpt and screenshot come from Xous: A Pure-Rust Rethink of the
Embedded Operating System by bunnie and Sean “xobs” Cross, published by CCC.
https://media.ccc.de/v/39c3-xous-a-pure-rust-rethink-of-the-embedded-operating-system
CC BY 4.0 https://creativecommons.org/licenses/by/4.0/
ClipMind added transcription, OCR, a search view and a close-up of the slide.

Source and instructions at https://github.com/yy31104/clipmind
The MIT license in LICENSE covers the ClipMind code.
"""


def build(destination: Path) -> str:
    files = {path: (ROOT / "site" / path).read_bytes() for path in PAGES}
    # The source checkout shares its conference still with the documentation.
    # Flatten that reference so the extracted folder can be served as-is.
    reference = f"../docs/images/{STILL}".encode()
    if files["reader.js"].count(reference) != 1:
        raise ValueError("Check the offline reader's reference to the conference still")
    files["reader.js"] = files["reader.js"].replace(reference, STILL.encode())
    files[STILL] = (ROOT / "docs" / "images" / STILL).read_bytes()
    files["LICENSE"] = (ROOT / "LICENSE").read_bytes()
    files["START_HERE.txt"] = START.encode()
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
    output = parser.parse_args().out
    print(build(output), output.name)
