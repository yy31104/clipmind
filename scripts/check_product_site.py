"""Offline browser checks for the sample lesson and anonymous task export."""
import argparse
import json
from pathlib import Path
from playwright.sync_api import sync_playwright, expect


def verify(out: Path):
    out.mkdir(exist_ok=True, parents=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        for width in (1440, 980, 390, 320):
            page = browser.new_page(viewport={"width": width, "height": 940}, offline=True)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto((Path(__file__).resolve().parents[1] / "site/index.html").as_uri())
            page.screenshot(path=out / f"demo-{width}.png")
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
            expect(page.locator("#time")).to_have_text("00:28", timeout=2500)
            page.locator("#play").click()
            assert not errors, errors
            print(f"{browser.version} / {width}px passed")
            page.close()
        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    verify(parser.parse_args().out)
