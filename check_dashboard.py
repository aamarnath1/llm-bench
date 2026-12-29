"""Exercise the real dashboard without downloading models or starting inference."""

from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch

from playwright.sync_api import Page, Route, expect, sync_playwright

from bench_catalog import GIB, model_guide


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
    if find("#theme").count():
        before = find("#theme").get_attribute("aria-label")
        find("#theme").press("Enter")
        expect(find("#theme")).not_to_have_attribute("aria-label", before)
        page.reload(wait_until="domcontentloaded")
        expect(find("#theme")).not_to_have_attribute("aria-label", before)
    for width in (390, 1160, 1400):
        page.set_viewport_size({"width": width, "height": 850})
        for view in ("home", "models", "history", "learn", "eval", "benchmark"):
            find(f'[data-link-view="{view}"]').click()
            expect(find(f'[data-view="{view}"]').first).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), view


def check_recommendations(page: Page) -> None:
    """Use isolated browser fixtures. No grades or measurements are saved to disk."""
    hw = dict(cpu="fixture", system="Windows", ram_total_bytes=32 * GIB,
              adapters=[dict(name="fixture", dedicated_bytes=12 * GIB)])
    with patch("bench_catalog.read_hardware", return_value=hw):
        guide = model_guide()
    tags = ["qwen2.5-coder:7b-instruct-q4_K_M", "codegemma:7b"]
    catalog = {m["tag"]: m["checked_digest"].ljust(64, "0") for m in guide["models"]}
    digests = {tag: catalog[tag] for tag in tags}
    models = dict(models=tags, model_digests=digests, catalog_digests=digests,
                  catalog_installed={t: t for t in tags})
    scores = {digests[t]: {"programs": [i, 6]} for i, t in enumerate(tags)}
    quality = dict(scores=scores, profile="programs", think="off")
    runs = [dict(model=dict(name=t, digest=digests[t]), host_hardware=hw, run_id=str(i) * 32,
                 started_at="2026-01-01", ollama_version="fixture", status="complete",
                 preset=dict(id="short-v1", repetitions=5),
                 summary=dict(completed=5, placement=["GPU"], observed_contexts=[2048],
                              metrics=dict(first_text_ms=dict(n=5, median=100 + i))))
            for i, t in enumerate(tags)]
    unexpected = []

    def guard(route: Route) -> None:
        """Block side effects during setup and record any unexpected attempts."""
        if route.request.method == "POST":
            unexpected.append(route.request.url)
            route.abort()
        else:
            route.fallback()

    page.route("**/api/guide", lambda r: r.fulfill(json=guide))
    page.route("**/api/models", lambda r: r.fulfill(json=models))
    page.route("**/api/history", lambda r: r.fulfill(json={"runs": runs}))
    page.route("**/api/eval", lambda r: r.fulfill(
        json=quality if r.request.headers.get("x-llm-bench-view") == "guide" else {"status": "idle"}
    ))
    for endpoint in ("pull", "run", "references", "eval"):
        page.route(f"**/api/{endpoint}", guard)
    page.reload(wait_until="domcontentloaded")
    find = page.locator
    find('[data-link-view="models"]').click()
    refs = find("#online")
    find("#online").locator("xpath=ancestor::details/summary").click()
    previous = refs.is_checked()
    page.route("**/api/references", lambda r: r.fulfill(status=409, json={"error": "Offline"}))
    refs.click()
    expect(find("#update-status")).to_contain_text("Offline")
    expect(refs).to_be_checked(checked=previous)
    find("#catalog-task").select_option("Code")
    pick = find("#catalog article:has(.pick:visible)")
    expect(pick).to_have_attribute("data-tag", tags[1])
    expect(pick).to_contain_text("1/6 full passes")
    find("#catalog-priority").select_option("size")
    expect(pick).to_have_attribute("data-tag", tags[0])
    expect(pick).to_contain_text("Smallest download")
    find("#catalog-priority").select_option("speed")
    expect(pick).to_have_attribute("data-tag", tags[0])
    expect(pick).to_contain_text("Shortest typical wait")
    pick.locator("button[data-model]").click()
    expect(find("#model")).to_have_value(tags[0])
    expect(find('#preset input:checked')).to_have_value("short-v1")
    find('[data-link-view="models"]').click()
    find("#catalog-priority").select_option("local")
    limits = {tag: dict(limit=131072, digest=digests[tag]) for tag in tags}
    page.route("**/api/context", lambda r: r.fulfill(json=limits))
    pick.get_by_role("button", name="Compare", exact=True).click()
    expect(find("#pick-a")).to_have_value(tags[1])
    find("#pick-b").select_option(tags[1])
    expect(find("#pick-info")).to_contain_text("same model")
    missing = next(t for t in catalog if t not in tags)
    find("#pick-b").select_option(missing)
    expect(find("#pick-info button")).to_contain_text("GB")
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.set_viewport_size({"width": 1400, "height": 850})
    expect(find("#pick-start")).to_be_disabled()
    find("#pick-b").select_option(tags[0])
    find("#pick-test").select_option("context-64k")
    expect(find("#pick-info")).to_contain_text("No matching check")
    find("#pick-test").select_option("context-256k")
    expect(find("#pick-info")).to_contain_text("Choose a shorter")
    expect(find("#pick-start")).to_be_disabled()
    find("#pick-test").select_option("context-64k")
    find("#pick-start").click()
    expect(find("#eval-profile")).to_have_value("context-64k")
    expect(find("#eval-compare")).to_have_value(tags[0])
    expect(find("#eval-size")).to_contain_text("8 task attempts")
    expect(find("#eval-think")).to_be_disabled()
    find("#pair-priority").select_option("wait")
    find("#eval-third").select_option(tags[0])
    expect(find("#eval-run")).to_be_disabled()
    expect(find("#eval-duplicate")).to_be_visible()
    expect(find("#eval-size")).to_contain_text("12 task attempts")
    find("#eval-third").select_option("")
    expect(find("#eval-run")).to_be_enabled()
    assert not unexpected, unexpected
    find('[data-link-view="models"]').click()
    pick.locator(".check-quality").click()
    expect(find("#eval-model")).to_have_value(tags[1])
    expect(find("#eval-profile")).to_have_value("programs")
    expect(find("#eval-size")).to_contain_text("6 task attempts")
    digests[tags[1]] = "f" * 64
    runs[0]["host_hardware"] = dict(hw, cpu="different")
    find("#eval-refresh").click()
    find('[data-link-view="history"]').click()
    find("#refresh-history").click()
    if find("#run-evidence").count():
        expect(find("#run-snapshots")).to_contain_text("100 ms")
        expect(find("#run-snapshots")).to_contain_text("101 ms")
        expect(find("#compare-rows tr").first).to_be_hidden()
        find("#run-evidence > summary").click()
        expect(find("#compare-rows tr").first).to_be_visible()
    find('[data-link-view="models"]').click()
    find("#catalog-task").select_option("Code")
    find("#catalog-priority").select_option("speed")
    expect(find("#selection-reason")).to_contain_text("Run Quick text")
    expect(pick).to_have_attribute("data-tag", tags[0])
    expect(pick).not_to_contain_text("first words")
    find("#all-models").click()
    expect(find(f'article[data-tag="{tags[1]}"] .fit-label')).to_have_text("Fit unknown")


