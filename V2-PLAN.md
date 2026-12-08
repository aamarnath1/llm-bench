# LLM Bench V2 design archive

This plan records the beta.3 to beta.4 design work. For current setup and supported features,
see the [README](README.md), [benchmark guide](BENCHMARK-GUIDE.md), and [roadmap](ROADMAP.md).

**Goal.** Someone who uses ChatGPT or Claude and has never installed a local model can choose one their computer is likely to run, try it, and explain what the result means. An experienced user can still inspect timing details, compare runs, and export data.

**Starting point.** Beta.3 ships the same local dashboard on Windows x64 and Apple Silicon. It already has model downloads, multiple presets, trial timings, run history, A/B comparisons, and replayable Markdown and JSON reports. The Ollama setup link and metric explanations are in collapsed sections. Hardware detection returns useful data on Windows and mostly empty fields on Mac. Generation rate comes from Ollama's decode interval. These are gaps in onboarding, hardware coverage, and interpretation.

## The first five minutes

```mermaid
flowchart LR
    A["Open LLM Bench"] --> B["See what this computer can run"]
    B --> C{"Ollama ready?"}
    C -->|No| D["Download or open Ollama"]
    D --> C
    C -->|Yes| E["Choose one model for a task"]
    E --> F["Run the quick test"]
    F --> G["See wait time, writing speed, and finish time"]
    G --> H["Compare a run or explore cloud examples"]
```

Use three destinations **Start**, **Models**, and **Results**. Start opens directly to one action that reflects the current setup. Returning users with a model installed land on **Run quick test**, with their last model selected if it is still installed. Advanced test choices remain available from the run screen.

### Start

Use this introduction at first launch:

> Run AI on your computer. A local model can draft, rewrite, or summarize text without sending your prompt to a cloud provider. After the download, supported local models can run offline. Start with a small model and see how it feels on your machine.

Visible setup labels:

| App state | What the user sees |
| --- | --- |
| Checking | Checking whether Ollama is ready… |
| Unreachable | **Get Ollama** and **I already installed it**. Explain how to open it and offer **Check again**. |
| Ready, no models | **Get this starter model**, with the download size, example task, and why it is a fit. |
| Downloading | Model name, reported progress and status, then an obvious retry on failure. |
| Ready, model installed | **Run quick test**. The chosen model and example prompt are visible. |

