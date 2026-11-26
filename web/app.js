"use strict";

const byId = (id) => document.getElementById(id);
const model = byId("model");
const runButton = byId("run");
const stopButton = byId("stop");
const download = byId("download");
const presetPicker = byId("preset");
const metrics = [
  ["decode_tps", "Generation speed", "tok/s", "How fast the model generates text."],
  ["first_text_ms", "First visible text", "ms", "Wait before the answer appears."],
  ["wall_ms", "Total response time", "ms", "From request to finished response."],
  ["prefill_tps", "Prompt processing", "tok/s", "How fast the model reads uncached input."],
];
const format = new Intl.NumberFormat(undefined, {maximumFractionDigits: 2});
let running = false;
let starting = false;
let rendered = "";
let refreshNumber = 0;
let downloading = false;
let startingDownload = false;
let starter = null;
let catalogInstalled = {};
let catalogDigests = {};
let ollamaOnline = false;
let pullStatus = "idle";
let stopping = false;
let sendingStop = false;
let modelRefresh = 0;
let savedRuns = [];
let lastSavedRun = null;
let historyRefresh = 0;
let presets = [];

function showConnection(state, label) {
  const connection = byId("connection");
  connection.dataset.state = state;
  connection.querySelector("span").textContent = label;
}

function updateControls() {
  const busy = running || starting || downloading || startingDownload;
  model.disabled = busy || model.options.length < 2;
  presetPicker.disabled = model.disabled || !presets.length;
  runButton.disabled = model.disabled || !model.value || !presetPicker.value;
  download.disabled = busy;
  for (const button of byId("catalog").querySelectorAll("button")) {
    const tag = button.dataset.model;
    const present = Object.hasOwn(catalogInstalled, tag);
    const digest = catalogDigests[tag];
    const checked = button.dataset.checkedDigest;
    const revision = button.previousElementSibling;
    const differs = digest && !digest.startsWith(checked);
    revision.hidden = !differs;
    revision.textContent = differs
      ? `Installed revision ${digest.slice(0, 12)} differs from catalog revision ${checked}. The estimate uses the catalog revision.`
      : "";
    button.disabled = busy || !ollamaOnline || present;
    button.textContent = present ? "Installed" : "Download with Ollama";
  }
  byId("run-label").textContent = running ? (stopping ? "Stopping…" : "Benchmark running…")
    : starting ? "Starting…" : "Run benchmark";
  stopButton.hidden = !running || stopping;
  stopButton.disabled = sendingStop;
}

function describePreset() {
  const preset = presets.find((choice) => choice.id === presetPicker.value);
  if (!preset) return;
  const startup = preset.id === "cold-v1";
  const first = startup ? "1 startup request" : "1 warm-up";
  byId("preset-summary").textContent = `${first} · ${preset.repetitions} measured trials`;
  const descriptions = {
    "short-v1": "Start here to measure response time and generation speed.",
    "deep-v1": "A longer prompt and reply across more trials. Tests sustained model performance.",
    "vision-v1": "Requires a model that accepts images. Try Qwen3.5 0.8B from the model guide.",
    "answer-v1": "Gives the model more room to show an answer.",
    "cold-v1": "Compares the first request with later requests. Wait for Ollama to unload its models first.",
  };
  byId("preset-description").textContent = descriptions[preset.id];
  byId("vision-preview").hidden = preset.id !== "vision-v1";
}

async function loadPresets() {
  try {
    ({presets} = await request("/api/presets"));
    presetPicker.replaceChildren(...presets.map((preset) => new Option(preset.label, preset.id)));
    describePreset();
    updateControls();
    if (savedRuns.length > 1) showComparison();
  } catch (error) {
    byId("preset-summary").textContent = error.message;
  }
}

async function request(path, options) {
  let response, data;
  try {
    response = await fetch(path, {...options, cache: "no-store"});
    data = await response.json();
  } catch {
    throw new Error("Can’t reach the dashboard. Check that the launcher is open, then retry.");
  }
  if (!response.ok) throw new Error(data.error || "The local dashboard request failed.");
  return data;
}

