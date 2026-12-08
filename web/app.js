"use strict";

const byId = (id) => document.getElementById(id);
const credential = sessionStorage.getItem("llm-bench-credential");
const model = byId("model");
const runButton = byId("run");
const stopButton = byId("stop");
const download = byId("download");
const presetPicker = byId("preset");
const lmPreset = "lm-studio-short-v1";
const lmModel = byId("lm-model");
const testChoices = {
  "short-v1": ["Quick text", "Run quick test",
    "Start here. Time a short writing task and see what the model wrote."],
  "deep-v1": ["Longer text", "Run longer text test",
    "See how the model responds to more input and a longer reply."],
  "vision-v1": ["Images", "Run image test",
    "Ask the model to describe a chart. Choose a model that accepts images."],
  "answer-v1": ["More time to answer", "Run answer test",
    "Give the model room to answer if it spent the quick test thinking."],
  "cold-v1": ["Startup vs warm", "Run startup test",
    "Compare the first reply with later replies. Wait for Ollama to unload its models first."],
};
const modelTasks = {
  "Quick setup test": "Try your first local reply",
  "General text": "Rewrite an email or summarize notes",
  "Images and text": "Ask about a photo or screenshot",
  Code: "Explain code or draft a small function",
  Reasoning: "Work through a problem in steps",
};
const metrics = [
  ["first_text_ms", "Wait for the answer", "ms", "Time until the first answer text appears."],
  ["decode_tps", "Writing speed", "tok/s", "Text pieces generated per second. This can include thinking tokens."],
  ["wall_ms", "Time to finish", "ms", "Time from request to the end of the response."],
  ["prefill_tps", "Reading the prompt", "tok/s", "How fast the model reads input that it hasn’t cached."],
];
const format = new Intl.NumberFormat(undefined, {maximumFractionDigits: 2});
let running = false;
let starting = false;
let rendered = "";
let refreshNumber = 0;
let downloading = false;
let startingDownload = false;
let starter = null;
let catalog = [];
let catalogInstalled = {};
let catalogDigests = {};
let installedDigests = {};
let handoffRun = null;
let handoffPort = null;
let ollamaOnline = false;
let ollamaInstalled = false;
let downloadsSupported = false;
let pullStatus = "idle";
let pulledModel = null;
let stopping = false;
let sendingStop = false;
let modelRefresh = 0;
let savedRuns = [];
let lastSavedRun = null;
let lastRunModel = null;
let historyRefresh = 0;
let presets = [];
let chosenPreset = "short-v1";

function showConnection(state, label) {
  const connection = byId("connection");
  connection.dataset.state = state;
  connection.querySelector("span").textContent = label;
}