def check_review(page: Page) -> None:
    """Exercise the local feedback file and filtering outside the initial visible batch."""
    find = page.locator
    find('[data-link-view="home"]').click()
    find("#feedback summary").click()
    find("#feedback-outcome").select_option(index=2)
    find("#feedback-note").fill("Where do I find the report?")
    with page.expect_download() as feedback:
        find("#save-feedback").click()
    lines = feedback.value.path().read_text(encoding="utf8").splitlines()
    assert lines == [find(".version").inner_text(), find("#feedback-outcome").input_value(),
                     "Where do I find the report?"]
    tasks = [dict(id=f"example-{i}", group="demo", rep=1, status="ok", text="answer",
                  checks=[], score=int(i != 29)) for i in range(30)]
    result = dict(model="example", tasks=tasks, summary=dict(overall=29 / 30, errors=0, others=[]))
    data = dict(status="complete", runtime="Ollama", profile="quick", reps=1, think="off",
                results=[result], report="/eval-reports/" + "a" * 32 + "/report.md",
                pack=dict(tasks=30, sha256="f" * 64, name="example"))
    page.route("**/api/eval", lambda route: route.fulfill(json=data))
    find('[data-link-view="eval"]').click()
    rows = find(".question-review summary")
    expect(rows).to_have_count(12)
    search = find(".review-toolbar input")
    search.fill("example 29")
    expect(rows).to_have_count(1)
    expect(rows.first).to_contain_text("example 29")
    search.fill("")
    expect(rows).to_have_count(12)
    find(".question-review .review-action").first.click()
    expect(rows).to_have_count(24)
    find(".question-review select").select_option("misses")
    expect(rows).to_have_count(1)
    expect(rows.first).to_contain_text("example 29")
    rows.first.click()
    expect(find(".question-review .eval-grid")).to_contain_text("answer")
    find(".question-review select").select_option("all")
    find(".question-review .review-action").last.click()
    expect(rows).to_have_count(30)
    expect(find("#eval-results .pass-meter")).to_have_attribute("value", "29")
    saved = dict(id="b" * 32, models=["earlier"], modified=1000, status="stopped")
    old = dict(data, results=[dict(result, model="earlier")], status="stopped",
               report="/eval-reports/" + saved["id"] + "/report.md")
    page.route("**/api/quality-history", lambda r: r.fulfill(json={"reports": [saved]}))
    page.route("**/api/quality-history/*", lambda r: r.fulfill(json=old))
    find('[data-link-view="history"]').click()
    find("#quality-tab").click()
    expect(find("#archive-status")).to_contain_text("Incomplete")
    expect(find("#archive-content .eval-card h3")).to_have_text("earlier")
    expect(find("#archive-download")).to_have_attribute("href", old["report"])
    expect(find("#speed-archive")).to_be_hidden()
    check_three_reports(page)
    find("#speed-tab").click()
    expect(find("#speed-archive")).to_be_visible()
    find('[data-link-view="eval"]').click()
    expect(find("#eval-results .eval-card h3")).to_have_text("example")
    find('a.hint[href="#learn-quality"]').click()
    expect(find("#learn-quality")).to_be_focused()
    expect(find("#learn details")).to_have_count(0)
    find('[href="#learn-tokens"]').click()
    expect(find("#token-pieces span")).to_have_count(6)
    for text, ids in (("unbelievable", ["359", "32898", "24694"]),
                      ("rain", ["30193"]), ("rain with a leading space", ["11422"])):
        find("#token-example").select_option(label=text)
        expect(find("#token-pieces small")).to_have_text(ids)
    expect(find("#learn a[href*='medium.com']")).to_have_count(1)
    find('[data-link-view="home"]').click()
    expect(find(".local-path li")).to_have_count(4)
    expect(find(".local-path li").last).to_be_visible()
    find('[data-goal="Code"]').click()
    expect(find("#catalog-task")).to_have_value("Code")
    find('a.hint[href="#learn-memory"]').click()
    expect(find("#learn-memory")).to_be_visible()
    find('[data-link-view="benchmark"]').click()
    find("#more-speed").click()
    find('#preset label:has([value="deep-v1"])').click()
    find("#quick-reset").click()
    expect(find('#preset [value="short-v1"]')).to_be_checked()
    expect(find("#preset label:visible")).to_have_count(1)
    find('a.hint[href="#learn-speed"]').click()
    expect(find("#learn-speed")).to_be_focused()


