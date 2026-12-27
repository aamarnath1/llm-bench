"""Exercise the real dashboard without downloading models or starting inference."""

from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import Page, expect, sync_playwright


def check_views(page: Page) -> None:
    """Verify beginner defaults and access to advanced controls."""
    find = page.locator
    expect(find(".start-cards a")).to_have_count(3)
    find('.start-cards a[href="#speed-test"]').click()
    expect(find("#preset label:visible")).to_have_count(1)
    find("#more-speed").click()
    expect(find("#preset label:visible")).to_have_count(5)
    find('#preset label:has([value="deep-v1"])').click()
    find("#more-speed").click()
    expect(find('#preset [value="deep-v1"]')).to_be_checked()
    expect(find("#preset label:visible")).to_have_count(2)
    find('[data-link-view="eval"]').click()
    expect(find("#eval-size")).to_contain_text("5 task attempts")
    find("#eval-profile").select_option("reasoning-intermediate")
    expect(find("#eval-size")).to_contain_text("24 task attempts")
    find("#eval-more").click()
    find("#eval-profile").select_option("reasoning96")
    expect(find("#eval-size")).to_contain_text("96 task attempts")
    find("#eval-more").click()
    expect(find("#eval-profile")).to_have_value("quick")
    find('[data-link-view="models"]').click()
    cards = find("#catalog article:visible")
    expect(cards.first).to_be_visible()
    assert cards.count() <= 3
    find("#all-models").click()
    assert cards.count() > 3
    find("#catalog-task").select_option("Code")
    expect(find("#all-models")).to_have_attribute("aria-expanded", "false")
    find("#coding-evidence summary").click()
    expect(find("#coding-evidence")).to_contain_text("60/113")
    find("#catalog-family").select_option("Llama")
    expect(find("#catalog-empty")).to_be_visible()
    expect(find("#coding-evidence")).to_be_hidden()
    find("#clear-filters").click()
    expect(cards.first).to_be_visible()
    for width in (390, 1400):
        page.set_viewport_size({"width": width, "height": 850})
        for view in ("home", "models", "history", "learn", "eval", "benchmark"):
            find(f'[data-link-view="{view}"]').click()
            expect(find(f'[data-view="{view}"]').first).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), view


def main() -> None:
    """Launch source or a packaged executable and inspect the authenticated page."""
    command = sys.argv[1:] or [sys.executable, "bench_web.py"]
    errors = []
    with TemporaryDirectory() as temp, sync_playwright() as tools:
        browser = tools.webkit.launch() if sys.platform == "darwin" else (
            tools.chromium.launch(channel="msedge" if sys.platform == "win32" else "chrome")
        )
        args = ["--port", "0", "--out", str(Path(temp) / "speed"), "--no-browser"]
        with subprocess.Popen(command + args, stderr=subprocess.PIPE, text=True) as proc:
            try:
                for line in proc.stderr:
                    if match := re.search(r"Open (file:.*)", line):
                        page = browser.new_page()
                        page.on("pageerror", lambda error: errors.append(error))
                        page.goto(match[1], wait_until="commit")
                        page.wait_for_url(re.compile(r"^http://127\.0\.0\.1:\d+/$"))
                        check_views(page)
                        assert not errors, errors
                        break
                else:
                    raise RuntimeError("Dashboard failed to start")
            finally:
                proc.terminate()
                browser.close()


if __name__ == "__main__":
    main()
