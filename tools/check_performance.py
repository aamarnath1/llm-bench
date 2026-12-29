"""Measure synthetic dashboard interactions against a specified source checkout."""

from collections import defaultdict
from hashlib import sha256
import json
import logging
from pathlib import Path
import platform
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch

from playwright.sync_api import Page, sync_playwright

# Use the same harness for both revisions, including all server imports and web assets.
if __name__ == "__main__":
    sys.path.insert(0, str(Path(sys.argv[1]).resolve()))

from bench_report import PRESETS, SHORT, render, summarize
from bench_web import BenchServer


def speed_run(index: int) -> dict:
    """Create deterministic synthetic checkpoints for history rendering only."""
    preset = PRESETS[SHORT]
    run = dict(schema_version=1, run_id=f"{index:032x}", status="complete",
               started_at=f"2026-01-01T10:{index // 60:02}:{index % 60:02}Z",
               model=dict(name=f"Fixture {index}", digest=f"{index:064x}"),
               platform="Fixture", preset=preset, ollama_version="fixture", trials=[])
    for i in range(preset["repetitions"] + 1):
        run["trials"].append(dict(
            index=i, phase="measure" if i else "warmup", status="complete",
            client=dict(elapsed_ns=2_500_000_000, first_text_ns=100_000_000 + index * 1_000_000),
            ollama=dict(eval_count=128, eval_duration=2_000_000_000, prompt_eval_count=200,
                        prompt_eval_duration=300_000_000, done_reason="stop"),
            residency=dict(size=10**9, size_vram=10**9, context_length=2048)))
    run["summary"] = summarize(run)
    render(run)
    return run


def quality_report(size: int) -> dict:
    """Use simulated answers and grades to test the two-model report layout."""
    reps = 2 if size == 96 else 1
    rows = []
    for rep in range(1, reps + 1):
        for i in range(size):
            side = dict(status="ok", score=int(i % 3 != 0), failed=[])
            rows.append(dict(group="demo", id=f"item-{i}", rep=rep, baseline=side,
                             candidate=side, outcome="tied"))
    count = len(rows)
    tasks = [dict(row["baseline"], group=row["group"], id=row["id"], rep=row["rep"],
                  text="Sample reply for layout testing.", checks=[]) for row in rows]
    summary = dict(others=[], errors=0, overall=None, groups={})
    if size == 541:
        summary["ifeval"] = dict(scored=0, planned=size)
        tasks = tasks[:20]
    results = [dict(model=f"Fixture {letter}", tasks=tasks, attempted=count,
                    summary=summary) for letter in "AB"]
    counts = dict(tied=count, improved=0, regressed=0, excluded=0)
    return dict(report=f"/eval-reports/{size:032x}/report.md", status="complete",
                results=results, comparison=dict(counts=counts, attempts=rows),
                pack=dict(name="UI fixture", tasks=size, sha256="0" * 64), reps=reps,
                profile="reasoning96" if reps == 2 else "ifeval-full", think="off",
                runtime="Ollama")


MEASURE = """async mode => {
  const frame = () => new Promise(resolve => requestAnimationFrame(resolve));
  const panel = document.querySelector('#eval-results');
  const navigate = async hash => {
    const ready = new Promise(resolve => addEventListener('hashchange',resolve,{once:true}));
    location.hash = hash;
    await ready;
  };
  if (['open','return','models'].includes(mode)) {
    if (location.hash !== '#start') await navigate('#start');
    await frame();
    if (mode === 'open') {
      evalResults = null;
      panel.replaceChildren();
    }
  }
  await frame();
  const start = performance.now();
  if (mode === 'open' || mode === 'return') {
    await navigate('#task-evals');
    while (!panel.querySelector('.question-review summary')) {
      if (performance.now()-start > 8000) throw Error('Report missing');
      await frame();
    }
  } else if (mode === 'models') {
    await navigate('#model-guide');
    if (!document.querySelector('#catalog article:not([hidden])')) throw Error('No models');
  } else if (mode === 'history') {
    await refreshHistory();
    if (document.querySelector('#run-a').options.length !== 101) throw Error('Missing runs');
  } else if (mode === 'filter') {
    const select = panel.querySelector('.question-review select');
    select.value = select.value === 'all' ? 'misses' : 'all';
    select.dispatchEvent(new Event('change'));
    if (!panel.querySelector('.question-review summary')) throw Error('Empty filter');
  }
  const work = performance.now() - start;
  await frame();
  await frame();
  const elapsed = performance.now() - start;
  const path = mode === 'history' ? '/api/history' : '/api/eval';
  const entry = performance.getEntriesByName(location.origin + path).at(-1);
  return {work, elapsed, bytes:['history','open'].includes(mode) ? entry?.encodedBodySize : null};
}"""


def sample(page: Page, server: BenchServer, output: Path) -> dict:
    """Keep individual measurements. Discard two warm-ups for every action."""
    data = defaultdict(list)
    for i in range(12):
        page.reload(wait_until="domcontentloaded")
        elapsed = page.evaluate("""async () => {
          await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
          return performance.now();
        }""")
        page.locator('#connection[data-state="online"]').wait_for()
        if i >= 2:
            data["overview"].append(dict(elapsed=elapsed))
    page.evaluate("performance.setResourceTimingBufferSize(3000)")
    page.locator('[data-link-view="models"]').click()
    page.locator("#catalog article:visible").first.wait_for()
    page.locator('[data-link-view="history"]').click()
    page.locator("#compare-rows tr").first.wait_for(state="attached")
    for mode in ("history", "models"):
        for i in range(22):
            observation = page.evaluate(MEASURE, mode)
            if i >= 2:
                data[mode].append(observation)
        if mode == "history":
            page.locator('[data-link-view="history"]').click()
        page.screenshot(path=output.with_suffix(f".{mode}.png"))
    for size in (96, 541):
        server.eval_state = quality_report(size)
        for mode in ("open", "return", "filter"):
            for i in range(22):
                observation = page.evaluate(MEASURE, mode)
                if i >= 2:
                    data[f"{size}-{mode}"].append(observation)
        if size == 96:
            page.screenshot(path=output.with_suffix(".quality.png"))
    return dict(data)


def main() -> None:
    """Launch an isolated loopback app without model calls."""
    output = Path(sys.argv[2])
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as temp, sync_playwright() as tools:
        speed = Path(temp) / "speed"
        digest = sha256()
        for i in range(100):
            run = speed_run(i)
            folder = speed / run["run_id"]
            folder.mkdir(parents=True)
            content = json.dumps(run, sort_keys=True).encode()
            digest.update(content)
            (folder / "result.json").write_bytes(content)
        for size in (96, 541):
            digest.update(json.dumps(quality_report(size), sort_keys=True).encode())
        with (
            BenchServer(0, 49172, speed) as server,
            patch("bench_web.installed_models", return_value=[]),
            patch("bench_web.supports_model_downloads", return_value=True),
        ):
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            browser = (tools.webkit.launch() if sys.platform == "darwin" else
                       tools.chromium.launch(channel="msedge"))
            try:
                page = browser.new_page(viewport=dict(width=1400, height=900))
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                url = f"http://127.0.0.1:{server.server_port}"
                page.goto(server.browser_entry(url), wait_until="commit")
                page.wait_for_url(url + "/")
                raw = sample(page, server, output)
                assert not errors, errors
                result = dict(platform=platform.platform(), machine=platform.machine(),
                              browser=browser.version, fixture=digest.hexdigest(), samples=raw)
                output.write_text(json.dumps(result, indent=2), encoding="utf8")
                logging.info(f"Saved {output}")
            finally:
                browser.close()
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main()
