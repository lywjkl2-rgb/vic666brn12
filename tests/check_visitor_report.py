"""Optional offline browser checks. Requires Playwright and Chromium."""
import json
from pathlib import Path
import shutil

from playwright.sync_api import sync_playwright

REPORT = Path(__file__).resolve().parents[1] / "research/step-38.html"


def check(page):
    errors = []
    page.on("pageerror", lambda error: errors.append(error))
    page.set_content(REPORT.read_text(encoding="utf-8"))
    assert page.inner_text("#headline") == "14개 항목 중 14개 일치"
    for width in (320, 375, 960):
        page.set_viewport_size(dict(width=width, height=1100))
        for summary in page.locator("summary").all():
            summary.click()
        assert page.evaluate("document.documentElement.scrollWidth") <= width
        for summary in page.locator("summary").all():
            summary.click()
    # Compare the range formula against exhaustive integer starting remainders.
    for d in (50, 100, 800, 1600):
        for n in (0, d-1, d, d+1, 2*d-1, 2*d):
            for zero in (True, False):
                value = page.evaluate("([n,z,d])=>estimate(n,n,1,z,d)", [n, zero, d])
                options = {(n+i)//d for i in range(1 if zero else d)}
                assert value == dict(d=d, min=min(options), max=max(options), possible=1 in options)

    for kind, lo, hi in (("home", 55, 65), ("away", 870, 1000)):
        page.select_option("#kind", kind)
        assert not page.is_checked("#clean")
        sample = dict(start=10, end=20, before=0, after=1, low=lo, high=hi, version="1.2.3")
        for k, v in sample.items():
            page.fill("#"+k, str(v))
        assert page.is_disabled("#save")
        page.check("#setup")
        page.check("#clean")
        assert "모두 가능" in page.inner_text("#status")
        page.select_option("#initial", "zero")
        assert "만 관측" in page.inner_text("#status")
        with page.expect_download() as dl:
            page.click("#save")
        rec = json.loads(dl.value.path().read_text(encoding="utf-8"))
        assert rec["kind"] == kind and [x["possible"] for x in rec["results"]] == [True, False]
        page.fill("#after", "3")
        assert "맞지" in page.inner_text("#status")
        page.fill("#start", "22")
        assert page.is_disabled("#save")
        page.fill("#start", "10")
        page.fill("#high", "")
        assert page.is_disabled("#save")
    assert not errors, errors


if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        check(browser.new_page(offline=True))
        browser.close()