function actionStatus(message, error = false) {
  const status = byId("action-status");
  status.dataset.error = error;
  if (status.textContent !== message) status.textContent = message;
}

async function refreshModels(selectTag = null) {
  const number = ++modelRefresh;
  const refresh = byId("refresh");
  const status = byId("model-status");
  const recovering = byId("connection").dataset.state === "offline";
  refresh.disabled = true;
  showConnection("checking", "Checking Ollama");
  status.textContent = "Checking Ollama…";
  try {
    const data = await request("/api/models");
    if (number !== modelRefresh) return;
    const {models} = data;
    starter = data.starter;
    const previous = selectTag || model.value;
    catalogInstalled = data.catalog_installed || {};
    catalogDigests = data.catalog_digests || {};
    ollamaOnline = true;
    model.replaceChildren(new Option("Choose a model", ""),
      ...models.map((name) => new Option(name, name)));
    if (models.includes(previous)) model.value = previous;
    else if (models.length === 1) model.value = models[0];
    const hasStarter = models.includes(starter) || Object.hasOwn(catalogInstalled, starter);
    byId("starter").hidden = hasStarter;
    const setup = byId("setup-help");
    const starterPanel = models.length ? setup : byId("starter-main");
    if (byId("starter").parentElement !== starterPanel) starterPanel.append(byId("starter"));
    byId("install-help").hidden = true;
    setup.hidden = !models.length || hasStarter;
    if (recovering) setup.open = false;
    byId("starter-info").textContent = `${starter} · about 398 MB`;
    status.textContent = models.length ? "" : "Download the starter model to run your first test.";
    showConnection("online", "Ollama connected");
  } catch (error) {
    if (number !== modelRefresh) return;
    model.replaceChildren();
    catalogInstalled = {};
    catalogDigests = {};
    ollamaOnline = false;
    starter = null;
    byId("starter").hidden = true;
    status.textContent = error.message;
    byId("setup-help").hidden = false;
    byId("setup-help").open = true;
    byId("install-help").hidden = false;
    showConnection("offline", "Ollama offline");
  } finally {
    if (number === modelRefresh) {
      refresh.disabled = false;
      updateControls();
    }
  }
}

function showPull(pull) {
  const progress = byId("download-progress");
  const status = byId("download-status");
  downloading = pull.status === "running";
  progress.hidden = !downloading;
  if (pull.layer_percent == null) progress.removeAttribute("value");
  else progress.value = pull.layer_percent;
  status.hidden = pull.status === "idle";
  status.textContent = {
    idle: "",
    running: pull.layer_percent == null ? "Preparing or verifying model…"
      : `Downloading model · current layer ${pull.layer_percent}%`,
    complete: `${pull.model || starter || "Model"} installed.`,
    failed: pull.error,
  }[pull.status];
  const guideStatus = byId("guide-download-status");
  guideStatus.hidden = status.hidden;
  guideStatus.textContent = status.textContent;
  if (pull.status === "complete" && pullStatus !== "complete") refreshModels(pull.model || starter);
  pullStatus = pull.status;
}

function gib(bytes) {
  return Number.isFinite(bytes) ? `${format.format(bytes / 1024 ** 3)} GiB` : "Unavailable";
}

