"""Run seven selections and read all 21 exported ZIPs from one local video."""
from __future__ import annotations

import argparse
from itertools import combinations
import json
from pathlib import Path
import tempfile
import zipfile

from jsonschema import Draft202012Validator
from playwright.sync_api import sync_playwright, expect

from clipmind.compact import export_compact_zip
from clipmind.outputs import ALL
from clipmind.sdk import ClipMind

ROOT = Path(__file__).resolve().parents[1]


def verify(source: Path, destination: Path) -> None:
    schema = json.loads((ROOT / "schemas/evidence-pack-v1.schema.json").read_bytes())
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema)
    report = []
    with tempfile.TemporaryDirectory() as work:
        client = ClipMind(out_dir=Path(work))
        archives = []
        for n in range(1, len(ALL) + 1):
            for selection in combinations(ALL, n):
                pack, = client.analyze_sync(str(source.resolve()), outputs=list(selection))
                assert bool(pack.transcript) == ("speech" in selection)
                assert bool(pack.ocr) == ("ocr" in selection)
                assert bool(pack.visual_timeline) == (selection != ("speech",))
                assert not any((pack.root / name).exists() for name in
                               ("samples", "evidence_samples", "source.mp4", "audio.wav", "acquisition"))
                for kind in ("full", "content", "text"):
                    path = (pack.export() if kind == "full" else
                            export_compact_zip(pack.root, image_policy=kind))
                    with zipfile.ZipFile(path) as archive:
                        assert archive.testzip() is None
                        manifest = json.loads(archive.read(pack.id + "/manifest.json"))
                        validator.validate(manifest)
                        report.append({
                            "outputs": list(selection), "archive": kind,
                            "schema": manifest["schema"]["version"], "bytes": path.stat().st_size,
                            "speech": manifest["counts"]["transcript_segments"],
                            "images": manifest["counts"]["canonical_visual_states"],
                            "ocr": manifest["counts"]["ocr_records"],
                            "opened": False,
                        })
                    archives.append(path)
                print("+".join(selection), "validated", flush=True)

        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", headless=True)
            page = browser.new_page(offline=True)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto((ROOT / "site/reader.html").as_uri())
            for path, row in zip(archives, report, strict=True):
                page.locator("#archive").set_input_files(path)
                expect(page.locator("#origin")).to_have_text("Local pack")
                expect(page.locator("#notice")).to_be_hidden()
                page.locator('[data-filter="speech"]').click()
                count = page.locator("#count").text_content()
                assert int(count.split()[0]) == row["speech"], count
                page.locator('[data-filter="screen"]').click()
                if row["images"]:
                    expect(page.locator("#enlarge")).to_be_visible()
                    page.locator("#shot").evaluate("(image) => image.decode()")
                if row["archive"] == "text":
                    expect(page.locator("#enlarge")).to_be_hidden()
                page.locator("#reset").click()
                expect(page.locator("#origin")).to_contain_text("39C3")
                row["opened"] = True
                destination.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
            assert not errors, errors
            browser.close()
        assert len(report) == 21 and all(row["opened"] for row in report)
        print("All 21 archives passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", type=Path, required=True, help="Short local clip with speech and legible text")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    verify(args.video, args.out)