def check_three_reports(page: Page) -> None:
    """Review reordered saved replies, unsupported tasks and mismatched settings."""
    ids = ["c" * 32, "d" * 32]
    reports = []
    states = {}
    for i, names in enumerate((["small"], ["medium", "large"])):
        reports.append(dict(id=ids[i], models=names, modified=1001 + i,
                            status="complete", runtime="Ollama", profile="quick"))
        results = []
        for name in names:
            tasks = [dict(id=k, group="demo", rep=1, status="ok", stop="answered",
                          text=name + k, score=1, checks=[]) for k in ("one", "two")]
            if name == "small":
                tasks[0].update(status="error", unsupported="No tools", score=0)
            if name == "medium":
                tasks.reverse()
                tasks[0]["score"] = 0
            summary = dict(overall=0.5, errors=int(name == "small"), others=[])
            results.append(dict(model=name, digest=name[0] * 64, ollama_version="fixture",
                                summary=summary, tasks=tasks))
        base = "/eval-reports/" + ids[i]
        states[ids[i]] = dict(reports[-1], results=results, report=base + "/report.md",
                              evidence=base + "/evidence.zip", hardware_key="fixture",
                              pack=dict(name="fixture", sha256="f" * 64, tasks=2),
                              reps=1, think="off")
    page.route("**/api/quality-history", lambda r: r.fulfill(json={"reports": reports}))
    page.route("**/api/quality-history/*", lambda r: r.fulfill(
        json=states[r.request.url.split("/")[-1]]))
    page.locator("#reload-archive").click()
    page.locator("#join-choice").select_option(ids[1])
    root = page.locator("#archive-content")
    expect(root.locator(".shared-score")).to_have_text([
        f"{n}/1 shared questions passed every time" for n in (1, 0, 1)])
    expect(root.locator("a[data-report-path]")).to_have_count(2)
    root.locator(".question-review select").select_option("unsupported")
    expect(root.locator(".eval-row")).to_have_count(1)
    root.locator(".eval-row summary").click()
    expect(root.locator(".eval-row")).to_contain_text("mediumone")
    states[ids[1]]["hardware_key"] = "different"
    page.locator("#reload-archive").click()
    expect(page.locator("#archive-status")).to_contain_text("matching hardware")
    expect(root.locator(".eval-card")).to_have_count(0)