async function refreshGuide() {
  const status = byId("hardware-status");
  const button = byId("refresh-hardware");
  button.disabled = true;
  try {
    const {hardware, models, checked, context} = await request("/api/guide");
    const ram = hardware.ram_total_bytes == null ? "Unavailable"
      : `${gib(hardware.ram_available_bytes)} available of ${gib(hardware.ram_total_bytes)}`;
    const gpu = hardware.adapters?.map((adapter) => ["GPU", [adapter.name,
      `${gib(adapter.dedicated_bytes)} dedicated`, `${gib(adapter.shared_limit_bytes)} shared limit`,
    ].join(" · ")]);
    const facts = [["CPU", hardware.cpu || "Unavailable"], ["System RAM", ram],
      ...(gpu?.length ? gpu : [["GPU", gpu ? "No physical DXGI adapter listed" : "Unavailable"]])];
    byId("hardware-facts").replaceChildren(...facts.map(([label, value]) => {
      const item = document.createElement("div");
      const term = document.createElement("dt");
      const detail = document.createElement("dd");
      term.textContent = label;
      detail.textContent = value;
      item.append(term, detail);
      return item;
    }));
    status.textContent = `${hardware.system} ${hardware.architecture} · Local hardware snapshot`;
    byId("guide-method").textContent = `Curated by task and download size. Model sizes checked ${checked}. ` +
      `Estimated memory at ${format.format(context)} context tokens is download size plus the larger of 1 GiB and 25%. ` +
      "GPU checks use dedicated capacity on one adapter. Ollama may still use the GPU " +
      "when this estimate exceeds its capacity. Free VRAM and Ollama compatibility are unverified.";
    const taskFilter = byId("catalog-task");
    const currentTask = taskFilter.value;
    const tasks = [...new Set(models.map((entry) => entry.task))];
    taskFilter.replaceChildren(new Option("All tasks", ""), ...tasks.map((name) => new Option(name, name)));
    taskFilter.value = tasks.includes(currentTask) ? currentTask : "";
    byId("catalog").replaceChildren(...models.map((entry) => {
      const article = document.createElement("article");
      article.dataset.task = entry.task;
      article.hidden = Boolean(taskFilter.value && entry.task !== taskFilter.value);
      const title = document.createElement("h3");
      title.textContent = entry.name;
      const links = document.createElement("p");
      links.className = "hint";
      const source = document.createElement("a");
      source.href = entry.source;
      source.rel = "noreferrer";
      source.textContent = "Ollama package";
      const publisher = document.createElement("a");
      publisher.href = entry.publisher_card;
      publisher.rel = "noreferrer";
      publisher.textContent = "Publisher model card";
      links.append(source, " · ", publisher);
      const task = document.createElement("p");
      task.textContent = `${entry.task} · ${format.format(entry.download_bytes / 1e9)} GB download`;
      const popularity = document.createElement("p");
      popularity.className = "hint";
      popularity.textContent = `${entry.family_pulls} Ollama family pulls`;
      const fit = document.createElement("p");
      fit.textContent = `${entry.fit} · ${gib(entry.screening_bytes)} estimated memory`;
      const ramFit = document.createElement("p");
      ramFit.className = "hint";
      if (hardware.ram_available_bytes == null) {
        ramFit.textContent = "Available system RAM unreported";
      } else if (hardware.ram_available_bytes >= entry.screening_bytes) {
        ramFit.textContent = "Available system RAM meets estimate";
      } else {
        ramFit.textContent = "Available system RAM below estimate";
      }
      const pull = document.createElement("button");
      const revision = document.createElement("p");
      revision.className = "hint";
      revision.hidden = true;
      pull.type = "button";
      pull.className = "secondary";
      pull.dataset.model = entry.tag;
      pull.dataset.checkedDigest = entry.checked_digest;
      pull.addEventListener("click", () => downloadModel(entry.tag));
      article.append(title, task, fit, ramFit, popularity, links, revision, pull);
      return article;
    }));
    updateControls();
  } catch (error) {
    status.textContent = error.message;
  } finally {
    button.disabled = false;
  }
}

