# LLM Bench roadmap

## Vision

Help someone find a local AI model their computer is likely to run, try it on a task they care
about, and take the tested model into their editor or coding tool.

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

## Where we are

Beta 12 is in local testing. See the [comparison, limitations and catalog checks](docs/beta-12.md).

[Beta.11](https://github.com/aamarnath1/llm-bench/releases/tag/v0.1.0-beta.11) is public for Windows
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

The public tag is `v0.1.0-beta.11`. The candidate targets `v0.1.0-beta.12`.
A new feature milestone can begin at `v0.2.0-beta.1`.
