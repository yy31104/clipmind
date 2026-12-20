"""Exercise batch links, uploads, skips, and exports against a disposable server."""
import argparse
import asyncio
import json
import os
import shutil
import tempfile
import threading
import zipfile
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.async_api import async_playwright, expect
from clipmind.demo import build_sample_video
from scripts.check_search_ui import ROOT, local_server


async def run(output, media, packs):
    env = {key: value for key, value in os.environ.items() if not key.startswith("CLIPMIND_")}
    env.update(CLIPMIND_OUT=str(packs), CLIPMIND_COOKIE_SOURCES="-", CLIPMIND_DOUYIN_BROWSER="0",
               HF_HUB_OFFLINE="1", PYTHON_DOTENV_DISABLED="1", CLIPMIND_MAX_VIDEOS="3",
               NO_PROXY="127.0.0.1,localhost")
    sample = build_sample_video(media)
    shutil.copyfile(sample, media / "other.mp4")
    with ThreadingHTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=media)) as srv:
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        host = f"http://127.0.0.1:{srv.server_port}"
        try:
            async with local_server(env, ROOT) as origin, async_playwright() as driver:
                browser = await driver.chromium.launch(channel="chrome", headless=True)
                page = await browser.new_page(viewport={"width": 1280, "height": 900})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                await page.goto(origin)
                await page.locator("#input").fill(f"{host}/{sample.name}\n{host}/other.mp4\n{host}/other.mp4")
                await page.locator("#file-input").set_input_files([sample, media / "other.mp4"])
                await page.locator("[data-remove-file]").last.click()
                await page.get_by_text("Quick frames", exact=True).click()
                await page.get_by_label("Keyframes", exact=True).uncheck()
                await expect(page.locator("#analyze")).to_be_disabled()
                await page.get_by_label("Keyframes", exact=True).check()
                await expect(page.locator("#analyze")).to_have_text("Extract 3")
                await expect(page.locator("#serial")).to_be_checked()
                await expect(page.locator("[data-remove-file]")).to_contain_text("KiB")
                await expect(page.locator(".topbar")).to_have_count(1)
                for name, width in [("wide", 1280), ("mobile", 390), ("narrow", 320)]:
                    await page.set_viewport_size({"width": width, "height": 900})
                    assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                    await page.evaluate("window.scrollTo(0,0)")
                    await page.screenshot(path=output / f"batch-{name}.png", full_page=True, animations="disabled")
                await page.locator("#analyze").click()

                async def wait_for(count):
                    for _ in range(120):
                        jobs = (await (await page.request.get(origin + "/api/jobs")).json())["jobs"]
                        if len(jobs) == count and all(j["status"] in {"done", "error"} for j in jobs):
                            assert all(j["status"] == "done" for j in jobs), [(j["status"], j.get("error")) for j in jobs]
                            return jobs
                        await asyncio.sleep(.5)
                    raise AssertionError("Batch did not finish")
                jobs = await wait_for(3)
                for j in jobs:
                    assert j["options"]["serial"]
                    pack = json.loads((packs / j["id"] / "manifest.json").read_text())
                    assert pack["completeness"]["ocr"] == pack["completeness"]["transcript"] == "skipped"
                    assert 0 < pack["counts"]["preview_visual_states"] <= 24
                snapshot = await (await page.request.get(origin + "/api/jobs?summary=true")).json()
                assert all("visual_states" not in job["result"] for job in snapshot["jobs"])
                await page.locator("#library .card").first.click()
                await expect(page.locator('[data-tab="transcript"]')).to_be_hidden()
                async with page.expect_download() as downloading:
                    await page.get_by_text("Download quick frames (ZIP)").click()
                with zipfile.ZipFile(await (await downloading.value).path()) as archive:
                    names = archive.namelist()
                    assert any(name.endswith(".jpg") for name in names)
                    assert not any("/preview/" in name and name.endswith(".jpg") for name in names)
                await page.locator('[data-tab="frames"]').click()
                first = page.locator("#pane-frames .frame img").first
                await expect(first).to_be_visible()
                await first.evaluate("(image) => image.decode()")
                await page.locator('[data-mode="inbox"]').click()
                await expect(page.locator("#pane-frames img")).to_have_count(0)
                await page.get_by_text("Screen text only", exact=True).click()
                await expect(page.get_by_label("Keyframes", exact=True)).not_to_be_checked()
                await expect(page.get_by_label("On-screen text", exact=True)).to_be_checked()
                await page.locator("#file-input").set_input_files(sample)
                await page.locator("#analyze").click()
                await wait_for(4)
                await page.locator('[data-mode="library"]').click()
                await page.locator("#library-search").fill("ALPHA")
                select = page.get_by_label("Export format")
                for kind in ("obsidian", "anki", "json"):
                    await select.select_option(kind, timeout=10000)
                    async with page.expect_download() as downloading:
                        await page.get_by_text("Export visible hits", exact=False).click()
                    download = await downloading.value
                    body = (await download.path()).read_text()
                    assert "ALPHA" in body and "00:00" in body, body[:100]
                    if kind == "json":
                        assert json.loads(body)["rows"][0]["kind"] == "Screen"
                await browser.close()
                assert not errors, errors
                print("PASS: serial batch, two direct URLs, one duplicate URL, one local file, quick ZIP, OCR-only and three exports")
        finally:
            srv.shutdown()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as work:
        asyncio.run(run(args.out, Path(work) / "media", Path(work) / "packs"))