function showRun({running: active, stopping: stopPending, result, error, exports, pull}) {
  const key = JSON.stringify([active, stopPending, result, error, exports, pull]);
  if (key === rendered) return;
  rendered = key;
  running = active;
  stopping = stopPending;
  showPull(pull);
  updateControls();
  const status = byId("run-status");
  status.dataset.state = error ? "failed" : active ? "running" : result?.status ?? "empty";
  const progress = byId("progress");
  const summary = result?.summary;
  const planned = result?.preset.repetitions ?? 5;
  const cold = result?.preset.id === "cold-v1";
  const attempted = summary?.attempted ?? 0;
  progress.hidden = !active;
  progress.max = planned;
  progress.value = attempted;
  if (active) {
    status.textContent = stopping ? "Finishing the current trial before stopping."
      : result?.trials.length ? `Running · ${attempted} of ${planned} measured trials attempted`
      : cold ? "Checking loaded models and measuring startup…" : "Starting model and running warm-up…";
    actionStatus("");
  } else if (error) {
    status.textContent = error;
  } else if (result) {
    const label = {complete: "Complete", partial: "Partial result", failed: "Failed",
      cancelled: "Cancelled", running: "Interrupted"}[result.status];
    const failure = result.trials.find((trial) => trial.error)?.error;
    status.textContent = [label, `${summary.completed} of ${planned} trials completed`,
      result.error, failure === result.error ? null : failure].filter(Boolean).join(" · ");
  } else {
    status.textContent = "Your measurements will appear here after the first trial.";
  }
  byId("details").hidden = !result || (active && !attempted && !(cold && result.trials.length));
  byId("exports").hidden = !result || !exports.length;
  if (!result) return;
  if (!active && result.run_id !== lastSavedRun) {
    lastSavedRun = result.run_id;
    refreshHistory();
  }

  const context = summary.observed_contexts.map((value) => format.format(value)).join(" / ");
  const placements = summary.placement.filter((value) => value !== "unknown")
    .map((value) => ({GPU: "graphics card (GPU)", CPU: "CPU", mixed: "CPU + graphics card"})[value]);
  byId("model-name").textContent = result.model.name;
  byId("placement").textContent = placements.length
    ? `Ran on ${placements.join(" / ")}` : "Ollama did not report where the model ran.";
  const requestMode = result.preset.think_requested;
  const thinking = requestMode === false ? "Thinking off requested"
    : typeof requestMode === "string" ? `Thinking ${requestMode} requested` : "Model-default thinking";
  const requestedContext = format.format(result.preset.options.num_ctx);
  byId("configuration").textContent = [result.model.quantization, result.preset.id, thinking,
    context === requestedContext ? `${context} context tokens`
      : `Context: ${requestedContext} requested, ${context || "unreported"} observed`,
    `${format.format(result.preset.options.num_predict)} output token limit`,
    result.ollama_version && `Ollama ${result.ollama_version}`,
  ].filter(Boolean).join(" · ");
  byId("answer-count").textContent = summary.completed
    ? `Visible answer in ${summary.metrics.first_text_ms.n} of ${summary.completed} trials` : "";
  byId("answer-count").dataset.empty = summary.metrics.first_text_ms.n === 0;
  byId("startup-result").hidden = !cold;
  byId("warm-heading").hidden = !cold;
  if (cold) {
    const startup = summary.startup;
    const fmt = (ms) => Number.isFinite(ms) ? `${format.format(ms)} ms` : "Unavailable";
    byId("startup-detail").textContent = `Ollama load ${fmt(startup.load_ms)} · ` +
      `First visible text ${fmt(startup.first_text_ms)} · Total ${fmt(startup.wall_ms)}`;
  }
  byId("trial-detail").hidden = !result.trials.length;
  const timings = result.trials.map((trial) => [
    trial.ollama.load_duration, trial.ollama.prompt_eval_duration,
    trial.ollama.eval_duration, trial.client.elapsed_ns,
  ]);
  const timingMax = Math.max(1, ...timings.flat().filter(Number.isFinite));
  const timingRows = result.trials.map((trial, index) => [
    trial.phase === "cold" ? "Startup" : trial.phase === "warmup" ? "Warm-up" : `Trial ${trial.index}`,
    ...timings[index].map((value) => {
      if (!Number.isFinite(value)) return "Unavailable";
      const duration = document.createElement("div");
      duration.className = "timing-cell";
      const bar = document.createElement("meter");
      bar.max = timingMax;
      bar.value = value;
      bar.setAttribute("aria-hidden", "true");
      duration.append(`${format.format(value / 1e6)} ms`, bar);
      return duration;
    }),
  ]);
  setRows("trial-rows", timingRows);
  const tiles = metrics.map(([key, label, unit, explanation]) => {
    const stats = summary.metrics[key];
    const tile = document.createElement("div");
    tile.className = "metric";
    const title = document.createElement("dt");
    title.textContent = label;
    const value = document.createElement("dd");
    value.className = "value";
    value.textContent = stats.n ? format.format(stats.median) : "Unavailable";
    tile.append(title, value);
    if (stats.n) {
      const suffix = document.createElement("span");
      suffix.className = "unit";
      suffix.textContent = unit;
      value.append(suffix);
    } else {
      value.setAttribute("data-unavailable", "");
    }
    const detail = document.createElement("dd");
    detail.className = "explanation";
    detail.textContent = explanation;
    const range = document.createElement("dd");
    range.className = "range";
    range.textContent = stats.n
      ? `${format.format(stats.min)}–${format.format(stats.max)} ${unit} · ${stats.n} ${stats.n === 1 ? "trial" : "trials"}`
      : "No valid samples";
    tile.append(detail, range);
    return tile;
  });
  byId("metrics").hidden = !summary.completed;
  byId("metrics").replaceChildren(...tiles);
  const notes = [];
  if (result.status === "running" && !active) notes.push("Recovered trials saved before interruption.");
  if (summary.placement.length > 1 || summary.observed_contexts.length > 1) {
    notes.push("Placement or context varied. Pooled values describe this run only.");
  }
  if (summary.completed && !summary.metrics.first_text_ms.n) {
    notes.push("Generation speed may reflect thinking tokens.");
  }
  const completed = result.trials.filter((trial) => trial.phase === "measure" && trial.status === "complete");
  const thinkingCount = completed.filter((trial) => trial.client.first_thinking_ns != null).length;
  const capped = completed.filter((trial) => trial.ollama.done_reason === "length").length;
  if (thinkingCount) {
    notes.push(`Ollama streamed thinking in ${thinkingCount} of ${summary.completed} completed trials.`);
  }
  if (capped) {
    notes.push(`Ollama stopped at the output limit in ${capped} of ${summary.completed} completed trials.`);
  }
  if (summary.short_outputs) notes.push(`Short outputs excluded from generation speed: ${summary.short_outputs}.`);
  const hasCacheCount = result.trials.some((trial) => trial.phase === "measure" &&
    trial.status === "complete" && Number.isInteger(trial.ollama.prompt_eval_cached_count));
  if (summary.completed && !summary.metrics.prefill_tps.n && !hasCacheCount) {
    notes.push("Ollama did not report cache counts for this run, so prompt processing speed is unavailable.");
  }
  byId("notes").textContent = notes.join(" ");
  byId("notes").hidden = !notes.length;
  for (const [id, file] of [["markdown", "summary.md"], ["json", "result.json"]]) {
    const link = byId(id);
    link.hidden = !exports.includes(file);
    link.href = `/reports/${encodeURIComponent(result.run_id)}/${file}`;
  }
}

