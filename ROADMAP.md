# LLM Bench roadmap

## Vision

Help someone find a local AI model their computer is likely to run, try it on a task they care
about, and take the tested model into their editor or coding tool.

## Personalized recommendations

Beta 12 includes the following checks. Keep the default check at five tasks and one pass.
Use the existing Models, Model quality and History views. Keep the longer suites optional.

### 1. Compare two choices from Models

- Select two Ollama models from the shortlist. Detect aliases of the same
  revision and explain why comparing them would repeat the same test.
  For each missing model, show the package size and require an explicit Download
  click. If the size is unavailable, say so. Keep the selection while downloading.
  Wait for the user to start the test after both models are ready.
- Open the existing quality form with both selected. Preview five tasks per model,
  ten attempts total, thinking off where supported. Offer the six programming tasks
  for coding. Show the total before the user starts. Never download a second model
  or start inference just because someone opened the comparison.
- Use the same task pack, order, seeds, context, output limits and thinking policy.
  Record what the runtime actually reports. Flag missing or mismatched settings.
- Show full passes, time to first visible text when measured, and failures separately.
  Link the questions where results differed and the evidence export. If only time to
  first output is available, label it precisely. Never count thinking as visible text.
- State the user's priority before running. Default to full passes for the chosen
  task. Name a winner for this test only when the evidence supports one. Show the
  alternative beside it, including any advantage in wait time or memory. Show ties
  and insufficient evidence explicitly. No hidden composite or brand preference.
- **Acceptance**. Reversing the model order must preserve the verdict for the same
  evidence. Test ties, missing models, incompatible settings, stopped runs,
  timeouts, clipping and a quality versus speed trade-off. No winner for incomplete
  or incompatible runs. A five-task result describes this sample only.

### 2. Match the recommendation to conversation length

- Separate the quick speed baseline (2K) from the user's intended workload. Offer
  8K, 16K, 32K, 64K and 128K, plus 256K or longer when model and runtime support
  can be verified. Explain why a length is unavailable or unverified.
- Keep long tests opt-in. The full practice pack already requests 32K and 128K
  retrieval checks. Add a 64K checkpoint and let users test one selected length
  without running the entire pack. Check retrieval at multiple positions and include
  a task requiring facts from different sections. Report retrieval and reasoning
  separately. Show actual prompt tokens when available alongside the configured
  window. A large allocation alone does not demonstrate usable context.
- Separate the model weights, context cache and runtime allowance. Use architecture
  and cache information specific to that revision where available. Avoid scaling the
  entire model size with context. Show unknown when the inputs are insufficient.
- Check model limits and leave room for the reply. Distinguish one Windows GPU,
  possible CPU fallback and Apple's shared memory. Keep external memory assumptions
  separate. Never present a short test as validation of a longer conversation.
- **Acceptance**. Check memory boundaries, missing metadata and unsupported lengths.
  Compare estimates with observed allocations where available. Save requested and
  observed context separately. If a test uses a different length, disclose it before
  starting and keep the result out of that length's recommendations.

### 3. Expand the external evidence

