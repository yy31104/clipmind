"""Build original, offline timestamp-search fixtures with the shipping pack writers."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
from dataclasses import replace
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from clipmind import evidence, render
from clipmind.asr import Segment, Transcript
from clipmind.config import Settings
from clipmind.jobs import Job
from clipmind.media import Frame
from clipmind.sources import MediaAsset
from clipmind.storage import JobStorage

MANIFEST = Path(__file__).resolve().parents[1] / "eval/timestamp_search.json"


def dataset(split):
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    return [r for r in manifest["recordings"] if r["split"] == split]


def draw_card(title, text, path, number):
    image = Image.new("RGB", (960, 540), "#12243a")
    draw = ImageDraw.Draw(image)
    draw.text((48, 48), title, fill="#7ce0cb", font=ImageFont.load_default(size=30))
    draw.multiline_text((48, 210), text, fill="white", font=ImageFont.load_default(size=30))
    # A moving progress bar can change a retained image with identical OCR.
    draw.rectangle((0, 526, 32 * number, 539), fill="#7ce0cb")
    image.save(path, quality=91)


def build(root, split):
    """Create new packs only. The caller chooses a disposable, empty library."""
    if root.exists() and any(root.iterdir()):
        raise ValueError("Choose an empty fixture directory")
    for pos, rec in enumerate(dataset(split)):
        name = rec["id"]
        pack = root / name
        for directory in ("all", "preview"):
            (pack / "visual_states" / directory).mkdir(parents=True)
        item = MediaAsset(Path(name + ".mp4"), {
            "id": name, "_clipmind_platform": "local", "duration": rec["duration"],
            "title": rec["title"], "webpage_url": "local:///" + name + ".mp4",
            "_clipmind_strategy": "synthetic fixture",
        })
        speech = Transcript([Segment(*row) for row in rec["speech"]], engine="scripted")
        frames = []
        preview = []
        for cue in rec["screen"]:
            for t in cue["frames"]:
                index = len(frames) + 1
                path = pack / "visual_states/all" / f"card-{index:03d}.jpg"
                draw_card(item.title, cue["visible"], path, index)
                text = cue.get("ocr", cue["visible"])
                frame = Frame(index, float(t), path, text=text, lines=tuple(text.splitlines()),
                              ocr_char_count=len(text), source_timestamp=float(t))
                frames.append(frame)
                if t == cue["frames"][0]:
                    copy = pack / "visual_states/preview" / path.name
                    shutil.copyfile(path, copy)
                    preview.append(replace(frame, path=copy))
        manifest = evidence.write_pack(pack, item, speech, frames, preview, [],
                                       candidate_frame_count=len(frames), config=Settings())
        result = render.write_all(pack, item, speech, visual_states=frames,
                                  visual_preview=preview, candidate_frame_count=len(frames),
                                  evidence_manifest=manifest)
        job = Job(name, item.webpage_url, item.title, status="done", stage="done",
                  progress=1.0, result=result, created_at=100 + pos, finished_at=200 + pos)
        JobStorage(root).save(name, job.record())
        os.utime(pack / "manifest.json", (1000000000 + pos,) * 2)
        evidence.load_complete_pack(pack)


def fingerprint(root):
    """Ignore only derived databases at library root, never pack content."""
    digest = hashlib.sha256()
    for path in sorted(root.glob("*/*")):
        if path.is_file() and path.name in ("source.json", "transcript.jsonl", "ocr.jsonl",
                                            "manifest.json", "visual_timeline.jsonl"):
            digest.update(path.relative_to(root).as_posix().encode() + b"\0")
            digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def render_clips(root, split, dest):
    """Optional silent playback of source cards. Speech is a separate scripted track."""
    dest.mkdir(parents=True, exist_ok=True)
    for rec in dataset(split):
        pack = root / rec["id"]
        timeline = (pack / "visual_timeline.jsonl").read_text().splitlines()
        args = ["ffmpeg", "-v", "error", "-n", "-f", "image2pipe", "-framerate", "2",
                "-i", "-", "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                str(dest / (rec["id"] + ".mp4"))]
        with subprocess.Popen(args, stdin=subprocess.PIPE) as proc:
            for line in timeline:
                state = json.loads(line)
                jpeg = (pack / state["file"]).read_bytes()
                for _ in range(round(2 * (state["end"] - state["start"]))):
                    proc.stdin.write(jpeg)
            proc.stdin.close()
            if proc.wait():
                raise RuntimeError("Could not encode fixture")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("dev", "held"), default="dev")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--clips", type=Path, help="Also encode the silent source cards here")
    args = parser.parse_args()
    build(args.out, args.split)
    if args.clips:
        render_clips(args.out, args.split, args.clips)
    print(fingerprint(args.out))