Use the official graphical Ollama installers. Mac setup opens the official download page, then asks the user to drag Ollama into Applications and open it. Windows setup uses the official installer, then asks the user to open Ollama. Recheck the local connection when the user returns and provide a manual check. A failed connection means unreachable, which also covers an installed app that is closed. Keep prior results accessible throughout setup. A separate launch action can follow once both launchers can reliably find Ollama through trusted OS paths. [Ollama for macOS](https://docs.ollama.com/macos) · [Ollama for Windows](https://docs.ollama.com/windows)

### Models and this computer

Put **This computer** near the first model recommendation and make it available before Ollama is running. Show detected chip or CPU, graphics, total memory, and whether memory is shared. On Apple Silicon, display one **Unified memory** number and report the chip and GPU when detected. On Windows, display system RAM and dedicated graphics memory separately. Show available memory or a GPU working-set estimate only when a trustworthy platform source supplies it, with a label that says what the number represents. Unavailable fields stay unavailable.

On Mac, collect total memory with `sysctl` and evaluate structured `system_profiler` output for chip and graphics details. Run probes with a timeout and return only the hardware fields the app displays. Keep serial numbers and other device identifiers out of reports.

Offer a short list organized by **Everyday writing**, **Coding**, and **Understand images**. Each row shows a practical use, the exact download size when known, a provider and model version, a memory-fit estimate, and any capability needed for that task. Sort by task and fit first. Popularity and model-card links live in the details. Keep the full installed-model list available for people who know what they want.

| Fit label | Meaning and next action |
| --- | --- |
| **Good starting point** | Estimated footprint has headroom on this machine at the selected test settings. |
| **May run slowly** | Limited headroom or possible CPU participation. Show the specific reason and offer a smaller model. |
| **Probably too large for this test** | Known memory budget falls below the estimate for the selected package and settings. Offer a compact variant or smaller workload. |
| **Fit unknown** | Necessary hardware, runtime compatibility, or package information is missing. |

Estimate from the exact quantized revision, memory for the selected context and workload, runtime overhead, and OS headroom. Use a documented conservative heuristic until measured on target hardware. Keep disk availability separate and check it only when the model storage volume can be identified. Avoid double-counting Windows shared graphics memory and Mac unified memory. Keep adapter budgets separate unless Ollama confirms aggregation. Show a distinct **Ran on this computer** result only after a successful local test. A load or allocation failure applies to that attempt and configuration. Apple's Metal working-set value is a performance approximation. [Apple Metal documentation](https://developer.apple.com/documentation/metal/mtldevice/recommendedmaxworkingsetsize)

### Results

Lead with a sentence such as **“Your answer started after 0.5 seconds and finished in 6.1 seconds on this Mac.”** Mark illustrative examples in prototypes. In the app, use measured values and label the summary statistic and workload. Draw the request timeline from one identified trial so the stages add up. Leave unavailable stages unlabeled on the diagram and explain the reason next to it.

| Label | Explanation shown next to the value |
| --- | --- |
| **Wait for an answer** | Time until the first answer text appeared. |
| **Writing speed** | How fast the model generated pieces of text. This can include thinking tokens. |
| **Time to finish** | Time from sending the task until the run ended. Flag output limits, partial trials, or no visible answer. |

Keep generation tokens per second, prompt processing, trial timing bars, placement, sample counts, and exports in **Technical details**. Numeric values already reported by beta.3 retain their definitions. Show why data is missing, including when a model produced thinking without an answer or Ollama omitted a cache count. Use visible captions for essentials and keyboard- and touch-accessible help for extra detail.

**Compare two runs.** Lead with plain English, for example **“Model B started answering 0.7 seconds sooner on the same quick test.”** Use this wording only when the measurements and workload support it. Show whether test, version, output caps, reasoning settings, and relevant conditions match. If they differ, keep the values and explain the differences beside them. Surface task capability separately. An image test is about an input image, and a speed test by itself gives no answer-quality score.

### Cloud reference

Add a small **How does this compare?** section with a few named frontier and budget cloud API results, plus a link to the source. Each reference needs an exact model and reasoning setting, provider or endpoint basis, observation window, retrieval date, metric definition, and workload. Display references side by side with local results using clearly named measurements. Avoid sharing an axis, taking ratios, or declaring a winner where workload, denominators, or token definitions differ. Use stale or unavailable states. Start with a public methodology link and a reviewed, dated snapshot only where the source allows redistribution. [Artificial Analysis methodology](https://artificialanalysis.ai/methodology)

For a later matched comparison, use the same public test prompts, stated answer-length targets, fixed model settings, and repeated trials. Compare time to first visible answer and time to a completed answer before rates across different tokenizers. Show the outputs or a small explicit rubric so a task that finishes quickly with a wrong answer is visible. Publisher benchmarks can provide additional context with source, settings and task labels. A live API test, if added, would require an explicit action that states what prompt is sent and any cost.

## Look and interaction

Keep the existing lightweight browser app and warm neutral palette. Use a readable system font, one accent for the next action, and a single-column reading order from device to model to result. Use rows for models and a timing diagram for the result. Keep core explanations beside the numbers. Statuses have text as well as color, and downloads and accessibility announcements stay in context. Verify keyboard navigation and a 320px viewport. Move secondary controls into the stage where they matter.

## Build order and proof

1. **First-run success.** Update the shared HTML, CSS and JavaScript, reusing the existing Ollama connection, download and quick-test endpoints. Ship the official installer handoff, explicit reconnect states, beginner copy, and a visible result timeline. Validate with clean Windows and Mac profiles, an installed-but-closed Ollama app, no models, and an interrupted download.
2. **Hardware guidance.** Extend the local hardware probe and catalog rules with a Mac hardware snapshot, conservative package-fit classifications, and per-field unknown states. Preserve the existing Windows data. Validate with captured and synthetic hardware cases, then a real Apple Silicon Mac and a Windows system with dedicated graphics. Add integrated-GPU and CPU-only examples before claiming coverage for those paths. Test constrained memory, insufficient disk, hardware probe failures, multiple adapters, and unsupported image workloads.
3. **Useful comparisons.** Improve A/B interpretation and add dated public cloud reference data or links. Extend result presentation independently of the report format, and add new versioned measurement fields only where raw evidence supports them. Validate sample eligibility, reasoning-only output, mismatched workloads, old saved runs, and recomputation from the raw timings. Keep local tests and reports usable offline.

**Usability release check.** Give a new user a clean machine and ask them to find out whether their computer can run an AI to summarize text. Observe without coaching. They should find setup, choose a sensible model, run it, reopen the saved result, and explain the difference between the wait for an answer and how good the answer is. Repeat with a returning user who needs the detailed timing and export options. Use fresh downloads and actual Ollama runs on Windows and Apple Silicon. Mac CI covers launch and asset checks. Validate Gatekeeper on a clean Mac and check first-launch friction before describing an installer as seamless. Treat confusion as a design issue to fix and retest.

**Later.** A **Try this model** playground is a better first step toward chat than a conversation manager. Defer full chat, extra runtimes, and live cloud API connectors until the first-run workflow works for beginners.

**Status.** Beta.4 packages the V2 guided setup, hardware estimates, results, and comparison improvements for Windows and Apple Silicon. A real Ollama run on a physical Apple Silicon Mac and an unassisted first-time walkthrough remain open validation checks.