function setRows(id, rows) {
  byId(id).replaceChildren(...rows.map(([label, ...values]) => {
    const row = document.createElement("tr");
    const heading = document.createElement("th");
    heading.scope = "row";
    heading.append(label);
    row.append(heading);
    for (const value of values) {
      const cell = document.createElement("td");
      cell.append(value);
      row.append(cell);
    }
    return row;
  }));
}

function historyLinks(run) {
  if (!run) return "Unavailable";
  const links = document.createElement("div");
  links.className = "history-links";
  for (const [file, label] of [["result.json", "JSON"], ["summary.md", "Markdown"]]) {
    if (!run.markdown && file === "summary.md") continue;
    const link = document.createElement("a");
    link.href = `/reports/${encodeURIComponent(run.run_id)}/${file}`;
    link.textContent = label;
    links.append(link);
  }
  return links;
}

function metricHelp(label, explanation) {
  const info = document.createElement("details");
  info.className = "metric-help";
  const toggle = document.createElement("summary");
  toggle.textContent = label;
  toggle.title = explanation;
  const text = document.createElement("p");
  text.textContent = explanation;
  info.append(toggle, text);
  return info;
}

function showComparison() {
  const selected = ["run-a", "run-b"].map((id) =>
    savedRuns.find((run) => run.run_id === byId(id).value));
  const [a, b] = selected;
  const note = byId("compare-note");
  const host = (run) => JSON.stringify([run.host_hardware?.cpu, run.host_hardware?.architecture,
    run.host_hardware?.ram_total_bytes, run.host_hardware?.adapters]);
  const config = (run) => Object.entries(run.model.configuration_sha256 || {}).sort().toString();
  const notes = [];
  if (a && b) {
    const conditions = [
      ["model revision", a.model.digest, b.model.digest],
      ["Ollama version", a.ollama_version, b.ollama_version],
      ["preset settings", a.preset, b.preset],
      ["reported placement", a.summary.placement, b.summary.placement],
      ["observed context", a.summary.observed_contexts, b.summary.observed_contexts],
    ];
    const differences = conditions.filter(([, first, second]) =>
      JSON.stringify(first) !== JSON.stringify(second)).map(([label]) => label);
    if (differences.length) notes.push(`Runs differ in ${differences.join(", ")}.`);
    if (selected.some((run) => run.status !== "complete")) {
      notes.push("At least one run ended early or failed. Use the completed trial and sample counts.");
    }
    if (selected.some((run) => !run.summary.observed_contexts.length ||
      !run.summary.placement.length || run.summary.placement.includes("unknown"))) {
      notes.push("Observed context or placement is missing for at least one run.");
    }
    if (!a.host_hardware || !b.host_hardware) notes.push("Host inventory is missing for at least one run.");
    else if (host(a) !== host(b)) notes.push("The recorded host inventories differ.");
    if (!config(a) || !config(b)) notes.push("Model settings are missing for at least one run.");
    else if (config(a) !== config(b)) notes.push("Ollama reported different model settings.");
    notes.push("Daemon cache precision and flash attention are unverified.");
  }
  note.textContent = notes.join(" ");
  note.hidden = !note.textContent;
  const rows = [
    ["Test type", ...selected.map((run) =>
      presets.find((preset) => preset.id === run?.preset.id)?.label || run?.preset.id || "Unavailable")],
    ["Ollama version", ...selected.map((run) => run?.ollama_version || "Unavailable")],
    ["Observed context", ...selected.map((run) => run?.summary.observed_contexts.join(" / ") || "Unavailable")],
    ["Reported prompt-cache hits", ...selected.map((run) => run?.prompt_cache?.reported_trials
      ? `${run.prompt_cache.hit_trials} of ${run.prompt_cache.reported_trials} reporting trials`
      : "Unavailable")],
    ["Completed trials", ...selected.map((run) => run
      ? `${run.summary.completed} of ${run.preset.repetitions}` : "Unavailable")],
    ...(selected.some((run) => run?.preset.id === "cold-v1") ? [["Ollama startup load", ...selected.map((run) => {
      const value = run?.summary.startup?.load_ms;
      return Number.isFinite(value) ? `${format.format(value)} ms` : "Unavailable";
    })]] : []),
    ["Visible answer", ...selected.map((run) => run?.summary.completed
      ? `${run.summary.metrics.first_text_ms.n} of ${run.summary.completed} trials` : "Unavailable")],
    ...metrics.map(([key, label, unit, explanation]) => [
      metricHelp(label, `${explanation} ${unit === "ms" ? "Lower is faster." : "Higher is faster."}`),
      ...selected.map((run) => {
        const stat = run?.summary.metrics[key];
        return stat?.n ? `${format.format(stat.median)} ${unit} (${stat.n})` : "Unavailable";
      }),
    ]),
    ["Placement", ...selected.map((run) => run?.summary.placement.join(" / ") || "Unavailable")],
    ["Reports", ...selected.map(historyLinks)],
  ];
  setRows("compare-rows", rows);
}

