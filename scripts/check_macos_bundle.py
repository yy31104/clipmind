"""Check the signed app, including dependencies brought in by Python wheels."""
from __future__ import annotations

import hashlib
from pathlib import Path
import re
import subprocess
import sys


def check_tool(license_text: str, buildconf: str) -> None:
    name = " ".join(license_text.split())
    if "GNU Lesser General Public License" not in name or "version 2.1 of the License" not in name:
        raise ValueError("Expected FFmpeg under the LGPL 2.1 or later")
    flags = set(buildconf.split())
    for item in ("gpl", "nonfree", "version3", "libx264", "libx265"):
        if f"--enable-{item}" in flags or f"--disable-{item}" not in flags:
            raise ValueError(f"Unexpected FFmpeg configuration for {item}")
    if "--enable-shared" not in flags or "--disable-static" not in flags:
        raise ValueError("Expected shared FFmpeg libraries")


def check_names(contents: Path) -> None:
    for path in contents.rglob("*"):
        if re.match(r"(?:lib)?x26[45](?:[.-]|$)", path.name, re.I):
            raise ValueError(f"Unexpected codec library in {path.relative_to(contents)}")


def inspect(app: Path) -> None:
    contents = app / "Contents"
    check_names(contents)
    # Detect a stale or partially staged web client as well.
    web = Path(__file__).resolve().parents[1] / "clipmind" / "web"
    bundled_web = contents / "Resources" / "clipmind" / "web"
    for path in web.iterdir():
        if path.suffix in {".js", ".css", ".html"} and path.read_bytes() != (bundled_web / path.name).read_bytes():
            raise ValueError(f"Stale web asset in app: {path.name}")
    notices = contents / "Resources" / "FFmpeg"
    digest, filename = (notices / "SHA256SUMS").read_text().split()
    if not re.fullmatch(r"ffmpeg-[\d.]+\.tar\.xz", filename):
        raise ValueError("Missing versioned FFmpeg source")
    with (notices / filename).open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != digest:
            raise ValueError("FFmpeg source archive failed verification")
    for notice in ("FFMPEG.txt", "COPYING.LGPLv2.1", "LICENSE.md", "build_macos_ffmpeg.sh"):
        if not (notices / notice).stat().st_size:
            raise ValueError(f"Empty notice or script: {notice}")

    def run(name, flag):
        return subprocess.check_output(
            [contents / "Frameworks" / "tools" / name, "-hide_banner", flag],
            stderr=subprocess.STDOUT, text=True, env={"PATH": "/usr/bin:/bin"},
        )

    for tool in ("ffmpeg", "ffprobe"):
        check_tool(run(tool, "-L"), run(tool, "-buildconf"))
        check_tool((notices / f"{tool}-license.txt").read_text(),
                   (notices / f"{tool}-buildconf.txt").read_text())
    if re.search(r"\blibx26[45]", run("ffmpeg", "-encoders")):
        raise ValueError("Unexpected x264 or x265 encoder")
    print(f"Checked LGPL tools, codec names, notices and {filename} ({digest}).")


if __name__ == "__main__":
    inspect(Path(sys.argv[1]))
