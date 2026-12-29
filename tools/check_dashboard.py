"""Exercise the real dashboard without downloading models or starting inference."""

import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch

from playwright.sync_api import Page, Route, expect, sync_playwright

from bench_catalog import GIB, model_guide


AXE = os.getenv("BENCH_AXE")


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
    for width in (320, 390, 768, 1024, 1280, 1440):
        page.set_viewport_size({"width": width, "height": 850})
        for view in ("home", "models", "history", "learn", "eval", "benchmark"):
            find(f'[data-link-view="{view}"]').click()
            expect(find(f'[data-view="{view}"]').first).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), view
            if width == 1440 and len(sys.argv) == 1 and AXE:
                for _ in range(2):
                    check_accessibility(page)
                    find("#theme").click()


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
    expect(find(".catalog article:visible .package-size").first).to_contain_text("Download size")
    expect(find(".catalog article:visible .working-memory").first).to_contain_text("Estimated memory")
    find('[data-link-view="home"]').click()
    expect(find("#first-run-title")).to_have_text("Test an installed model")
    expect(find("#setup-steps")).to_be_hidden()
    expect(find("#first-run-message")).to_contain_text("five replies")
    expect(find("#first-run-button")).to_have_text("Run answer test")
    find('[data-link-view="models"]').click()
    find("#catalog-priority").select_option("range")
    find("#catalog-context").select_option("1024")
    expect(find("#length-warning")).to_be_visible()
    expect(find("#catalog .pick:visible")).to_have_count(0)
    find("#catalog-family").select_option("Muse Glimmer")
    expect(find("#catalog article:visible")).to_contain_text("Muse Glimmer 1.5")
    find("#clear-filters").click()
    expect(find("#length-warning")).to_be_hidden()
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
    find("#pick-a").select_option(tags[0])
    find("#pick-a").select_option(tags[1])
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
    page.locator("#archive-choice").select_option(ids[1])
    page.locator("#archive-choice").select_option(ids[0])
    page.locator("#join-choice").select_option(ids[1])
    root = page.locator("#archive-content")
    expect(root.locator(".shared-score")).to_have_text([
        f"{n}/1 shared questions passed" for n in (1, 0, 1)])
    expect(root.locator("a[data-report-path]")).to_have_count(2)
    root.locator(".question-review select").select_option("unsupported")
    expect(root.locator(".eval-row")).to_have_count(1)
    root.locator(".eval-row summary").click()
    expect(root.locator(".eval-row")).to_contain_text("mediumone")
    expect(root).to_contain_text("1 of 2 questions comparable")
    for _ in range(2):
        check_accessibility(page)
        page.locator("#theme").click()
    for key, changed, reason in (
        ("hardware_key", "different", "different hardware"),
        ("think", "on", "thinking settings"),
        ("reps", 2, "same number of passes"),
        ("pack", dict(tasks=2, sha256="e" * 64), "question set changed"),
    ):
        original = states[ids[1]][key]
        states[ids[1]][key] = changed
        page.locator("#reload-archive").click()
        expect(page.locator("#archive-status")).to_contain_text(reason)
        expect(root.locator(".eval-card")).to_have_count(0)
        states[ids[1]][key] = original


def check_catalog_actions(page: Page, models: dict) -> None:
    """Test every model card in installed and missing states without local downloads."""
    find = page.locator
    tasks = {row["tag"]: row["task"] for row in page.evaluate(
        "async () => (await request('/api/guide')).models")}
    digests = {tag: f"{i:064x}" for i, tag in enumerate(tasks, 1)}
    models.update(models=list(tasks), model_digests=digests,
                  catalog_installed={tag: tag for tag in tasks})

    def show_all() -> None:
        """Return to the full list after setting up a test."""
        find('[data-link-view="models"]').click()
        if find("#all-models").get_attribute("aria-expanded") == "false":
            find("#all-models").click()
        expect(find("#catalog article:visible")).to_have_count(len(tasks))

    page.reload()
    show_all()
    for tag, task in tasks.items():
        card = find(f'#catalog article[data-tag="{tag}"]')
        card.get_by_role("button", name="Compare", exact=True).click()
        assert tag in (find("#pick-a").input_value(), find("#pick-b").input_value())
        card.locator("button[data-model]").click()
        expect(find("#model")).to_have_value(tag)
        show_all()
        card.locator(".check-quality").click()
        if task == "Images and text":
            expect(find("#model")).to_have_value(tag)
            expect(find("#preset input:checked")).to_have_value("vision-v1")
        else:
            expect(find("#eval-model")).to_have_value(tag)
            profile = {"Code": "programs", "Reasoning": "reasoning-intermediate"}
            expect(find("#eval-profile")).to_have_value(profile.get(task, "quick"))
        show_all()
    models.update(models=[], model_digests={}, catalog_installed={})
    page.reload()
    show_all()
    for tag in tasks:
        card = find(f'#catalog article[data-tag="{tag}"]')
        with page.expect_request("**/api/pull") as pull:
            card.locator("button[data-model]").click()
        assert pull.value.post_data_json["model"] == tag
        card.get_by_role("button", name="Compare", exact=True).click()
        find("#pick-b").select_option("")
        find("#pick-a").select_option(tag)
        button = find("#pick-info button")
        expect(button).to_contain_text("GB")
        with page.expect_request("**/api/pull") as pull:
            button.click()
        assert pull.value.post_data_json["model"] == tag