async function refreshHistory() {
  const number = ++historyRefresh;
  const status = byId("history-status");
  const button = byId("refresh-history");
  button.disabled = true;
  try {
    const {runs} = await request("/api/history");
    if (number !== historyRefresh) return;
    savedRuns = runs;
    const dates = new Intl.DateTimeFormat(undefined, {dateStyle: "short", timeStyle: "short"});
    for (const [index, id] of ["run-a", "run-b"].entries()) {
      const select = byId(id);
      const previous = select.value;
      select.replaceChildren(new Option("Choose a saved run", ""), ...savedRuns.map((run) => {
        const date = Date.parse(run.started_at);
        const label = [run.model.name, run.preset.id, Number.isFinite(date) && dates.format(date),
          run.status === "running" ? "interrupted" : run.status].filter(Boolean).join(" · ");
        return new Option(label, run.run_id);
      }));
      select.value = savedRuns.some((run) => run.run_id === previous)
        ? previous : savedRuns[index]?.run_id ?? "";
    }
    const single = byId("single-run");
    single.hidden = savedRuns.length !== 1;
    if (!single.hidden) {
      const name = document.createElement("p");
      name.textContent = savedRuns[0].model.name;
      single.replaceChildren(name, historyLinks(savedRuns[0]));
    }
    byId("comparison").hidden = savedRuns.length < 2;
    status.textContent = savedRuns.length > 1 ? "Numbers in parentheses are valid trial counts."
      : savedRuns.length ? "Run another test to compare results."
      : "Finish a benchmark to see it here.";
    if (savedRuns.length > 1) showComparison();
  } catch (error) {
    if (number === historyRefresh) status.textContent = error.message;
  } finally {
    if (number === historyRefresh) button.disabled = false;
  }
}

