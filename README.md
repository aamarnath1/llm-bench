# LLM Bench

**Find a local AI model that fits your computer, test it, and use it in your editor.** LLM Bench
helps you choose a model for your hardware, understand how it responds on your device, and take
the tested setup into your coding tool.

**[Download for Windows x64](https://github.com/aamarnath1/llm-bench/releases/download/v0.1.0-beta.11/llm-bench-windows-x64.zip)** � **[Download for Apple Silicon](https://github.com/aamarnath1/llm-bench/releases/download/v0.1.0-beta.11/llm-bench-macos-arm64.zip)** � [Beta.11 release notes](https://github.com/aamarnath1/llm-bench/releases/tag/v0.1.0-beta.11)

## Try it in three steps

1. **Open LLM Bench.** Unzip the download and double-click **LLM Bench** (`.exe` on Windows, `.app` on Mac). The dashboard opens in your browser. Windows may warn about the unsigned launcher. On Mac, the beta requires an Apple M-series chip and may prompt you to approve it in [Privacy & Security](https://support.apple.com/en-us/102445).
2. **Open Ollama.** If Ollama isn't ready, follow **Model setup**, then choose **Check connection**.
3. **Run a test.** Pick an installed model or click **Download starter model** (about 398 MB). Then click **Run my first test**. After the speed result, run five quality checks with the same model.

Start with **Learn** for a worked example of speed, memory and quality. **Agent prompts**
offers optional teaching prompts. Review any report before sharing it outside your computer.

After a successful Ollama test, choose **Get agent setup prompt** above the results.
Copy guidance for Continue, Hermes, Aider, Claude Code, GitHub Copilot in VS Code, Codex
or OpenCode. Cursor and Google Antigravity have compatibility checks only. These are
instructions for your assistant. LLM Bench does not configure or launch agents.
[Follow the Windows walkthrough](https://github.com/aamarnath1/llm-bench/blob/main/BENCHMARK-GUIDE.md#use-a-tested-model-in-continue).

## Update on Windows

Close the previous launcher after active tests finish. Download the Windows x64 ZIP from
the release page. If a checksum is provided, compare it with the output of
`Get-FileHash .\llm-bench-windows-x64.zip -Algorithm SHA256` in PowerShell.
Extract the **entire** ZIP into a new folder. Keep the old folder until you have opened
the new executable and checked History. Default Windows reports stay under
`%LOCALAPPDATA%\LLM Bench\results`. If you used `--out`, use that same path again.
Keep your existing runtime and models. To roll back, close the new launcher and reopen
the old one. A browser tab from a previous launch needs a new launcher session.

## Runtime support in this checkout

The download links above point to beta.11. The additional connector tests below require
a build from this branch.

Already use LM Studio? Start its local server, then open **Test with LM Studio (preview)** in LLM Bench to
run the short text preview. It uses the local server on port 1234. [Start the LM Studio server](https://lmstudio.ai/docs/developer/rest/quickstart).

Open **Model quality**, choose Ollama, LM Studio, Basalt or llama.cpp, then pick
one or two models from that server. For LM Studio, use a chat model available on both
the native model list and the local OpenAI-compatible chat endpoint. Tool tasks use
canned data only. Models need tool calling support to pass them. Non-Ollama quality
checks score answers only. Use Speed test for response times. Start with the
five-task quick check from the bundled synthetic pack, or choose **IFEval** for the
published instruction-following benchmark. **Machine benchmark** reads native
llama-bench JSON reports for hardware throughput comparisons.

Under **Speed test**, use **Basalt and other local servers** for one timed reply
or **Run five trials and save report**. The latter excludes one warm-up and records
first visible text and elapsed time for five prompts. Writing speed requires server
timing counters. Unavailable values are left blank or marked unavailable. Use History
to compare equivalent settings. Download Markdown or JSON from the speed result.
Choose Basalt on 8080 or 18080, llama.cpp on 8080, Jan on 1337, or vLLM on 8000. For another port,
launch with `--compatible-port PORT` and choose custom. The server must provide
`GET /v1/models` and streaming `POST /v1/chat/completions` on loopback without a key.
Quality checks also need non-streaming chat completions. If a test is interrupted,
restart the server, refresh models, and repeat the test. Check the completed trial count
before comparing results. Use a local model. A server can forward requests elsewhere even when its address is local.

## What you'll see

- **Wait for the answer** tells you how long it took for the answer to start.
- **Writing speed** tells you how quickly the model generated tokens, which are pieces of text.
- **Where it ran** shows whether Ollama reported using your CPU, graphics card, or both.

```mermaid
flowchart TD
    A["Find a model for your computer"] --> B["Run a quick test with Ollama"]
    B --> C["See the answer and timings"]
    C --> D["Try a real task in Continue or Aider"]
```

Open **History** to compare results or download a report to share. **Models** lets you browse by task and see estimated memory fit on Windows and Apple Silicon.

The result shows a task to try and the individual trial timings and test settings.

## What's next

- **Published tool-use suites** for comparable function-calling scores.
- **Larger-context checks** to help choose a model for longer documents and bigger codebases.
- **More runtime coverage.** Add scored tasks beyond Ollama and evaluate OpenCode setup.

[See the roadmap and validation status](https://github.com/aamarnath1/llm-bench/blob/main/ROADMAP.md).

## Help improve the beta

[Report a problem, share a hardware result, or suggest a change](https://github.com/aamarnath1/llm-bench/issues/new/choose). [Want to test on a different PC? Follow the beta checklist.](https://github.com/aamarnath1/llm-bench/blob/main/WINDOWS-BETA.md)

[Trying it with someone new to local AI? Use the six-person test guide.](https://github.com/aamarnath1/llm-bench/blob/main/UX-TEST-GUIDE.md)

[Benchmark guide](https://github.com/aamarnath1/llm-bench/blob/main/BENCHMARK-GUIDE.md) � [Roadmap](https://github.com/aamarnath1/llm-bench/blob/main/ROADMAP.md) � [Security](https://github.com/aamarnath1/llm-bench/blob/main/SECURITY.md)
