# LLM Bench roadmap

## Vision

Help someone find a local AI model their computer is likely to run, try it on a task they care
about, and take the tested model into their editor or coding tool.

## Where we are

[Beta.4](https://github.com/aamarnath1/llm-bench/releases/tag/v0.1.0-beta.4) is public for Windows
x64 and Apple Silicon. It guides Ollama setup, recommends a starter model, shows estimated memory
fit, and reports measured performance with an answer excerpt. Windows completed a real Ollama
run. The Mac package passed launch and hardware checks on Apple Silicon CI. Physical Mac inference
and an unassisted first-time walkthrough are still open.

## 1. Make the beta portfolio-ready

- Keep the first action visible. The core path is **Set up → Choose a model → Run quick test →
  Understand the result**. Keep the actual answer and timing explanation visible, with raw trial
  details and exports available when needed.
- Run the published packages with an empty Ollama library on Windows and a physical Apple Silicon
  Mac. Give a new user one task without coaching. Can they install, pick a model, run it, reopen a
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

## 2. Add a handoff from Results to the editor

Start with **Continue in VS Code** and its **Chat** role. Add **Use this model in VS Code** beside
the saved result. It should show the exact installed tag, the local Ollama address, the context
tested, and a **Copy setup** button. Let the user paste and review the config. The browser dashboard
stays separate from the editor while both talk to the same local Ollama runtime.

Acceptance is one real end-to-end Windows session. From a saved run, open the handoff, configure
Continue, and get a response in VS Code from the same installed model. Verify that the setup needs
a loopback address and works without cloud fallback. Keep tool execution, file edits, IDE settings,
and account credentials outside the first handoff. [Continue's Ollama guide](https://docs.continue.dev/guides/ollama-guide)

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