- Start with Gemma, DeepSeek, Mistral and small models that run on modest hardware.
  Check the [OpenEvals snapshot](https://huggingface.co/spaces/OpenEvals/local-llm-leaderboard/blob/3a18b206d139ffcaee5dc5ca5b55ea4bb63e4241/results.json)
  and other primary sources for redistribution rights and reproducible task results.
  Keep only a compact offline snapshot of verified facts with source links.
- Record model revision, quantization, runtime, agent, benchmark version, task count,
  scoring method and uncertainty when available. Compare only compatible runs.
  DeepSeek V4.1 Flash results cannot stand in for DeepSeek R1 Distill.
- **Acceptance**. Verify each imported row against its pinned source. Test exact matches,
  related variants, conflicting configurations and missing coverage. A related result
  can explain a trade-off. It cannot score another package. Missing evidence stays unknown.

### Automatic updates

- Refresh local recommendations after a completed test, model revision change or
  hardware refresh. Reuse saved evidence without rerunning models. Keep completed
  history available after a failed or partial run. Match by revision, hardware,
  task pack, context and settings before reusing a result for a comparison.
- Keep public reference data separate. Automatically refresh versioned snapshots
  when online updates are enabled, with a manual refresh and an offline option.
  Fetch the same public data for everyone. Never upload model lists, hardware,
  prompts or answers. Validate source, schema, version and integrity before replacing
  the last good snapshot. Display the source date and preserve prior report versions.
- **Acceptance**. Verify that a completed local run updates the shortlist offline.
  A stale, malformed or interrupted external update must preserve local evidence
  and the last valid snapshot. No model downloads or inference during refresh.

### Verification before handoff

Run unit and browser checks on Windows x64 and Apple Silicon for the same commit.
Test the packaged launchers, narrow screens, offline startup and exports. Replay saved
comparisons and check both archives against the source. Label fixtures separately from
live measurements. Use installed Qwen 3.5 9B and Gemma 4 12B for the first Windows trial
if available. Record Mac inference separately from Mac build and browser checks.

## Dashboard performance

Target a 10x improvement in the time people wait to open and revisit large task reports.
Track response bytes separately from elapsed time. Test the same saved questions and
answers on Windows and Apple Silicon, including a lower-memory machine.

- Record browser CPU profiles, server flame graphs and transferred bytes for first
  visits and repeated refreshes. Keep median and p95 alongside sample counts.
- Reduce repeated report transfers, compress large responses and verify that a changed
  run still refreshes. Raw exports must preserve the original timing and grade evidence.
- Profile parsing, layout and question expansion before changing rendering. Check the
  full 541-prompt and two-model views as well as the 96-question pack.
- Measure visible results from navigation through paint. Publish a speedup only for the
  workload and platform measured. Dashboard changes cannot accelerate model inference.

### First Windows measurement

On one Windows Chrome installation, the local two-model quality report covered 384
attempts. The encoded body fell from 570,984 to 31,007 bytes on a full fetch and to
469 bytes on an unchanged refresh. Median fetch and parse time fell from 6.0 to
4.9 ms over 25 requests. Median refresh time fell from 6.4 to 1.4 ms over 80 requests.
These are local observations during inference. Full navigation through paint remains
unmeasured. The browser speed goal remains open.

### Windows dashboard follow-up

Compared Beta 12 (fd83fd4) with 12-row first batches, catalog work limited to Models,
and one compressed view cached per completed report. The underlying data is unchanged.
Filter and Show all work across all rows. The time to display every row is a separate
workload from displaying the initial screen.

Headless Edge on one Windows computer at 1400 × 900. Two passes in opposite order,
30 observations per action per version per pass, after two warm-ups. Median / p95 in
milliseconds, through two animation frames as a proxy for a paint opportunity.

| Action | Beta 12 | Revised |
| --- | ---: | ---: |
| Saved 96 questions × two passes × two models, empty report cache | 39.00 / 67.60 | 25.75 / 32.30 |
| Same saved report, warm server cache | 48.90 / 70.50 | 20.75 / 24.70 |
| Return to the saved report | 26.65 / 42.10 | 9.10 / 11.70 |
| Filter saved attempts | 16.35 / 27.30 | 8.40 / 8.60 |
| Open one saved answer | 8.30 / 8.50 | 8.40 / 8.60 |
| 541-row fixture, warm server cache | 70.35 / 98.70 | 15.70 / 22.70 |
| Return to the 541-row fixture | 46.85 / 62.90 | 8.50 / 11.50 |
| Filter the 541-row fixture | 32.75 / 69.90 | 8.40 / 8.70 |

The 541-row layout uses published IFEval identifiers and simulated results. It measures
UI cost only. Its median synchronous filter work dropped from 7.45 to 0.50 ms.
The end-to-end 10× goal is still open. Returning to a report checks for changes in
the background. No inference was timed. Apple Silicon performance remains unmeasured.

## Where we are

Beta 13 adds a guided dashboard, interactive lessons and three-model quality comparisons.

Beta 12 adds guided comparisons and optional long-document checks. See the [comparison, limitations and catalog checks](docs/beta-12.md).

[Beta 12](https://github.com/aamarnath1/llm-bench/releases/tag/v0.1.0-beta.12) is available for Windows
x64 and Apple Silicon. It guides Ollama setup, recommends a starter model, shows estimated memory
fit, and reports measured performance with an answer excerpt. Beta.10 expands the catalog to
14 builds and adds memory and offload guidance to both packages. The Windows flow was tested from
an empty model library through a local reply in Continue. For beta.9, the Windows
package completed a live Quick text run and reopened both report exports after restart.
The Mac package passed launch, dashboard access, and hardware checks on Apple Silicon
CI. Physical Mac inference and an unassisted first-time walkthrough are still open.

## 1. Make the beta portfolio-ready

- Keep the first action visible. The core path is **Set up → Choose a model → Run quick test →
  Understand the result**. Keep the actual answer and timing explanation visible, with raw trial
  details and exports available when needed.
- Repeat the empty-library test on a physical Apple Silicon Mac. Give a new user one task
  without coaching. Can they install, pick a model, run it, reopen a
  result and explain what the result means? Record where they hesitate.
- Verify unsupported or missing hardware, interrupted downloads, stopped and recovered runs,
  large models, and trials without visible answers. Verify report timing against the raw fields
  and flag mismatched workloads in comparisons.
- Review the source, Git history, and actual release archives for secrets and unintended files.
  Record the exact bundled Python, PyInstaller, and native libraries on each platform and check
  their advisories before shipping. Verify the release artifacts and document signing status.
- Test that ordinary web pages cannot issue dashboard actions or get dashboard API responses.
  Keep Ollama and the dashboard on loopback. Provide a private security reporting channel and
  publish clear disclosure guidance. Separate the app's controls from the security of an Ollama
  installation or an external editor.
- Add a short portfolio demo, a screenshot scrubbed of machine-specific information, a quick
  start, and a feedback link. Choose and document a license before describing the repo as
  open source.

## 2. Take the tested model into your coding tool

**Continue in VS Code.** Open **Use this model in VS Code** beside a saved result to copy the
tested model tag, local Ollama address, and observed context size into Continue. LLM Bench and
Continue talk to the same local Ollama runtime. The user reviews and pastes the configuration.
The tested path is Continue’s **Chat** mode on Windows.
[Windows walkthrough](BENCHMARK-GUIDE.md#use-a-tested-model-in-continue)

**Aider.** Aider can use the tested Ollama model in a terminal. Start in Ask mode
with one file or a short snippet. The benchmark measures timing at the recorded context size.
Aider can request a different context for longer tasks.
[Aider's Ollama guide](https://aider.chat/docs/llms/ollama.html)

## 3. Measure readiness for a task

Show three independent findings alongside a model:

| Finding | What supports it |
| --- | --- |
| **Estimated fit** | Model revision, memory, and the selected context budget |
| **Ran on this device** | A completed local test at these settings |
| **Works in this tool** | A recorded end-to-end check for the named role and settings |

Add task-specific checks in order of complexity: everyday chat, code explanation, and structured
tool calling against a small local fixture. Report complete and correct output separately from
latency. Check longer contexts before recommending a model for larger repositories. Add OpenCode
after the first editor path works and its context and tool requirements can be checked.
[Ollama's OpenCode guide](https://docs.ollama.com/integrations/opencode)

## 4. Benchmark more local runtimes

**LM Studio preview.** The short test measures time to visible text and full response
time and preserves LM Studio's reported generation rate alongside raw measurements.
The initial connector uses the local server on port 1234. Test authentication, other ports,
and Apple Silicon inference next. Then evaluate
[llama.cpp](https://github.com/ggml-org/llama.cpp/tree/master/tools/server) for people who run
GGUF files directly.

## Release numbering

Use [Semantic Versioning](https://semver.org/) with Git tags in the form `vMAJOR.MINOR.PATCH`.
The major number is for breaking changes, the minor number for compatible features, and the
patch number for compatible fixes. While the project is at major version zero, its interface
can still change as it matures.

The Beta 13 tag is `v0.1.0-beta.13`.
A new feature milestone can begin at `v0.2.0-beta.1`.
