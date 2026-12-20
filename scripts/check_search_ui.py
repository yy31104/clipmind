#!/usr/bin/env python3
"""Check timestamp search with installed Chrome and disposable offline packs."""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import subprocess
import sys
import tempfile
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from playwright.async_api import async_playwright, expect


ROOT = Path(__file__).resolve().parents[1]
VIEWPORTS = {
    "desktop": {"width": 1440, "height": 900},
    "small": {"width": 390, "height": 700},
}
PACK = "queue-lab"
CASES = (
    ("ocr", "push_back(", 24, "queue.push_back(item);", "On-screen text"),
    ("transcript", "drain the buffer", 27, "We drain the buffer before shutdown.", "Speech"),
)
RETRY = ("ocr", "retry_limit", 36, "retry_limit = 5", "On-screen text")
ABSENT = "crystal jellyfish"


@asynccontextmanager
async def local_server(env, source):
    server = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "uvicorn", "clipmind.server:app",
        "--host", "127.0.0.1", "--port", "0", "--no-access-log",
        cwd=source, env=env, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    try:
        startup_log = []
        async with asyncio.timeout(20):
            async for line in server.stdout:
                startup_log.append(line.decode(errors="replace"))
                address = re.search(r"Uvicorn running on (http://127\.0\.0\.1:\d+)", startup_log[-1])
                if address:
                    break
            else:
                raise RuntimeError("Disposable ClipMind server failed to start.\n" + "".join(startup_log))
        yield address[1]
    finally:
        with suppress(ProcessLookupError):
            server.terminate()
        try:
            await asyncio.wait_for(server.wait(), timeout=6)
        except TimeoutError:
            server.kill()
            await server.wait()


async def tab_to(page, target):
    await target.wait_for()
    steps = 0
    while not await target.evaluate("element => element === document.activeElement"):
        if steps == 12:
            raise AssertionError("Keyboard Tab did not reach the expected control in 12 steps")
        await page.keyboard.press("Tab")
        steps += 1
    return steps


async def search(page, query):
    await expect(page.get_by_role("searchbox", name="Search evidence")).to_be_focused()

    def matching_response(response):
        url = urlsplit(response.url)
        return url.path == "/api/search" and parse_qs(url.query).get("q") == [query]

    async with page.expect_response(matching_response) as pending:
        await page.keyboard.press("ControlOrMeta+a")
        await page.keyboard.type(query)
    response = await pending.value
    if not response.ok:
        raise AssertionError(f"Library search returned HTTP {response.status}")
    return (await response.json())["results"]


