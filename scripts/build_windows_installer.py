"""Compile the per-user Windows installer from an inspected uv wheel and tracked sources."""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import shutil
import subprocess
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
WHEEL = "f0a8b58b38e984241bca5d7a5a47bf9ffe1ca2ab392a640887db8a04c4a9ec95"
NAME = "ClipMind-Windows-x64-Setup.exe"


def build(wheel: Path, destination: Path, compiler: str) -> None:
    with wheel.open("rb") as handle:
        digest = hashlib.file_digest(handle, "sha256").hexdigest()
    if digest != WHEEL:
        raise ValueError("Expected the pinned uv 0.11.14 win_amd64 wheel")
    with tempfile.TemporaryDirectory() as work:
        staging = Path(work)
        with zipfile.ZipFile(wheel) as archive:
            for name in archive.namelist():
                if Path(name).name in {"uv.exe", "LICENSE-APACHE", "LICENSE-MIT"}:
                    (staging / Path(name).name).write_bytes(archive.read(name))
        files = subprocess.check_output(
            ["git", "ls-files", "-z", "clipmind", "pyproject.toml", "README.md", "uv.lock", "LICENSE"],
            cwd=ROOT, text=True,
        ).strip("\0").split("\0")
        for file in files:
            path = staging / "source" / file
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / file, path)
        shutil.copyfile(ROOT / "packaging/windows.nsi", staging / "windows.nsi")
        subprocess.run([compiler, "windows.nsi"], cwd=staging, check=True)
        destination.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(staging / NAME, destination / NAME)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel", type=Path)
    parser.add_argument("--out", type=Path, default=Path("dist"))
    parser.add_argument("--compiler", default="makensis")
    args = parser.parse_args()
    build(args.wheel, args.out, args.compiler)