def main() -> None:
    """Launch source or a packaged executable and inspect the authenticated page."""
    command = sys.argv[1:] or [sys.executable, "bench_web.py"]
    errors = []
    with TemporaryDirectory() as temp, sync_playwright() as tools:
        browser = tools.webkit.launch() if sys.platform == "darwin" else (
            tools.chromium.launch(channel="msedge" if sys.platform == "win32" else "chrome")
        )
        args = ["--port", "0", "--out", str(Path(temp) / "speed"), "--no-browser"]
        isolated = "--ollama-port" in command
        with subprocess.Popen(command + args, stderr=subprocess.PIPE, text=True,
                              cwd=temp if isolated else None) as proc:
            try:
                for line in proc.stderr:
                    if match := re.search(r"Open (file:.*)", line):
                        # Keep HTTP logging from blocking a child with a small stderr pipe.
                        Thread(target=proc.stderr.read, daemon=True).start()
                        page = browser.new_page()
                        page.on("pageerror", lambda error: errors.append(error))
                        page.goto(match[1], wait_until="commit")
                        page.wait_for_url(re.compile(r"^http://127\.0\.0\.1:\d+/$"))
                        if isolated:
                            expect(page.locator("#first-run-message")).to_contain_text(
                                "connection", timeout=15000)
                            expect(page.locator("#first-run-button")).to_be_hidden()
                            expect(page.locator("#eval-run")).to_be_disabled()
                            expect(page.locator("#online")).not_to_be_checked()
                        check_views(page)
                        check_recommendations(page)
                        if not isolated:
                            check_review(page)
                        assert not errors, errors
                        break
                else:
                    raise RuntimeError("Dashboard failed to start")
            finally:
                proc.terminate()
                browser.close()


if __name__ == "__main__":
    main()