async def check_hit(page, case, capture, *, allow_missing=False):
    kind, query, timestamp, snippet, label = case
    results = await search(page, query)
    hits = [hit for result in results if result["job_id"] == PACK for hit in result["hits"]]
    matching = [hit for hit in hits if hit["kind"] == kind and hit["timestamp"] == timestamp]
    if allow_missing and not matching:
        return {"query": query, "jump_seconds": timestamp, "return_times_seconds": [hit["timestamp"] for hit in hits]}
    if len(matching) != 1 or matching[0]["text"] != snippet:
        raise AssertionError(f"Search did not return the exact fixture evidence for {query!r}")

    at = f"00:{timestamp:02d}"
    hit = page.locator(f'button.search-hit[data-jump="{PACK}"][data-kind="{kind}"][data-at="{timestamp}"]')
    await expect(hit).to_have_accessible_name(re.compile(rf"{re.escape(snippet)}.*{re.escape(label)}"))
    await expect(hit.locator("time")).to_have_text(at)
    await expect(hit.locator(".hit-kind")).to_have_text(label)
    hit_snippet = hit.locator("span:not(.hit-kind)")
    await expect(hit_snippet).to_have_text(snippet)
    steps = await tab_to(page, hit)
    await expect(hit).to_be_in_viewport()
    focus_visible = await hit.evaluate("element => element.matches(':focus-visible')")
    snippet_overflow = await hit_snippet.evaluate("element => element.scrollHeight - element.clientHeight")
    search_overflow = await page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
    if capture:
        await page.screenshot(path=f"{capture}-result.png", animations="disabled")

    await page.keyboard.press("Enter")
    dialog = page.locator("#frame-dialog[open]")
    await expect(dialog).to_be_visible()
    await expect(dialog.get_by_role("button", name="Close", exact=True)).to_be_focused()
    image = dialog.locator("img")
    await expect(image).to_have_attribute("src", re.compile(rf"^/api/jobs/{PACK}/visual_states/all/"))
    dimensions = await image.evaluate("async image => { await image.decode(); return [image.naturalWidth, image.naturalHeight]; }")
    frame_clock = await dialog.locator("h2").inner_text()
    dialog_overflow = await dialog.evaluate("node => node.scrollWidth - node.clientWidth")

    if kind == "ocr":
        await expect(page.get_by_role("tab", name="Frames")).to_have_attribute("aria-selected", "true")
        row = page.locator("#pane-frames .frame.focus")
        await expect(dialog.locator("#frame-dialog-ocr")).to_have_text(snippet)
        await expect(dialog.locator("#frame-dialog-ocr")).to_be_in_viewport()
        await expect(dialog.locator("h2")).to_have_text(at)
        if capture:
            await page.screenshot(path=f"{capture}-evidence.png", animations="disabled")
        await page.keyboard.press("Escape")
        dismiss_tabs = 0
    else:
        await expect(page.get_by_role("tab", name="Transcript")).to_have_attribute("aria-selected", "true")
        row = page.locator("#pane-transcript .line.focus")
        await expect(dialog.locator("#frame-dialog-speech .current span:last-child")).to_have_text(snippet)
        dismiss_tabs = await tab_to(page, dialog.get_by_role("button", name="View in transcript"))
        await page.keyboard.press("Enter")

    await expect(dialog).to_have_count(0)
    await expect(row).to_have_attribute("data-at", str(timestamp))
    await expect(row).to_contain_text(snippet)
    try:
        await expect(row).to_be_in_viewport(timeout=3000)
        visible_after = True
    except AssertionError:
        visible_after = False
    focused_after = await row.evaluate("element => element === document.activeElement")
    focus_after = await page.evaluate("document.activeElement.id || document.activeElement.tagName.toLowerCase()")
    if capture:
        await page.screenshot(path=f"{capture}-selected-row.png", animations="disabled")

    if kind == "transcript" and capture:
        await check_subtitles(page, snippet)
        await row.focus()
    back_tabs = await tab_to(page, page.get_by_role("button", name="Back to Library", exact=True))
    await page.keyboard.press("Enter")
    return {
        "query": query, "pack": PACK, "source_label": label, "exact_snippet": snippet,
        "return_times_seconds": [item["timestamp"] for item in hits],
        "jump_seconds": timestamp, "nearby_frame_clock": frame_clock, "image_size_px": dimensions,
        "tabs_to_hit": steps, "hit_focus_visible": focus_visible,
        "snippet_vertical_overflow_px": snippet_overflow, "search_horizontal_overflow_px": search_overflow,
        "dismiss_key": "Escape" if kind == "ocr" else "Enter on View in transcript",
        "tabs_to_dismiss_action": dismiss_tabs, "focus_after_modal": focus_after,
        "tabs_to_back_button": back_tabs, "dialog_horizontal_overflow_px": dialog_overflow,
        "target_visible_after_dismissal": visible_after, "target_focused_after_dismissal": focused_after,
    }


