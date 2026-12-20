"""Check the real talk, the scripted lesson, task export and offline reader."""
import argparse
import json
import tempfile
import zipfile
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from playwright.sync_api import sync_playwright, expect
from PIL import Image

from clipmind import compact, handoff
from tests.pack_fixture import make_complete_pack
from scripts.build_offline_demo import build


def choose(page, path: Path) -> None:
    # Desktop Chrome on Linux blocks native pickers in windows below 400 x 300.
    # Return to the test width immediately and exercise ZIP drops at that width too.
    viewport = page.viewport_size
    narrow = viewport["width"] < 400
    if narrow:
        page.set_viewport_size({**viewport, "width": 440})
    try:
        with page.expect_file_chooser() as picker:
            page.locator("#open" if path.is_dir() else "#open-zip").click()
        assert picker.value.is_multiple() == path.is_dir()
        picker.value.set_files(path.resolve(), timeout=10000)
    finally:
        if narrow:
            page.set_viewport_size(viewport)


def drop(page, archives: list[Path]) -> None:
    page.evaluate("""files => {
        const data = new DataTransfer();
        files.forEach(bytes => data.items.add(new File([Uint8Array.from(bytes)], 'clip.zip')));
        for (const type of ['dragover', 'drop']) {
            const event = new DragEvent(type, {bubbles:true, cancelable:true, dataTransfer:data});
            document.querySelector('main').dispatchEvent(event);
            if (!event.defaultPrevented) throw new Error('Dropped ZIP could replace the page');
        }
    }""", [list(archive.read_bytes()) for archive in archives])


def verify_reader(page, out: Path, width: int):
    requests = []
    page.on("request", lambda request: requests.append(request.url))
    page.locator("header a[href='reader.html']").click()
    expect(page.locator("#stamp")).to_have_text("Speech · 12:01.76")
    expect(page.locator("#context")).to_contain_text("11:54")
    page.locator("#shot").evaluate("(image) => image.decode()")
    page.screenshot(path=out / f"reader-{width}.png")
    page.locator("#q").fill("ownership")
    expect(page.locator("#stamp")).to_have_text("Screen · 11:54")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.locator("#enlarge").click()
    expect(page.locator("#zoom")).to_be_visible()
    page.keyboard.press("Escape")
    if width in (1440, 390, 320):
        page.on("console", lambda msg: print(f"{width}px: {msg.text}", flush=True))
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            title = "<b>Local</b> notes"
            pack = make_complete_pack(root, title=title)
            for path in pack.rglob("*.jpg"):
                Image.new("RGB", (240, 160), "green").save(path)
            archives = [handoff.export_zip(pack), compact.export_compact_zip(pack),
                        compact.export_compact_zip(pack, image_policy="text")]
            drop(page, archives[:2])
            expect(page.locator("#notice")).to_contain_text("one ZIP")
            expect(page.locator("#origin")).to_contain_text("39C3")
            for index, archive in enumerate(archives):
                drop(page, [archive])
                expect(page.locator("#name")).to_have_text(title)
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                page.locator("#reset").click()
                choose(page, archive)
                expect(page.locator("#name")).to_have_text(title)
                page.locator("#q").fill("\u5411\u91cf")
                expect(page.locator("#stamp")).to_have_text("Screen · 00:02")
                if index == 0:
                    expect(page.locator("#enlarge")).to_be_visible()
                    page.locator("#shot").evaluate("(image) => image.decode()")
                if index == 2:
                    expect(page.locator("#enlarge")).to_be_hidden()
                page.locator("#reset").click()
                folder = root / str(index)
                with zipfile.ZipFile(archive) as z:
                    z.extractall(folder)
                choose(page, folder / pack.name)
                expect(page.locator("#name")).to_have_text(title)
                expect(page.locator("#name b")).to_have_count(0)
                page.locator("#q").fill("retrieval")
                expect(page.locator("#stamp")).to_have_text("Speech · 00:01")
                page.locator("#q").fill("\u5411\u91cf")
                expect(page.locator("#stamp")).to_have_text("Screen · 00:02")
                if index == 0:
                    page.locator("#shot").evaluate("(image) => image.decode()")
                    assert page.locator("#shot").get_attribute("src").startswith("blob:")
                if index == 2:
                    expect(page.locator("#enlarge")).to_be_hidden()
                    expect(page.locator("#context")).to_contain_text("omitted")
                page.locator("#reset").click()
                expect(page.locator("#origin")).to_contain_text("39C3")
            corrupt = root / "bad.zip"
            corrupt.write_bytes(archives[0].read_bytes()[:-2])
            choose(page, corrupt)
            expect(page.locator("#notice")).to_contain_text("ZIP")
            expect(page.locator("#origin")).to_contain_text("39C3")
            # A damaged checksum must not make it through as credible evidence.
            problem = bytearray(archives[0].read_bytes())
            with zipfile.ZipFile(archives[0]) as z:
                name = pack.name + "/manifest.json"
                problem[z.getinfo(name).header_offset + 14] ^= 1
                problem[problem.rindex(name.encode()) - 46 + 16] ^= 1
            corrupt.write_bytes(problem)
            choose(page, corrupt)
            expect(page.locator("#notice")).to_contain_text("checksum")
            expect(page.locator("#origin")).to_contain_text("39C3")
            (pack / "visual_timeline.jsonl").write_text(json.dumps({
                "file": "https://example.test/a.jpg", "start": 2.0
            }))
            choose(page, pack)
            expect(page.locator("#notice")).to_contain_text("missing")
    assert not [url for url in requests if url.startswith(("http:", "https:"))]


