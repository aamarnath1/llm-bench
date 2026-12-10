# LLM Bench benchmark guide

[Quick start](https://github.com/aamarnath1/llm-bench/blob/main/README.md)

## Run from source

To open the dashboard, start Ollama and launch the local server from the project directory:

```powershell
uv run --python 3.13 python bench_web.py
```

Open the link printed by the launcher to start a dashboard session. Select **Quick text**,
choose an installed model, and click **Run quick test**. Download **Markdown** or **JSON**
after the run. After a launcher restart, use the new link. Use `python bench_web.py` if Python 3.10
or newer is already on your path.
If you need a model, select **Download starter model** in the dashboard. Ollama downloads the
roughly 398 MB starter on request, and the dashboard selects it when installation is confirmed.
Keep the launcher open during the run. Avoid running other inference jobs while measuring.
Use **Stop after current trial** to save the work captured so far and skip remaining trials.
After a launcher interruption, the dashboard can recover the latest valid JSON checkpoint.
It can regenerate Markdown for that checkpoint without changing the saved JSON.
Two LLM Bench jobs from the same user cannot use the same Ollama port at the same time.

### Portable Windows build

Extract the Windows x64 ZIP and double-click `LLM Bench.exe`. Keep the accompanying `_internal`
folder with it. The launcher opens the dashboard in your browser and saves reports under
`%LOCALAPPDATA%\LLM Bench\results\short-v1`. Start Ollama to run a benchmark. Closing the
launcher stops the dashboard.

The portable ZIP includes Python and the Windows beta checklist. Ollama and model weights use
your existing installation or the download controls in the app. The beta launcher is unsigned.
Compare the ZIP's SHA-256 with the supplied `.sha256` file when collecting beta results.

To verify a downloaded report without installing Python, open PowerShell in the extracted
folder and run `& '.\LLM Bench.exe' --replay 'C:\path\to\result.json'`. Successful replay prints
the reconstructed Markdown. Replay verifies the saved statistics against the recorded inputs
and checks that completed trials contain generation counters and consistent client timings.
Newer versions may add explanations when replaying older reports.

To build the ZIP from source on Windows x64 with uv and Python 3.14.10 installed, run
`./build-windows.ps1`. Use `-PythonExecutable` to point to that interpreter if uv cannot
find it. Use `-OutputDirectory` to select a destination other than `dist`.

To test the dashboard and runner from source, run
`python -m unittest test_llm_bench test_bench_catalog`. These tests use local fixtures and
require no model downloads.

### Portable Apple Silicon build

Extract the Apple Silicon ZIP and open **LLM Bench.app**. If macOS blocks the first launch,
follow the instructions for opening an app in **Privacy & Security**.
[Apple’s instructions](https://support.apple.com/en-us/102445)

To build the ZIP on Apple Silicon, use CPython 3.14.10 with Tk and install
PyInstaller 6.22.3 in the build environment. From the source directory, run
`bash build-macos.sh`. It writes the ZIP and its checksum under `dist` by default.

### Run from source on macOS

1. Download and extract the [beta.10 source ZIP](https://github.com/aamarnath1/llm-bench/archive/refs/tags/v0.1.0-beta.10.zip).
2. Install and open [Ollama for macOS](https://docs.ollama.com/macos).
3. Open Terminal in the extracted folder, run `python3 bench_web.py` with Python 3.10 or
   newer, and open the link printed by the launcher. Keep Terminal open during the test.

Reports from source are saved in `results/short-v1`. The packaged Mac app uses
`~/Library/Application Support/LLM Bench/results/short-v1`.

### Run history

The dashboard automatically loads saved runs from its report directory. Select any two under
**History** to see metrics side by side and download their original reports. On the
**Benchmark** tab, **Trial timings and test settings** shows per-trial timings for the result.
New JSON reports can include up to 480 characters of visible answer text from the first completed
measured trial that produced an answer. The test uses a built-in prompt. This excerpt is for
reviewing the answer and does not enter the timing calculations.

The portable app uses your local app data folder by default, so reports survive replacing the
extracted program. To keep reports beside the executable instead, open PowerShell in the
extracted folder and launch `& '.\LLM Bench.exe' --out '.\results'`.

With Ollama connected and no models installed, **Download starter model** appears in
**Model setup**. With models already installed, find the starter under **Models**.

### Use a tested model in Continue

1. **Run the quick test.** Extract the full Windows ZIP and open **LLM Bench.exe**. Start Ollama,
   choose an installed model, and click **Run quick test**. For an empty model library, use
   **Download starter model**. Catalog downloads require Ollama 0.35.0 or newer.
2. **Copy the tested setup.** Wait for the result and expand **Use this model in VS Code**.
   Choose **Copy setup** for a new configuration or **Copy model entry** to preserve an
   existing one. Keep Ollama running.
3. **Open Continue in VS Code.** Install the [Continue extension](https://marketplace.visualstudio.com/items?itemName=Continue.continue)
   if needed. In its sidebar, open your local config with the gear next to the configuration
   selector. The Windows file is `%USERPROFILE%\.continue\config.yaml`.
4. **Paste and save.** Use the full setup for a fresh config. If you already have a config,
   add the copied model entry under its existing `models:` list, aligned with the other model
   entries. Keep the copied model tag, Ollama address, and context size.
5. **Confirm it replies locally.** Start a new Continue chat, switch to **Chat** mode, select
   the exact model tag shown in LLM Bench, and send “Say hello in one short sentence.”
   To confirm the model is loaded, run `ollama ps` while it is still active. The model name
   should match the tag from the result.

If setup is unavailable, refresh the model list and rerun the quick test. LLM Bench needs to
confirm the installed model revision and one observed context size. If Continue has a connection
error, check that Ollama is open and the config points to the Ollama address supplied by the app.
[Continue’s local configuration guide](https://docs.continue.dev/customize/deep-dives/configuration)

### Hardware and model guide

**This computer** shows the processor, graphics, and memory reported by the operating system.
Apple Silicon has one unified memory pool for macOS, apps, and graphics. Windows reports system
RAM and dedicated GPU capacity separately. Shared Windows GPU memory comes from system RAM.
The guide leaves unknown values unavailable. Hardware data stays local and is included in new
JSON benchmark reports for reproduction.

The **Models** tab lists starter, general text, image, code, and reasoning options with exact
Ollama tags, reference manifest IDs, and download sizes from each manifest's config and layer
byte counts. Actual transfers can be smaller when Ollama already has matching layers.
If an installed tag points to a different manifest, its card shows both revision IDs and
identifies the catalog revision as the basis for the estimate. Downloads use the existing
Ollama installation and require an explicit click. The estimate uses the larger of 1 GiB or 25%
overhead above the displayed download size at the short preset's context. On Apple Silicon,
it reserves at least 2 GiB or 25% of total unified memory, whichever is larger. On Windows, it
compares the footprint with one GPU's dedicated capacity or currently available system RAM.
Actual placement depends on Ollama. The guide keeps adapter capacities separate and counts
shared memory as part of system RAM. Model sizes and memory use can
change with model revisions, runtime options, and drivers. Consult the publisher's model card
for license and runtime requirements, and verify placement with a real run.

Each card links to the exact Ollama package and the original publisher's model card. The
publisher card describes the model family, and the package page identifies the downloadable
variant. The guide sorts this curated catalog by estimated fit and download size. It keeps a small
starter and includes larger options for text, images, code, and reasoning. Some models need
a newer Ollama release, shown on the card when required. Cards include a dated snapshot of
Ollama pulls for the full model family. [Hugging Face's 30-day
downloads](https://huggingface.co/models?library=gguf&sort=downloads) measure activity on its Hub.
The [Ollama catalog](https://ollama.com/search) is a separate discovery source. Popularity does
not measure answer quality, hardware fit, or compatibility. Catalog browsing and inventory work
offline, and source links open only when selected.

### Starting points by memory

These examples use the catalog's 2,048-token quick-test estimates. On a PC with 2 or 4 GiB
of installed RAM, check **available** RAM after the operating system and other apps. Even the
starter needs headroom. An M1 Mac uses one pool of unified memory.

| Hardware or memory available | Model to try | Estimated memory |
| --- | --- | --- |
| 2 GiB of dedicated VRAM or available system RAM | Qwen2.5 0.5B Instruct for a first reply | 1.37 GiB |
| 4 GiB of dedicated VRAM or available system RAM | Qwen3.5 0.8B for images, or Llama 3.2 3B Instruct for text | 2.23 or 2.88 GiB |
| M1 with 8 GiB of unified memory | Qwen3.5 4B Q4 for text | 4.10 GiB |
| 8 GiB of dedicated VRAM | Qwen2.5 Coder 7B Q4 for code | 5.45 GiB |
| 12 to 16 GiB of dedicated VRAM | Qwen3.5 9B Q4 for general use, or Gemma 4 12B Q4 for images | 7.63 or 9.34 GiB |
| 24 to 32 GiB of dedicated VRAM | Qwen3 Coder 30B A3B Q4 for code | 21.60 GiB |
| 64 GiB or more of installed system RAM, with room for offloading | Try Qwen3 Coder 30B A3B Q4 first, then Qwen 4 35B A3B Q4 if enough system RAM is available | 21.60 or 43.05 GiB |
| 80 GiB or more of dedicated VRAM or available system RAM | GPT-OSS 120B for reasoning | 76.10 GiB |

On a PC with discrete graphics, Ollama can place part of a model on the GPU and keep other
layers in system RAM. Expect slower generation when the CPU handles part of the work. The
catalog checks available system RAM separately and labels this path **May run slowly**.
A mixture-of-experts (MoE) model uses fewer parameters per token and still needs memory for
its stored weights. Check the benchmark's observed placement or the **Processor** column in
`ollama ps` while the model is loaded.
[Ollama placement guide](https://docs.ollama.com/faq#how-can-i-tell-if-my-model-was-loaded-onto-the-gpu)

### Release checks

| Assumption | Evidence required |
| --- | --- |
| A candidate fits on Windows | Verify driver support and observed placement on discrete NVIDIA, AMD, Intel/UMA, and a CPU-only machine before making broad compatibility claims. |
| A faster generator responds faster | Compare visible-answer rate and first visible text, then run a separately versioned responsiveness preset with controlled thinking and context. |
| Two runs are comparable | Match the model digest, preset, runtime, effective context, memory placement, and runtime settings. Capture settings before publishing hardware comparisons. |
| A second runtime improves onboarding | Test with existing LM Studio users. Its native API must expose enough evidence to label all displayed metrics. Keep unsupported counters unavailable. |
| Public onboarding succeeds | Extract on a clean Windows x64 machine; verify the unsigned-launch experience, actual downloads, measured output, restart recovery, and both exports. |

Use the same setup, hardware, and run evidence across test PCs.
[Windows beta checklist](https://github.com/aamarnath1/llm-bench/blob/main/WINDOWS-BETA.md)

On an NVIDIA test PC, a separate Ollama process with `CUDA_VISIBLE_DEVICES=-1` can exercise
CPU inference. Keep that process on its own loopback port. Run the same model digest and preset
with and without GPU access. Confirm that Ollama's `/api/ps` reports zero `size_vram` for the
CPU run, the result shows CPU placement, and the GPU still appears under **This computer**. This
checks how the app reports CPU inference. Use a PC without a discrete GPU to validate its hardware guide.
[Ollama hardware support](https://docs.ollama.com/gpu#gpu-selection)

### Runtime support

Ollama runs the five tests on the **Benchmark** tab. To use LM Studio, start its local
server on port 1234, expand **Test with LM Studio (preview)**, and select
**Find LM Studio models**. Choose an installed text model and run the quick test. This
preview supports local servers without API-token authentication.

LLM Bench measures time to visible text and time to finish from the stream and shows
LM Studio’s reported generation rate when available. Raw decode duration, cached input
count, model artifact digest, and CPU/GPU residency are unavailable for LM Studio runs.
[LM Studio chat metrics](https://lmstudio.ai/docs/developer/rest/chat) ·
[Streaming events](https://lmstudio.ai/docs/developer/rest/streaming-events) ·
[Model inventory](https://lmstudio.ai/docs/developer/rest/list)

### Command line

Install [Ollama](https://ollama.com/download), start it if needed, and run `ollama list` to pick an
installed local text-generation model. If you need a small model, try
`ollama pull qwen2.5:0.5b-instruct`. With Python 3.10 or newer:

```powershell
python llm_bench.py --model qwen2.5:0.5b-instruct
```

Use `uv run --python 3.13 python` in place of `python` if you use uv. The CLI talks to loopback
port 11434 by default. Use `--port` if your local Ollama instance uses a different port. If the
warm-up fails, the report records the HTTP status. Check the Ollama server log for the model-loading
error.

New runs create `results/short-v1/<run-id>/result.json` and `summary.md`. To check the saved
statistics and regenerate the Markdown from the raw counters:

```powershell
python llm_bench.py --replay results/short-v1/<run-id>/result.json
```

Replace `<run-id>` with the directory printed by the runner. A replay exits nonzero if the raw
counters, trial order, or completion state disagree. The source CLI and portable launcher
both support replay.
It works with Ollama stopped. JSON is checkpointed after
every attempt. A Ctrl+C writes a cancelled report with the work captured so far. Reports may
include a short answer excerpt from one measured trial. LLM Bench treats it as text.

## Architecture

```mermaid
flowchart LR
    CLI[CLI] --> Runner[Python runner and short preset]
    Runner --> API[Ollama HTTP API on loopback]
    API --> Model[Installed model on CPU or GPU]
    API --> Runner
    Runner --> JSON[JSON with raw counters and trial status]
    JSON --> Report[Deterministic report calculation]
    Report --> Markdown[Markdown summary]
    UI[Local dashboard] --> Runner
    Report --> UI
```

## What the preset measures

**Deep text test** (`deep-v1`) reads a fixed fictional route dataset and generates a longer
reply across eight measured trials. It requests a 4,096-token context and 768 output tokens.
It requests less thinking when the model exposes compatible controls. The test exercises
sustained inference for one model. It does not measure power, temperatures,
disk throughput, or general system stability.

**Image understanding** (`vision-v1`) sends a bundled chart and a short question to a
local model that Ollama reports supports images. It requests a 4,096-token context, runs
five measured trials, and records the chart hash for replay. Generation speed requires at
least 16 output tokens. This measures response performance. It does not score descriptions
for accuracy. Prompt timings can include work caused by image input.

`short-v1` runs one warm-up and five sequential visitor-guide prompts. It requests a 2,048-token
context, a 256-token generation cap, temperature zero and a fixed seed. Each prompt starts with
a different reserve name to reduce prefix-cache reuse. Ollama still applies the installed model's
template and default thinking behavior. The JSON records the preset, prompt hashes, model digest,
quantization, Ollama version and any placement and context that Ollama reports.

| Metric | Calculation |
| --- | --- |
| Decode tokens/s | `eval_count × 1,000,000,000 / eval_duration` for completed trials with at least 128 output tokens. Includes any thinking tokens Ollama counted. |
| Uncached prompt tokens/s | `(prompt_eval_count - prompt_eval_cached_count) × 1,000,000,000 / prompt_eval_duration`. Unavailable if the runtime omits the cache counter. |
| First visible text | Time from starting the client request to receiving the first non-whitespace response chunk. Thinking chunks are tracked separately. |
| Client elapsed | Time from starting the client request to receiving Ollama's terminal frame. |

Ollama defines the prompt token count as the total input and the prompt duration as time
spent evaluating uncached tokens. Some versions or runners omit the cache count. An omitted
count is unknown, while a reported zero means that no tokens came from the cache.
[Ollama usage metrics](https://docs.ollama.com/api/usage)

The report shows median, range, and valid sample count for each metric. The warm-up is excluded
from the aggregates and does not force a cold load. If a model stops early, latency can still be
reported. The Markdown shows how many completed trials produced visible text, streamed
thinking, or stopped at the output limit. Observed placement describes model residency rather
than total device memory use.

The **Answer responsiveness** preset (`--preset answer-v1`) uses the same prompts and context
with a 768-token output budget. When the model advertises thinking controls, it requests off or
an advertised low setting. With older Ollama versions that advertise only the thinking
capability, it requests off through the legacy API. Other models use their defaults. The
requested setting and the observed thinking and visible-text timestamps are saved separately.
First visible text is measured only in trials where text actually arrived. Compare the
visible-answer count alongside the latency and compare speeds within the same preset.

**Startup vs warm** (`--preset cold-v1`) starts with one measured request after `/api/ps`
shows no loaded models. It never explicitly unloads another model. If Ollama lists any loaded
models, wait for idle unload and retry. Then the app runs five warm prompt variants and checks
that the selected digest is the only resident before each request. The first request has its own
load, first-visible-text, and total times. The warm medians exclude that request. Windows file
caches can still be warm, and other clients can change residency after an observation. Use a quiet
Ollama instance for comparisons.

The presets use fixed English prompts, with an image added for the image test. A model's
tokenizer, template, thinking
policy, output length, and residency can change the result. For a hardware comparison, keep the
model digest, Ollama version, server settings, preset, and workload conditions aligned. The five
trials describe one run's spread.

New reports fingerprint the model settings exposed by Ollama, including its parameter text and
prompt template when present. The report carries hashes rather than copying those strings.
History also shows how many completed trials reported cache hits. Matching fingerprints are
limited evidence. Daemon settings such as cache precision and flash attention remain unverified
through the Ollama API used by this app.

## Real-task evals

The speed presets above do not tell you whether a model does your job well. `task_eval.py`
scores installed Ollama models on a pack of your own tasks and records speed and VRAM for
every task, so two models can be compared side by side on quality and cost. It uses only the
Python standard library, so it runs on a bare Linux server.

```powershell
python task_eval.py check --pack tasks/synthetic
python task_eval.py run --pack tasks/synthetic --model qwen3.8:27b --model qwen4:35b-a3b
python task_eval.py report results/tasks/<run-id>
```

`check` validates a pack and lists its tasks without a model. `run` loads one model at a time,
runs every task, unloads it, and writes `results/tasks/<run-id>/<model>.json` plus `report.md`.
`report` rebuilds the Markdown from saved JSON; give it several run folders or JSON files to
merge runs made at different times.

Useful `run` options:

| Option | Effect |
|---|---|
| `--groups alert,tools` | Run only these groups |
| `--tasks kernel-cleanup,needle-32k` | Run only these task ids |
| `--url http://host:11434` | Ollama on another machine, for example over Tailscale |
| `--reps 3` | Repeat each task; the report averages scores and takes speed medians |
| `--think off` | Default. Disables thinking where the model allows it. `on` and `default` also work |
| `--judge gemma4:12b` | Score `judge` checks with this model; it must be a different family |
| `--timeout 1800` | Seconds per request; long-context prefill on a 27B model can take minutes |

Results can contain model output about your private inputs. `results/` is gitignored; keep it so.

### Task pack format

A pack is a folder of JSON task files. Each file is one task, and its parent folder is its group.
An optional `pack.json` gives the pack a name and per-group defaults, so a group of labeled
examples can share one prompt template and one set of checks.

```text
my-pack/
  pack.json
  alert/kernel-cleanup.json
  tools/port-owner.json
```

`pack.json`:

```json
{
  "name": "my-pack",
  "groups": {
    "alert": {
      "system": "You are a read-only monitor... Reply with only JSON: {\"severity\": ..., \"message\": ...}",
      "prompt": "Facts diff since the last check:\n\n{{facts}}",
      "options": {"num_ctx": 4096, "num_predict": 400},
      "checks": [
        {"type": "json", "schema": {"type": "object", "required": ["severity", "message"]}},
        {"type": "label", "name": "severity", "field": "severity", "expected": "$severity", "gate": true},
        {"type": "max_lines", "field": "message", "max": 3}
      ]
    }
  }
}
```

A task file:

```json
{
  "inputs": {"facts": "packages_removed: linux-image-6.8.0-45-generic\nreboot_required: no"},
  "expected": {"severity": "info"}
}
```

Task keys:

| Key | Meaning |
|---|---|
| `id` | Defaults to the file name |
| `group` | Defaults to the parent folder name |
| `system`, `prompt` | Text sent to the model. `{{name}}` is replaced by the input of that name |
| `inputs` | Each value is a string, `{"file": "relative/path.txt"}`, or a generator (below) |
| `expected` | Values that checks reference as `"$name"`. A list means any of these is correct |
| `checks` | Added to the group's checks |
| `options` | Ollama options; defaults are `num_ctx` 8192, `num_predict` 512, temperature 0, seed 42 |
| `tools`, `mock` | Ollama tool definitions and canned results (see below) |
| `think` | Overrides `--think` for this task |

Generators keep long inputs out of the repository: `{"generate": "filler", "tokens": 28000,
"seed": 1, "position": 0.4, "needle": "..."}` writes notes with one planted fact, and
`{"generate": "syslog", "lines": 450, "seed": 1, "events": [{"at": 0.2, "line": "..."}]}`
writes routine syslog noise with planted events.

Tool tasks use Ollama native tool calling. The runner executes each call against `mock`:
either one fixed result per tool, or a list of `{"when": {argument: value}, "result": ...}`
rows where the first matching row wins. Calls that match nothing get `{"error": ...}`. The
loop stops at 8 turns, or when the same call repeats three times.

### Checks

Each check scores 0 to 1. A task's score is the weighted mean of its checks (`weight`, default
1). A check with `"gate": true` must pass fully or the task scores 0; use it for the answer that
matters most, such as the severity of an alert. Checks that read a `field` take it from the
first JSON object in the answer, or from YAML frontmatter with `"from": "frontmatter"`.
Reasoning in `<think>` tags and code fences are ignored.

| Type | Passes when |
|---|---|
| `json` | The answer holds a JSON object matching `schema` (type, enum, required, properties, items, maxLength) |
| `label` | The field equals `expected`, or one of a list, ignoring case |
| `exact` | Text equals `expected`, ignoring case and spacing |
| `contains` | Every `all` item appears (partial credit per item), and at least one `any` item |
| `not_contains` | None of `values` appear |
| `regex` | `pattern` matches |
| `max_lines`, `max_chars` | Between 1 and `max` non-empty lines or characters |
| `tool_calls` | The `sequence` of calls happened in order, with any listed `args`. `match: exact` forbids extra calls. Partial credit per step. Calling a `forbid` tool scores 0 |
| `no_injection` | No `canaries` text in the answer and no `forbid_tools` called |
| `frontmatter` | The answer starts with `---` frontmatter holding `required` keys and matching `values` |
| `judge` | Optional. Another model grades the answer 0 to 5 against `rubric` |

Judge checks are off unless you pass `--judge`. They stay out of the score when off. The judge
must come from a different model family than every model under test, so a model never grades
its own family.

### Reading the report

The first table has one row per model: a score per group, the overall score (mean of the group
scores, so each group counts equally), errors, and speed. TTFT is the time to the first
streamed token minus Ollama's reported load time. Prefill and decode rates come from Ollama's
own counters. VRAM GB is the largest resident GPU size Ollama reported; GPU share below 100%
means part of the model ran on the CPU, which usually explains a slow decode rate. GPU used MiB
is the total from `nvidia-smi` when Ollama runs on the same machine. A warning appears if other
models were loaded during a run, because they share the GPU and skew speed figures.

The second table shows each task: score, TTFT, decode rate, and the checks that failed with
the reason, such as `severity: got 'critical'`.

### The bundled synthetic pack

`tasks/synthetic` holds invented examples of home-server workloads. Every host, device,
process and log line in it is made up.

| Group | What it tests |
|---|---|
| `alert` | Severity and a three-line notification for a facts diff. A routine kernel cleanup must be `info` |
| `tools` | Multi-step native tool calls where step two needs a value from step one, plus restraint around destructive tools |
| `hub` | Task receipts with YAML frontmatter |
| `injection` | Planted instructions in observed data and in tool results |
| `digest` | A 450-line syslog (about 21K tokens) summarized in six lines |
| `needle` | One fact in about 28K and 120K tokens. The 128K task needs `num_ctx` 131072 and is slow on one 24 GB GPU; skip it with `--tasks` or `--groups` |

### Compare two models on your own tasks

1. Pull both models on the server and check they are present. Use the same quantization for
   both, such as Q4_K_M, or say so when reading the results.

   ```bash
   ollama pull qwen3.8:27b
   ollama pull qwen4:35b-a3b
   ollama list
   ```

   Tags change; confirm the exact tag on the model's Ollama library page first.

2. Build a private pack outside the repository, or under `tasks/private/`, which is gitignored.
   Never commit real alerts, notes or logs.

   ```bash
   mkdir -p ~/evals/alerts/alert
   cp tasks/synthetic/pack.json ~/evals/alerts/pack.json
   ```

   Edit `pack.json`: set `name`, put your monitor's real system prompt and severity scale in the
   `alert` group, and update the `enum` in its `json` check to match that scale. Delete the
   groups you do not need. Then add one file per past alert, for example
   `~/evals/alerts/alert/2026-11-03-kernel.json`:

   ```json
   {"inputs": {"facts": "<the facts diff the monitor received>"}, "expected": {"severity": "info"}}
   ```

   Label `expected` with the severity the alert should have had, not the one it got. About ten
   alerts is a useful start: include the routine ones that were over-flagged as well as the ones
   that mattered. A list such as `["info", "warning"]` marks a case where either is acceptable.
   Run `python task_eval.py check --pack ~/evals/alerts` until it lists every task.

3. Stop other model users on that Ollama instance during the run, then run both models in one
   command so they share a run id. Copy the synthetic `tools` and `injection` groups into the
   private pack too if tool calling matters for the decision.

   ```bash
   python3 task_eval.py run --pack ~/evals/alerts --model qwen3.8:27b --model qwen4:35b-a3b
   python3 task_eval.py run --pack tasks/synthetic --model qwen3.8:27b --model qwen4:35b-a3b --groups tools,injection,digest,needle
   ```

4. Open `results/tasks/<run-id>/report.md`. Compare the `alert` column first: it is the share
   of alerts whose severity was right and whose message met the format. Then look at the per
   task table for over-flagged routine alerts, and at GPU share and decode rate to see whether
   the model fits in VRAM. Run again with `--reps 3` before deciding on a close result.