async def check_subtitles(page, snippet):
    for extension in ("txt", "srt", "vtt"):
        await page.get_by_label("Transcript format").select_option(extension, timeout=5000)
        async with page.expect_download() as downloading:
            await page.get_by_role("button", name="Save transcript").click()
        item = await downloading.value
        assert item.suggested_filename.endswith("." + extension)
        body = (await item.path()).read_text(encoding="utf-8")
        assert snippet in body
        if extension == "txt":
            assert " --> " not in body
        elif extension == "srt":
            assert "00:00:27,000 --> " in body
        else:
            assert body.startswith("WEBVTT") and "00:00:27.000 --> " in body


async def check_viewport(browser, origin, name, viewport, output):
    context = await browser.new_context(
        viewport=viewport, device_scale_factor=1, locale="en-US", color_scheme="light",
        reduced_motion="reduce", service_workers="block",
    )
    blocked = []

    async def allow_fixture_reads(route):
        request = route.request
        if request.method == "GET" and request.url.startswith(origin + "/"):
            await route.continue_()
        else:
            blocked.append(request.method)
            await route.abort()

    try:
        await context.route("**/*", allow_fixture_reads)
        page = await context.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        await page.goto(origin)
        await expect(page.locator(f'#library [data-open="{PACK}"]')).to_be_visible()
        entry_steps = await tab_to(page, page.get_by_role("button", name="Library", exact=True))
        await page.keyboard.press("Enter")

        checks = {}
        for case in CASES:
            kind = case[0]
            capture = output / f"{name}-{kind}" if (name, kind) in {
                ("desktop", "ocr"), ("small", "transcript"),
            } else None
            checks[kind] = await check_hit(page, case, capture)
        checks["retry_limit"] = await check_hit(page, RETRY, None, allow_missing=True)

        absent_results = await search(page, ABSENT)
        await expect(page.get_by_text("No matching evidence", exact=True)).to_be_visible()
        await expect(page.locator(".search-hit")).to_have_count(0)
        if absent_results or blocked or errors:
            raise AssertionError(f"Unexpected results, requests or page errors: {len(absent_results)}, {blocked}, {errors}")
        return {
            "viewport_px": viewport, "tabs_to_library": entry_steps, "hits": checks,
            "absent_query": ABSENT, "absent_jump_buttons": 0,
            "page_errors": 0, "requests_outside_local_get_allowlist": 0,
        }
    finally:
        await context.close()


async def run(output, source):
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="clipmind-search-ui-") as temporary:
        packs = Path(temporary) / "packs"
        env = {key: value for key, value in os.environ.items() if not key.startswith("CLIPMIND_")}
        env.update(
            CLIPMIND_OUT=str(packs), CLIPMIND_DOUYIN_BROWSER="0", HF_HUB_OFFLINE="1",
            PYTHON_DOTENV_DISABLED="1", PYTHONDONTWRITEBYTECODE="1",
        )
        subprocess.run(
            [sys.executable, "-m", "scripts.timestamp_fixture", "--split", "dev", "--out", str(packs)],
            cwd=ROOT, env=env, check=True, timeout=30, stdout=subprocess.DEVNULL,
        )
        async with local_server(env, source) as origin, async_playwright() as driver:
            browser = await driver.chromium.launch(
                channel="chrome", headless=True,
                args=["--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"],
            )
            try:
                receipt = {"browser": f"Chrome {browser.version}", "fixture_split": "dev", "viewports": {}}
                for name, viewport in VIEWPORTS.items():
                    receipt["viewports"][name] = await check_viewport(browser, origin, name, viewport, output)
            finally:
                await browser.close()
    receipt["passed"] = all(
        hit.get("target_visible_after_dismissal") and hit.get("target_focused_after_dismissal")
        for viewport in receipt["viewports"].values() for hit in viewport["hits"].values()
    )
    (output / "receipt.json").write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if not receipt["passed"]:
        raise SystemExit("An expected evidence row was missing or lost focus or visibility after the modal closed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--server-source", type=Path, default=ROOT, help="Serve an alternate source tree with the same fixtures")
    args = parser.parse_args()
    asyncio.run(run(args.output, args.server_source.resolve()))