def verify_talk(page, bundled: bool):
    panel = page.locator("#demo")
    hits = panel.locator("#talk-results button")
    video = panel.locator("#talk-video")
    query = panel.locator("#talk-query")
    expect(panel).to_be_visible()
    expect(panel.locator(".viewer")).to_be_in_viewport()
    expect(hits).to_have_count(3)
    expect(hits.first).to_contain_text("_borrow")
    expect(page.locator("#talk-time")).to_have_text("11:54")
    page.keyboard.press("/")
    expect(query).to_be_focused()
    query.fill("ownership")
    query.press("Enter")
    expect(hits).to_have_count(1)
    expect(hits.first).to_contain_text("Screen")
    panel.locator('[data-kind="speech"]').click()
    expect(hits).to_have_count(0)
    panel.get_by_role("button", name="string that is moved").click()
    expect(page.locator("#talk-time")).to_have_text("12:01.76")
    expect(page.locator("#talk-caption")).to_contain_text("string that is moved")
    expect(hits).to_have_count(1)
    expect(hits.first).to_contain_text("Speech")
    if bundled:
        page.wait_for_function("""() => {
            const v = document.querySelector("video");
            return v.readyState >= 2 && !v.seeking && Math.abs(v.currentTime - 11.2) < 0.02;
        }""")
        assert video.evaluate("v => v.paused && v.videoWidth === 1920 && v.duration > 35")
        panel.locator("#talk-sound").click()
        panel.locator("#talk-play").click()
        page.wait_for_function("() => document.querySelector('video').currentTime > 11.6")
        panel.locator("#talk-toggle").click()
        assert video.evaluate("v => v.paused && v.muted")
        panel.locator("#talk-seek").press("Home")
        expect(page.locator("#talk-time")).to_have_text("11:50")
        panel.get_by_role("button", name="ownership", exact=True).click()
        page.wait_for_function("() => Math.abs(document.querySelector('video').currentTime - 3.44) < 0.02")
    else:
        assert video.evaluate("v => !v.currentSrc && v.paused")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def verify_static_host(browser, directory):
    # SimpleHTTPRequestHandler replies with 200 even for a media range request.
    # A clock update alone cannot prove that the browser moved to the frame.
    handler = partial(SimpleHTTPRequestHandler, directory=directory)
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        page = browser.new_page(viewport={"width": 1280, "height": 720})
        try:
            origin = f"http://127.0.0.1:{server.server_port}/"
            requests = []
            page.on("request", lambda r: requests.append(r.url.removeprefix("blob:")))
            page.goto(origin)
            verify_talk(page, True)
            assert all(url.startswith(origin) for url in requests), requests
        finally:
            page.close()
            server.shutdown()


def verify(out: Path, source: Path | None = None):
    out.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory() as work, sync_playwright() as pw:
        demo = Path(work) / "demo.zip"
        build(demo, source=source)
        with zipfile.ZipFile(demo) as z:
            z.extractall(work)
        for width in (1440, 980, 390, 320):
            browser = pw.chromium.launch(channel="chrome", headless=True)
            page = browser.new_page(viewport={"width": width, "height": 940}, offline=True)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            remote = []
            page.on("request", lambda r: remote.append(r.url) if r.url.startswith(("http:", "https:")) else None)
            start = (Path(work) / "index.html" if source or width in (1440, 320)
                     else Path(__file__).resolve().parents[1] / "site/index.html")
            page.goto(start.as_uri())
            page.locator("#talk-still").evaluate("img => img.decode()")
            page.screenshot(path=out / f"demo-{width}.png")
            verify_talk(page, bool(source))
            assert not remote, remote
            page.locator("#lesson summary").click()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), width
            expect(page.locator("#hits button")).to_have_count(2)
            page.locator("#hits button").first.click()
            expect(page.locator("#code")).to_have_text("retry_limit = 1")
            page.locator('[data-filter="speech"]').click()
            expect(page.locator("#count")).to_have_text("0 hits")
            page.locator("#trial").click()
            page.get_by_text("Start", exact=True).click()
            expect(page.locator("#progress")).to_be_visible()
            page.locator("#q").fill("retry_limit")
            page.locator("#hits button").last.click()
            expect(page.locator("#code")).to_have_text("retry_limit = 5")
            page.locator("#q").fill("drain")
            page.locator("#q").press("Enter")
            expect(page.locator("#time")).to_have_text("00:27")
            expect(page.locator("#subtitle")).to_contain_text("drain")
            with page.expect_download() as downloaded:
                page.locator("#finish").click()
            data = json.loads(downloaded.value.path().read_bytes())
            assert data["retry"] and data["buffer"] and data["clicks"] == 2
            assert set(data) == {"sample", "retry", "buffer", "clicks", "seconds"}
            page.locator("#play").click()
            expect(page.locator("#time")).not_to_have_text("00:27", timeout=5000)
            page.locator("#play").click()
            try:
                verify_reader(page, out, width)
            except Exception:
                print(f"{width}px: {errors=}, notice={page.locator('#notice').text_content()!r}", flush=True)
                raise
            assert not errors, errors
            if source and width == 1440:
                verify_static_host(browser, work)
            print(f"{browser.version} / {width}px passed")
            browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--xous-source", type=Path, help="Also test playback of the local excerpt")
    args = parser.parse_args()
    verify(args.out, args.xous_source)