async function refreshRun() {
  const number = ++refreshNumber;
  try {
    const job = await request("/api/run");
    if (number === refreshNumber) showRun(job);
  } catch (error) {
    if (number === refreshNumber) {
      rendered = "";
      byId("run-status").textContent = error.message;
    }
  }
}

byId("refresh").addEventListener("click", () => refreshModels());
byId("browse-models").addEventListener("click", (event) => {
  event.preventDefault();
  const guide = byId("model-guide");
  guide.open = true;
  guide.querySelector("summary").focus();
});
byId("refresh-history").addEventListener("click", refreshHistory);
byId("run-a").addEventListener("change", showComparison);
byId("run-b").addEventListener("change", showComparison);
window.addEventListener("focus", () => {
  if (!running && !starting && !downloading && !startingDownload) refreshModels();
});
model.addEventListener("change", updateControls);
presetPicker.addEventListener("change", describePreset);
stopButton.addEventListener("click", async () => {
  sendingStop = true;
  updateControls();
  try {
    await request("/api/run/stop", {method: "POST", headers: {"X-LLM-Bench": "1"}});
    await refreshRun();
  } catch (error) {
    actionStatus(error.message, true);
  } finally {
    sendingStop = false;
    updateControls();
  }
});
async function downloadModel(tag) {
  if (download.disabled || !ollamaOnline || !tag) return;
  startingDownload = true;
  updateControls();
  try {
    await request("/api/pull", {method: "POST",
      headers: {"Content-Type": "application/json", "X-LLM-Bench": "1"},
      body: JSON.stringify({model: tag})});
    await refreshRun();
  } catch (error) {
    const status = byId("download-status");
    status.hidden = false;
    status.textContent = error.message;
    byId("guide-download-status").hidden = false;
    byId("guide-download-status").textContent = error.message;
  } finally {
    startingDownload = false;
    updateControls();
  }
}
download.addEventListener("click", () => downloadModel(starter));
byId("refresh-hardware").addEventListener("click", refreshGuide);
byId("catalog-task").addEventListener("change", (event) => {
  const task = event.target.value;
  for (const card of byId("catalog").children) card.hidden = Boolean(task && card.dataset.task !== task);
});
byId("run-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (runButton.disabled) return;
  starting = true;
  actionStatus("Starting benchmark…");
  updateControls();
  try {
    await request("/api/run", {method: "POST",
      headers: {"Content-Type": "application/json", "X-LLM-Bench": "1"},
      body: JSON.stringify({model: model.value, preset: presetPicker.value})});
    await refreshRun();
  } catch (error) {
    actionStatus(error.message, true);
  } finally {
    starting = false;
    updateControls();
  }
});

async function poll() {
  await refreshRun();
  setTimeout(poll, running || downloading ? 650 : 2500);
}

refreshModels();
loadPresets();
refreshGuide();
refreshHistory();
poll();