def check_accessibility(page: Page) -> None:
    """Check the current view against the automated WCAG A and AA rules in CI."""
    if not AXE:
        return
    errors = page.evaluate("""async () => (await axe.run(document, {
      runOnly: {type: 'tag', values: ['wcag2a','wcag2aa','wcag21a','wcag21aa']}
    })).violations.map(v=>[v.id,v.nodes.map(n=>n.target)])""")
    assert not errors, errors


def check_controls(page: Page) -> None:
    """Exercise the remaining dashboard controls with every POST intercepted."""
    find = page.locator
    names = ["first", "second", "third"]
    models = dict(models=names, model_digests={n: n * 20 for n in names},
                  starter=names[0], downloads_supported=True)
    quality = dict(status="idle")
    speed = dict(running=False, pull=dict(status="idle"), exports=[])
    posts = []

    def intercept(route: Route) -> None:
        """Keep tests independent of installed models and network access."""
        path = route.request.url.split("/api/")[-1]
        if route.request.method == "POST":
            posts.append((path, route.request.post_data_json))
            route.fulfill(status=409, json={"error": "Simulated rejection"})
        elif path == "models":
            route.fulfill(status=503 if "error" in models else 200, json=models)
        elif path in ("run", "eval"):
            route.fulfill(json=speed if path == "run" else quality)
        elif path.startswith(("lm-studio/models", "compatible/models")):
            route.fulfill(json=dict(models=names, port=8080))
        else:
            route.fallback()

    page.route("**/api/**", intercept)
    page.add_init_script("""Object.defineProperty(navigator, "clipboard",
        {value: {writeText: async text => {window.copied = text;}}})""")

    def go(view: str) -> None:
        """Use the visible navigation to reach each view."""
        find(f'[data-link-view="{view}"]').click()

    def post(button: str) -> None:
        """Check that an explicit action reached the intercepted endpoint."""
        with page.expect_response(lambda r: r.request.method == "POST" and r.status == 409):
            find("#" + button).click()

    page.reload()
    go("home")
    find("#open-start-guide").click()
    expect(find("#start-guide")).to_contain_text("LM Studio")
    find("#start-guide button").click()
    find("#open-prompts").click()
    find("#lesson").select_option("speed")
    find("#copy-lesson").click()
    assert page.evaluate("window.copied") == find("#lesson-text").input_value()
    find("#prompts button.quiet").click()
    find("#first-run-model").select_option("second")
    post("first-run-button")
    assert posts[-1] == ("run", dict(model="second", preset="answer-v1"))
    go("learn")
    for name in ("token-rate", "context-used", "parameter-count", "gpu-share"):
        find("#" + name).press("End")
        find("#" + name).press("ArrowLeft")
    find("#precision").select_option("8")
    expect(find("#context-left")).to_contain_text("100 left")
    go("models")
    find("#refresh-hardware").click()
    find("#catalog-fit").select_option(index=1)
    find("#clear-filters").click()
    find("#online").locator("xpath=ancestor::details/summary").click()
    post("update-data")
    invalid = dict(name="broken.gguf", mimeType="application/octet-stream", buffer=b"bad")
    find("#gguf-file").set_input_files(invalid)
    expect(find("#gguf-status")).to_contain_text("Could not read")
    go("benchmark")
    find("#machine-report").set_input_files(dict(name="bad.json", mimeType="application/json",
                                                buffer=b"{"))
    find("#refresh").click()
    find("#model").select_option("first")
    post("run")
    for provider in ("lm-studio", "compatible", "basalt", "basalt-alt", "jan", "vllm"):
        find("#compatible-provider").select_option(provider)
        prefix = "lm" if provider == "lm-studio" else "compatible"
        find("#" + prefix + "-refresh").click()
        find("#" + prefix + "-model").select_option("third")
        post(prefix + "-run")
        if prefix == "compatible":
            post("compatible-full")
    go("eval")
    find("#eval-provider").select_option("ollama")
    find("#eval-model").select_option("first")
    if not find("#eval-compare").is_visible():
        find("#eval-compare").locator("xpath=ancestor::details/summary").click()
    find("#eval-compare").select_option("second")
    find("#eval-third").select_option("third")
    find("#eval-reps").select_option("2")
    find("#eval-think").select_option("on")
    expect(find("#eval-size")).to_contain_text("30 task attempts")
    post("eval-run")
    assert posts[-1][1]["models"] == names
    quality.update(status="running", done=1, total=5, profile="quick", current_model="first")
    page.reload()
    post("eval-stop")
    post("active-test-stop")
    quality.update(status="stopped", resume="a" * 32, plan=dict(models=["first"]))
    go("home")
    go("eval")
    post("eval-resume")
    quality.clear()
    quality.update(status="idle")
    speed.update(running=True)
    go("benchmark")
    page.reload()
    post("stop")
    speed.update(running=False, exports=["result.json"], pull=dict(status="complete", model="first"))
    empty = {k: dict(n=0) for k in ("wall_ms", "first_text_ms", "decode_tps", "prefill_tps")}
    speed["result"] = dict(run_id="e" * 32, status="complete", trials=[], model=dict(name="first"),
                           preset=dict(id="short-v1", options=dict(num_ctx=2048, num_predict=256)),
                           summary=dict(metrics=empty, observed_contexts=[], placement=[],
                                        completed=1, attempted=1))
    page.reload()
    find("#open-handoff").click()
    find("#handoff-model").select_option("first")
    find("#handoff-target").select_option("Aider")
    find("#copy-handoff").click()
    find("#handoff-dialog button.quiet").click()
    post("retry-answer")
    go("models")
    find("#test-downloaded-model").click()
    expect(find("#model")).to_be_visible()
    expect(find("#model")).to_have_value("first")
    empty["first_text_ms"].update(n=1, median=100)
    page.reload()
    go("benchmark")
    find("#run-tested-quality").click()
    go("history")
    find("#speed-tab").click()
    for field in ("run-a", "run-b"):
        find("#" + field).select_option(index=1)
    speed.clear()
    speed.update(running=False, exports=[], pull=dict(status="idle"))
    models.clear()
    models.update(error="Offline", ollama_installed=False)
    go("home")
    page.reload()
    expect(find("#setup-steps li")).to_have_count(3)
    expect(find("#ide-help")).to_be_visible()
    expect(find("#studio-help")).to_be_visible()
    find("#studio-help a[href='#lm-studio']").click()
    expect(find("#lm-studio")).to_be_visible()
    go("home")
    find("#first-run-copy").click()
    find("#first-run-refresh").click()
    go("benchmark")
    find("#compatible-provider").select_option("ollama")
    find("#check-ollama").click()
    models.clear()
    models.update(models=[], downloads_supported=False, starter="first")
    page.reload()
    find("#refresh-after-update").click()
    models["downloads_supported"] = True
    page.reload()
    post("download")
    go("home")
    post("first-run-download")
    check_catalog_actions(page, models)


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
                        if len(sys.argv) == 1:
                            if AXE:
                                page.add_init_script(path=AXE)
                            page.add_init_script("""for (const event of ["click","change","input"]) {
                              document.addEventListener(event, e => {
                                const id = e.target.closest("button,input,select,textarea")?.id;
                                if (id) sessionStorage.setItem("qa." + id, "1");
                              }, true);
                            }""")
                        page.goto(match[1], wait_until="commit")
                        page.wait_for_url(re.compile(r"^http://127\.0\.0\.1:\d+/$"))
                        if isolated:
                            expect(page.locator(".version")).to_have_text("Beta 13")
                            expect(page.locator("#first-run-message")).to_contain_text(
                                "connection", timeout=15000)
                            expect(page.locator("#first-run-button")).to_be_hidden()
                            expect(page.locator("#eval-run")).to_be_disabled()
                            expect(page.locator("#online")).not_to_be_checked()
                        check_views(page)
                        check_recommendations(page)
                        if not isolated:
                            check_review(page)
                            if len(sys.argv) == 1:
                                check_controls(page)
                                missed = page.evaluate("""() => [...document.querySelectorAll(
                                  'button[id],input[id],select[id],textarea:not([readonly])[id]'
                                )].filter(el=>!sessionStorage.getItem("qa."+el.id)).map(el=>el.id)""")
                                assert not missed, missed
                        assert not errors, errors
                        break
                else:
                    raise RuntimeError("Dashboard failed to start")
            finally:
                proc.terminate()
                browser.close()


if __name__ == "__main__":
    main()