function showView() {
  const hash = window.location.hash;
  const view = hash === "#model-guide" ? "models" : hash === "#history-title" ? "history" : "benchmark";
  for (const panel of document.querySelectorAll("[data-view]")) {
    panel.hidden = panel.dataset.view !== view;
  }
  for (const link of document.querySelectorAll("[data-link-view]")) {
    if (link.dataset.linkView === view) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  const heading = view === "models" ? "guide-title" : view === "history" ? "history-title" : null;
  if (heading) {
    window.scrollTo(0, 0);
    byId(heading).focus({preventScroll: true});
  }
}

function updateControls() {
  const busy = running || starting || downloading || startingDownload;
  byId("guide-connection").hidden = ollamaOnline;
  byId("test-controls").hidden = !running && model.options.length < 2;
  model.disabled = busy || model.options.length < 2;
  presetPicker.closest("fieldset").disabled = busy;
  runButton.disabled = model.disabled || !model.value || !presets.length;
  lmModel.disabled = busy;
  byId("lm-run").disabled = busy || !lmModel.value;
  download.disabled = busy || !downloadsSupported;
  byId("ollama-update").hidden = !ollamaOnline || downloadsSupported;
  const downloaded = byId("test-downloaded-model");
  downloaded.hidden = pullStatus !== "complete" || ![...model.options].some((option) =>
    option.value === (catalogInstalled[pulledModel] || pulledModel));
  downloaded.disabled = busy || !ollamaOnline;
  for (const button of byId("catalog").querySelectorAll("button")) {
    const tag = button.dataset.model;
    const present = Object.hasOwn(catalogInstalled, tag);
    const digest = catalogDigests[tag];
    const checked = button.dataset.checkedDigest;
    const article = button.closest("article");
    const revision = article.querySelector(".catalog-revision");
    const differs = digest && !digest.startsWith(checked);
    article.dataset.fit = differs ? "Fit unknown" : article.dataset.catalogFit;
    article.querySelector(".fit-label").textContent = article.dataset.fit;
    article.querySelector(".fit-estimate").hidden = Boolean(differs);
    revision.hidden = !differs;
    revision.textContent = differs
      ? `The installed version differs from the catalog download. Its memory fit is unknown until you test it. (${digest.slice(0, 12)} vs. ${checked})`
      : "";
    button.disabled = busy || !ollamaOnline || (!present && !downloadsSupported);
    button.textContent = present ? "Use installed model" : "Download model";
  }
  byId("run-label").textContent = running ? (stopping ? "Stopping…" : "Benchmark running…")
    : starting ? "Starting…" : testChoices[chosenPreset][1];
  stopButton.hidden = !running || stopping;
  stopButton.disabled = sendingStop;
  filterCatalog();
}

function selectModelToTest(name) {
  if (![...model.options].some((option) => option.value === name)) return;
  model.value = name;
  updateControls();
  if (!runButton.disabled) {
    window.location.hash = "#setup-title";
    showView();
    runButton.focus();
    runButton.scrollIntoView({block: "center"});
  }
}

function describePreset() {
  const preset = presets.find((choice) => choice.id === chosenPreset);
  if (!preset) return;
  const startup = preset.id === "cold-v1";
  const first = startup ? "1 startup request" : "1 warm-up";
  byId("preset-description").textContent = `${testChoices[preset.id][2]} ${first} · ${preset.repetitions} measured trials.`;
  byId("vision-preview").hidden = preset.id !== "vision-v1";
  updateControls();
}

async function loadPresets() {
  try {
    ({presets} = await request("/api/presets"));
    presetPicker.replaceChildren(...presets.filter(({id}) => Object.hasOwn(testChoices, id))
      .map(({id}) => {
        const label = document.createElement("label");
        const radio = document.createElement("input");
        const text = document.createElement("span");
        radio.type = "radio";
        radio.name = "test-type";
        radio.value = id;
        radio.checked = id === chosenPreset;
        text.textContent = testChoices[id][0];
        label.append(radio, text);
        return label;
      }));
    describePreset();
    updateControls();
    if (savedRuns.length > 1) showComparison();
  } catch (error) {
    byId("preset-description").textContent = error.message;
  }
}

function dashboardFetch(path, options = {}) {
  const url = new URL(path, window.location.origin);
  if (url.origin !== window.location.origin) {
    throw new Error("Dashboard credentials cannot be sent to another origin.");
  }
  const headers = new Headers(options.headers);
  if (credential) headers.set("X-LLM-Bench-Session", credential);
  return fetch(url, {...options, headers, mode: "same-origin", redirect: "error", cache: "no-store"});
}

async function request(path, options) {
  let response, data;
  try {
    response = await dashboardFetch(path, options);
    data = await response.json();
  } catch {
    throw new Error("Can’t reach the dashboard. Check that the launcher is open, then retry.");
  }
  if (!response.ok) {
    throw new Error(data.error || "The local dashboard request failed.", {cause: data});
  }
  return data;
}

async function downloadReport(event) {
  event.preventDefault();
  const link = event.currentTarget;
  try {
    const response = await dashboardFetch(link.dataset.reportPath);
    if (!response.ok) {
      const data = await response.json();
      throw new Error(data.error || "The local dashboard request failed.");
    }
    const url = URL.createObjectURL(await response.blob());
    const save = document.createElement("a");
    save.href = url;
    save.download = link.dataset.reportName;
    document.body.append(save);
    save.click();
    save.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (error) {
    actionStatus(error.message, true);
  }
}

function configureReportLink(link, runId, file) {
  const path = `/reports/${encodeURIComponent(runId)}/${file}`;
  link.href = path;
  link.dataset.reportPath = path;
  link.dataset.reportName = file;
}

function actionStatus(message, error = false) {
  const status = byId("action-status");
  status.dataset.error = error;
  if (status.textContent !== message) status.textContent = message;
}

async function refreshModels(selectTag = null, quiet = false) {
  const number = ++modelRefresh;
  const refresh = byId("refresh");
  const status = byId("model-status");
  refresh.disabled = true;
  byId("check-ollama").disabled = true;
  if (!quiet) {
    showConnection("checking", "Checking Ollama");
    status.textContent = "Checking Ollama…";
  }
  try {
    const data = await request("/api/models");
    if (number !== modelRefresh) return;
    const {models} = data;
    starter = data.starter;
    const previous = selectTag || model.value || lastRunModel;
    catalogInstalled = data.catalog_installed || {};
    catalogDigests = data.catalog_digests || {};
    installedDigests = data.model_digests || {};
    ollamaOnline = true;
    downloadsSupported = data.downloads_supported === true;
    model.replaceChildren(new Option("Choose a model", ""),
      ...models.map((name) => new Option(name, name)));
    if (models.includes(previous)) model.value = previous;
    else if (Object.hasOwn(catalogInstalled, starter)) model.value = catalogInstalled[starter];
    else if (models.length === 1) model.value = models[0];
    byId("starter").hidden = Boolean(models.length);
    byId("setup-help").hidden = true;
    describeStarter();
    status.textContent = models.length ? "" : "Ollama is ready. Choose a model to get started.";
    showConnection("online", "Ollama connected");
  } catch (error) {
    if (number !== modelRefresh) return;
    model.replaceChildren();
    catalogInstalled = {};
    catalogDigests = {};
    installedDigests = {};
    ollamaOnline = false;
    ollamaInstalled = error.cause?.ollama_installed === true;
    downloadsSupported = false;
    starter = null;
    byId("starter").hidden = true;
    const hasSetupState = typeof error.cause?.ollama_installed === "boolean";
    status.textContent = hasSetupState
      ? ollamaInstalled ? "Ollama is installed. Waiting for it to connect." : ""
      : error.message;
    byId("setup-help").hidden = !hasSetupState;
    byId("setup-help-title").textContent = ollamaInstalled ? "Open Ollama" : "Get Ollama";
    byId("install-ollama-help").hidden = ollamaInstalled;
    showConnection("offline", hasSetupState ? "Ollama not connected" : "Dashboard unavailable");
  } finally {
    if (number === modelRefresh) {
      refresh.disabled = false;
      byId("check-ollama").disabled = false;
      updateControls();
      showContinueSetup();
    }
  }
}

function describeStarter() {
  const entry = catalog.find((item) => item.tag === starter);
  byId("starter-info").textContent = entry
    ? `${entry.name} · ${Math.round(entry.download_bytes / 1e6)} MB. Try a short writing task. ${entry.fit_reason}`
    : "Try a small model on a short writing task. See more choices in the model guide.";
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
      : `Downloading ${pull.model || "model"} · current file ${pull.layer_percent}%`,
    complete: `${pull.model || starter || "Model"} is ready to test.`,
    failed: pull.minimum_ollama_version
      ? `This model requires Ollama ${pull.minimum_ollama_version} or newer.`
      : pull.update_required ? "Update Ollama before downloading this model."
      : "Download failed. Check your internet connection and available disk space, then try again.",
  }[pull.status];
  if (pull.update_required) downloadsSupported = false;
  const guideStatus = byId("guide-download-status");
  guideStatus.hidden = status.hidden;
  guideStatus.textContent = status.textContent;
  pulledModel = pull.model ?? null;
  if (pull.status === "complete" && pullStatus !== "complete") refreshModels(pull.model || starter);
  pullStatus = pull.status;
}

function gib(bytes) {
  return Number.isFinite(bytes) ? `${format.format(bytes / 1024 ** 3)} GiB` : "Unavailable";
}

function seconds(ms) {
  return ms > 0 && ms < 5 ? "<0.01 s" : `${format.format(ms / 1000)} s`;
}

function filterCatalog() {
  const task = byId("catalog-task").value;
  const fit = byId("catalog-fit").value;
  for (const entry of byId("catalog").children) {
    entry.hidden = Boolean((task && entry.dataset.task !== task) || (fit && entry.dataset.fit !== fit));
  }
  const entries = [...byId("catalog").children];
  byId("catalog-empty").hidden = !entries.length || entries.some((entry) => !entry.hidden);
}

function describeInstaller(system) {
  const link = byId("ollama-download");
  const openHelp = byId("open-ollama-help");
  if (system === "Darwin") {
    link.href = "https://ollama.com/download/Ollama.dmg";
    link.textContent = "Download the Mac installer";
    byId("install-help").textContent = "Open the download, move Ollama into Applications, and open it. Then return here.";
    openHelp.textContent = "Already installed? Open Ollama from Applications. We’ll connect automatically.";
  } else if (system === "Windows") {
    link.href = "https://ollama.com/download/OllamaSetup.exe";
    link.textContent = "Download the Windows installer";
    byId("install-help").textContent = "Open the downloaded installer, then open Ollama from the Start menu and return here.";
    openHelp.textContent = "Open Ollama from the Start menu. We’ll connect automatically.";
  }
  byId("ollama-update").querySelector("a").href = link.href;
}

async function refreshGuide() {
  const status = byId("hardware-status");
  const catalogStatus = byId("catalog-status");
  const button = byId("refresh-hardware");
  button.disabled = true;
  try {
    const {hardware, models, checked, context} = await request("/api/guide");
    catalog = models;
    describeInstaller(hardware.system);
    describeStarter();
    const ram = hardware.ram_available_bytes == null ? gib(hardware.ram_total_bytes)
      : `${gib(hardware.ram_available_bytes)} available of ${gib(hardware.ram_total_bytes)}`;
    const unified = hardware.memory_kind === "unified";
    const gpu = hardware.adapters?.map((adapter) => ["GPU", [adapter.name,
      `${gib(adapter.dedicated_bytes)} dedicated`,
    ].join(" · ")]);
    const facts = [[unified ? "Chip" : "Processor", hardware.cpu || "Unavailable"],
      [unified ? "Unified memory" : "System memory", ram],
      ...(gpu?.length ? gpu : [["Graphics", hardware.graphics || (gpu ? "None detected" : "Unavailable")]])];
    byId("hardware-facts").replaceChildren(...facts.map(([label, value]) => {
      const item = document.createElement("div");
      const term = document.createElement("dt");
      const detail = document.createElement("dd");
      term.textContent = label;
      detail.textContent = value;
      item.append(term, detail);
      return item;
    }));
    status.textContent = unified ? "Memory is shared by macOS, your apps, and your graphics chip."
      : hardware.system === "Windows" ? "Dedicated graphics memory is shown separately from system memory."
      : "Hardware details may be limited on this system.";
    byId("guide-method").textContent = `Model sizes checked ${checked}. At ${format.format(context)} context tokens, ` +
      "the quick-test estimate adds at least 1 GiB or 25% to the package size, whichever is larger. " +
      "Longer inputs, other apps, and Ollama settings can change what fits. Graphics capacity is not free memory.";
    const taskFilter = byId("catalog-task");
    const currentTask = taskFilter.value;
    const tasks = [...new Set(models.map((entry) => entry.task))];
    taskFilter.replaceChildren(new Option("All tasks", ""),
      ...tasks.map((name) => new Option(modelTasks[name] || name, name)));
    taskFilter.value = tasks.includes(currentTask) ? currentTask : "";
    const fitOrder = ["Good starting point", "May run slowly", "Fit unknown", "Probably too large"];
    const ordered = [...models].sort((a, b) =>
      fitOrder.indexOf(a.fit) - fitOrder.indexOf(b.fit) || a.download_bytes - b.download_bytes);
    byId("catalog").replaceChildren(...ordered.map((entry) => {
      const article = document.createElement("article");
      article.dataset.task = entry.task;
      article.dataset.catalogFit = entry.fit;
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
      task.textContent = `${modelTasks[entry.task] || entry.task} · ${format.format(entry.download_bytes / 1e9)} GB download`;
      if (entry.minimum_ollama_version) task.append(` · Ollama ${entry.minimum_ollama_version}+`);
      const popularity = document.createElement("p");
      popularity.className = "hint";
      popularity.textContent = `${entry.family_pulls} Ollama family pulls`;
      const fit = document.createElement("p");
      fit.className = "fit-label";
      fit.textContent = entry.fit;
      const reason = document.createElement("p");
      reason.className = "hint";
      reason.textContent = `${gib(entry.screening_bytes)} estimated for the quick test. ${entry.fit_reason}`;
      const memory = document.createElement("meter");
      memory.className = "fit-meter";
      const comparable = Number.isFinite(entry.budget_bytes) && entry.budget_bytes > 0;
      memory.hidden = !comparable;
      if (comparable) {
        memory.max = Math.max(entry.budget_bytes, entry.screening_bytes);
        memory.value = entry.screening_bytes;
        memory.low = entry.budget_bytes * 0.85;
        memory.high = entry.budget_bytes;
        memory.optimum = 0;
        memory.setAttribute("aria-label", `${gib(entry.screening_bytes)} needed compared with ${gib(entry.budget_bytes)} estimated budget`);
        reason.append(` Estimated budget: ${gib(entry.budget_bytes)}.`);
      }
      const pull = document.createElement("button");
      const revision = document.createElement("p");
      revision.className = "hint catalog-revision";
      revision.hidden = true;
      pull.type = "button";
      pull.className = "secondary";
      pull.dataset.model = entry.tag;
      pull.dataset.checkedDigest = entry.checked_digest;
      pull.addEventListener("click", () => {
        if (Object.hasOwn(catalogInstalled, entry.tag)) {
          selectModelToTest(catalogInstalled[entry.tag]);
        } else downloadModel(entry.tag);
      });
      const information = document.createElement("details");
      information.className = "catalog-info";
      const label = document.createElement("summary");
      label.textContent = "Model sources";
      information.append(label, popularity, links);
      const estimate = document.createElement("div");
      estimate.className = "fit-estimate";
      estimate.append(reason, memory);
      article.append(title, task, fit, estimate, revision, pull, information);
      return article;
    }));
    catalogStatus.textContent = "";
    updateControls();
  } catch (error) {
    status.textContent = error.message;
    catalogStatus.textContent = "Couldn’t refresh model estimates. Use Refresh specs above to try again.";
  } finally {
    button.disabled = false;
  }
}

function showRun({running: active, stopping: stopPending, result, error, exports, pull, ollama_port}) {
  const key = JSON.stringify([active, stopPending, result, error, exports, pull, ollama_port]);
  if (key === rendered) return;
  rendered = key;
  running = active;
  stopping = stopPending;
  const lmStudio = result?.preset.id === lmPreset;
  if (!lmStudio) lastRunModel = result?.model.name ?? lastRunModel;
  if (!model.value && lastRunModel && [...model.options].some((option) => option.value === lastRunModel)) {
    model.value = lastRunModel;
  }
  showPull(pull);
  updateControls();
  handoffRun = !lmStudio && !active && exports.includes("result.json") && result?.summary.completed
    ? result : null;
  handoffPort = ollama_port;
  showContinueSetup();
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
    const retry = result.status === "failed" && failure?.includes("/api/generate returned HTTP 500")
      ? "Ollama couldn’t run this model with its current settings. Try the starter model or another installed model."
      : result.error;
    status.textContent = [label, `${summary.completed} of ${planned} trials completed`,
      retry, failure === result.error ? null : failure].filter(Boolean).join(" · ");
  } else {
    status.textContent = "Run a quick test to see how long your model takes to answer.";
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
  const runTest = lmStudio ? "LM Studio quick text"
    : testChoices[result.preset.id]?.[0] || result.preset.id;
  const placementLabel = placements.length
    ? `Ran on ${placements.join(" / ")}` : "The runtime did not report where the model ran.";
  byId("placement").textContent = `${runTest} · ${placementLabel}`;
  const requestMode = result.preset.think_requested;
  const thinking = requestMode === false ? "Thinking off requested"
    : typeof requestMode === "string" ? `Thinking ${requestMode} requested` : "Model-default thinking";
  const requestedContext = format.format(result.preset.options.num_ctx);
  byId("configuration").textContent = [result.model.quantization, result.preset.id, thinking,
    context === requestedContext ? `${context} context tokens`
      : `Context: ${requestedContext} requested, ${context || "unreported"} observed`,
    `${format.format(result.preset.options.num_predict)} output token limit`,
    lmStudio ? "LM Studio" : result.ollama_version && `Ollama ${result.ollama_version}`,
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
    lmStudio ? (trial.lm_studio?.model_load_time_seconds ?? NaN) * 1e9 : trial.ollama.load_duration,
    trial.ollama.prompt_eval_duration, trial.ollama.eval_duration,
    trial.client.first_text_ns, trial.client.elapsed_ns,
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
    detail.textContent = lmStudio && key === "decode_tps"
      ? "Reported by LM Studio. Can include reasoning tokens." : explanation;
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
  showAnswer(summary, completed, capped);
  showTakeaway(result, active);
  if (thinkingCount) {
    notes.push(`The runtime streamed thinking in ${thinkingCount} of ${summary.completed} completed trials.`);
  }
  if (capped) {
    notes.push(`Ollama stopped at the output limit in ${capped} of ${summary.completed} completed trials.`);
  }
  if (summary.short_outputs) notes.push(`Short outputs excluded from generation speed: ${summary.short_outputs}.`);
  const hasCacheCount = result.trials.some((trial) => trial.phase === "measure" &&
    trial.status === "complete" && Number.isInteger(trial.ollama.prompt_eval_cached_count));
  if (summary.completed && !summary.metrics.prefill_tps.n && !hasCacheCount) {
    notes.push(lmStudio ? "Uncached prompt processing speed is unavailable for LM Studio."
      : "Ollama did not report cache counts for this run, so prompt processing speed is unavailable.");
  }
  byId("notes").textContent = notes.join(" ");
  byId("notes").hidden = !notes.length;
  for (const [id, file] of [["markdown", "summary.md"], ["json", "result.json"]]) {
    const link = byId(id);
    link.hidden = !exports.includes(file);
    configureReportLink(link, result.run_id, file);
  }
}

function showTakeaway(result, active) {
  const panel = byId("result-takeaway");
  panel.hidden = active || !result.summary.completed;
  if (panel.hidden) return;

  const first = result.summary.metrics.first_text_ms;
  const task = byId("takeaway-task");
  const prompt = byId("takeaway-prompt");
  const limit = byId("takeaway-limit");
  prompt.hidden = true;
  if (!first.n) {
    task.textContent = "The model ran but gave no visible answer in the measured trials.";
    limit.textContent = "Try Answer responsiveness or a smaller chat model before judging how it feels to use.";
  } else if (first.n < result.summary.completed || result.status !== "complete") {
    task.textContent = `Visible answers arrived in ${first.n} of ${result.summary.completed} finished trials.`;
    limit.textContent = "Repeat this test and check whether the answers are consistent before trying a longer task.";
  } else if (result.preset.id === "vision-v1") {
    task.textContent = "Try asking it to describe a photo or pull key details from a screenshot.";
    prompt.textContent = "Try this with a screenshot: List the visible error and the button I can use to retry.";
    prompt.hidden = false;
    limit.textContent = "Check each detail against the image before acting on the response.";
  } else if (result.preset.id === "deep-v1") {
    task.textContent = "Try one real document or source file and see how it handles the amount of text you actually use.";
    prompt.textContent = "Try this in chat: Explain what this file does and name one edge case I should test.";
    prompt.hidden = false;
    limit.textContent = "Check its explanation against the file. For app work, ask for one small change in a scratch project and run the tests yourself.";
  } else {
    task.textContent = "If the wait suits you, try rewriting an email, summarizing a note, or asking for a short code explanation.";
    prompt.textContent = "Try this in chat: Rewrite these notes as a three-sentence email. Keep the names and dates the same.";
    prompt.hidden = false;
    limit.textContent = "Building an app? Choose Longer text to check the wait with more input. Then try one small feature and check whether the change works.";
  }
}

function showContinueSetup() {
  const aider = byId("aider-handoff");
  aider.hidden = true;
  const panel = byId("continue-handoff");
  panel.hidden = !handoffRun;
  if (!handoffRun) return;
  const {model: tested, summary} = handoffRun;
  const context = summary.observed_contexts.length === 1 ? summary.observed_contexts[0] : null;
  const installed = Object.hasOwn(installedDigests, tested.name)
    && installedDigests[tested.name] === tested.digest?.replace(/^sha256:/, "");
  const ready = ollamaOnline && installed && Number.isInteger(context) && context > 0
    && Number.isInteger(handoffPort) && handoffPort > 0 && handoffPort <= 65535;
  byId("continue-setup").hidden = !ready;
  const status = byId("continue-status");
  if (!ready) {
    status.textContent = !ollamaOnline ? "Open Ollama and refresh the model list."
      : !installed ? "Run a new test with the installed model revision to get setup."
      : "This run did not confirm a single context size. Run a new test to verify your setup.";
    return;
  }
  status.textContent = `This run used ${tested.name} at ${format.format(context)} context tokens. Try Chat first. This test measured speed and did not check coding-agent tools.`;
  const tag = JSON.stringify(tested.name);
  aider.hidden = false;
  byId("aider-config").value = [
    `model: ${JSON.stringify(`ollama_chat/${tested.name}`)}`,
    "chat-mode: ask",
    "set-env:",
    `  - OLLAMA_API_BASE=http://127.0.0.1:${handoffPort}`,
  ].join("\n") + "\n";
  const config = [
    "name: LLM Bench Local", "version: 1.0.0", "schema: v1", "models:",
    `  - name: ${tag}`, "    provider: ollama", `    model: ${tag}`,
    `    apiBase: http://127.0.0.1:${handoffPort}`, "    roles: [chat]",
    "    defaultCompletionOptions:", `      contextLength: ${context}`,
  ].join("\n") + "\n";
  const field = byId("continue-config");
  if (field.value !== config) {
    field.value = config;
    byId("continue-copy-status").textContent = "";
  }
}

function showAnswer(summary, completed, capped) {
  const message = byId("result-summary");
  const {first_text_ms: first, wall_ms: total} = summary.metrics;
  message.hidden = !completed.length;
  const wait = first.n === summary.completed && first.n
    ? `The answer appeared after ${seconds(first.median)} (typical wait).`
    : first.n ? `When an answer appeared, the typical wait was ${seconds(first.median)}.`
    : "The model finished without showing an answer.";
  const finish = total.n ? ` A typical request ended after ${seconds(total.median)}.` : "";
  const limited = capped ? " Some replies reached the test’s length limit." : "";
  message.textContent = wait + finish + limited;

  const trial = completed.find(({client}) => Number.isFinite(client.first_text_ns)
    && client.elapsed_ns > 0 && client.first_text_ns <= client.elapsed_ns);
  byId("answer-timeline").hidden = !trial;
  if (trial) {
    const firstNs = trial.client.first_text_ns;
    const totalNs = trial.client.elapsed_ns;
    byId("answer-wait").style.width = `${firstNs / totalNs * 100}%`;
    byId("answer-timing-text").textContent = `Trial ${trial.index}: answer appears at ${seconds(firstNs / 1e6)}. Request ends at ${seconds(totalNs / 1e6)}.`;
  }

  const excerpt = completed.find((attempt) => attempt.answer_excerpt)?.answer_excerpt;
  byId("answer-preview").hidden = !excerpt;
  byId("answer-text").textContent = excerpt || "";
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
    configureReportLink(link, run.run_id, file);
    link.addEventListener("click", downloadReport);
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
  const plain = byId("compare-summary");
  const host = (run) => JSON.stringify([run.host_hardware?.cpu, run.host_hardware?.architecture,
    run.host_hardware?.ram_total_bytes, run.host_hardware?.adapters]);
  const config = (run) => Object.entries(run.model.configuration_sha256 || {}).sort().toString();
  const notes = [];
  plain.hidden = true;
  const mixedRuntimes = a && b && (a.preset.id === lmPreset) !== (b.preset.id === lmPreset);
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
    if (mixedRuntimes) notes.push("Writing speeds use different measurement methods. Compare runs from the same runtime for this metric.");
    const waitA = a.summary.metrics.first_text_ms;
    const waitB = b.summary.metrics.first_text_ms;
    const sameTest = JSON.stringify(a.preset) === JSON.stringify(b.preset);
    if (a.run_id === b.run_id) {
      plain.hidden = false;
      plain.textContent = "Choose two different runs to compare.";
    } else if (sameTest && a.status === "complete" && b.status === "complete") {
      plain.hidden = false;
      if (waitA.n < a.summary.completed || waitB.n < b.summary.completed) {
        plain.textContent = "Some trials produced no visible answer. Compare the answer counts before comparing wait times.";
      } else if (waitA.n >= 2 && waitB.n >= 2) {
        const delta = waitB.median - waitA.median;
        const overlap = waitA.min <= waitB.max && waitB.min <= waitA.max;
        plain.textContent = overlap
          ? `Typical wait was ${seconds(waitA.median)} for A and ${seconds(waitB.median)} for B. The ranges overlap.`
          : `In these runs, B’s typical wait was ${seconds(Math.abs(delta))} ${delta < 0 ? "shorter" : "longer"} than A’s.`;
      } else {
        plain.hidden = true;
      }
    }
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
      run?.preset.id === lmPreset ? "LM Studio quick test"
        : presets.find((preset) => preset.id === run?.preset.id)?.label || "Unavailable")],
    ["Runtime", ...selected.map((run) => run?.preset.id === lmPreset ? "LM Studio"
      : run ? `Ollama ${run.ollama_version || "(version unavailable)"}` : "Unavailable")],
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
        if (mixedRuntimes && key === "decode_tps") return "Different measurement";
        const stat = run?.summary.metrics[key];
        const source = run?.preset.id === lmPreset && key === "decode_tps" ? " · LM Studio reported" : "";
        return stat?.n ? `${format.format(stat.median)} ${unit} (${stat.n})${source}` : "Unavailable";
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
async function copyContinueSetup(entryOnly) {
  const field = byId("continue-config");
  const status = byId("continue-copy-status");
  const modelList = field.value.indexOf("\nmodels:\n") + "\nmodels:\n".length;
  const text = entryOnly ? field.value.slice(modelList) : field.value;
  try {
    await navigator.clipboard.writeText(text);
    status.textContent = entryOnly ? "Model entry copied." : "Setup copied.";
  } catch {
    field.focus();
    field.setSelectionRange(entryOnly ? modelList : 0, field.value.length);
    status.textContent = "Use your keyboard’s Copy shortcut to copy the selection.";
  }
}
byId("copy-continue").addEventListener("click", () => copyContinueSetup(false));
byId("copy-model-entry").addEventListener("click", () => copyContinueSetup(true));
byId("check-ollama").addEventListener("click", () => refreshModels());
byId("refresh-after-update").addEventListener("click", () => refreshModels());
byId("test-downloaded-model").addEventListener("click", () =>
  selectModelToTest(catalogInstalled[pulledModel] || pulledModel));
byId("refresh-history").addEventListener("click", refreshHistory);
byId("markdown").addEventListener("click", downloadReport);
byId("json").addEventListener("click", downloadReport);
byId("run-a").addEventListener("change", showComparison);
byId("run-b").addEventListener("change", showComparison);
window.addEventListener("focus", () => {
  if (!running && !starting && !downloading && !startingDownload) refreshModels();
});
window.addEventListener("hashchange", showView);
model.addEventListener("change", updateControls);
presetPicker.addEventListener("change", (event) => {
  chosenPreset = event.target.value;
  describePreset();
});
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
byId("catalog-task").addEventListener("change", filterCatalog);
byId("catalog-fit").addEventListener("change", filterCatalog);
async function startBenchmark(name, preset) {
  starting = true;
  actionStatus("Starting benchmark…");
  updateControls();
  try {
    await request("/api/run", {method: "POST",
      headers: {"Content-Type": "application/json", "X-LLM-Bench": "1"},
      body: JSON.stringify({model: name, preset})});
    await refreshRun();
  } catch (error) {
    actionStatus(error.message, true);
  } finally {
    starting = false;
    updateControls();
  }
}

byId("run-form").addEventListener("submit", (event) => {
  event.preventDefault();
  if (!runButton.disabled) startBenchmark(model.value, chosenPreset);
});
byId("lm-refresh").addEventListener("click", async (event) => {
  const button = event.currentTarget;
  const status = byId("lm-status");
  button.disabled = true;
  status.textContent = "Looking for models…";
  try {
    const {models} = await request("/api/lm-studio/models");
    const previous = lmModel.value;
    lmModel.replaceChildren(new Option("Choose a model", ""),
      ...models.map((name) => new Option(name, name)));
    if (models.includes(previous)) lmModel.value = previous;
    else if (models.length === 1) lmModel.value = models[0];
    status.textContent = models.length ? "" : "Download a language model in LM Studio first.";
  } catch (error) {
    lmModel.replaceChildren();
    status.textContent = error.message;
  } finally {
    lmModel.hidden = byId("lm-model-label").hidden = byId("lm-run").hidden
      = lmModel.options.length < 2;
    button.disabled = false;
    updateControls();
  }
});
lmModel.addEventListener("change", updateControls);
byId("lm-run").addEventListener("click", (event) => {
  if (!event.currentTarget.disabled) startBenchmark(lmModel.value, lmPreset);
});

async function poll() {
  await refreshRun();
  if (!ollamaOnline && !document.hidden && !running && !downloading
      && !byId("check-ollama").disabled) refreshModels(null, true);
  setTimeout(poll, running || downloading ? 650 : 2500);
}

showView();
refreshModels();
loadPresets();
refreshGuide();
refreshHistory();
poll();
