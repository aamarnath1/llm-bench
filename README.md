# LLM Bench

**How fast does an AI model run on your computer?** LLM Bench gives it a short writing task and shows how quickly it responds.

**[Download for Windows x64](https://github.com/aamarnath1/llm-bench/releases/download/v0.1.0-beta.5/llm-bench-windows-x64.zip)** · **[Get the Apple Silicon build](https://github.com/aamarnath1/llm-bench/releases/tag/v0.1.0-beta.5)** · [Release notes](https://github.com/aamarnath1/llm-bench/releases/tag/v0.1.0-beta.5)

## Try it in three steps

1. **Open LLM Bench.** Unzip the download and double-click **LLM Bench** (`.exe` on Windows, `.app` on Mac). The dashboard opens in your browser. Windows may warn about the unsigned launcher. On Mac, the beta requires an Apple M-series chip and may prompt you to approve it in [Privacy & Security](https://support.apple.com/en-us/102445).
2. **Open Ollama.** If Ollama isn’t ready, choose **Set up Ollama** for the installer and a connection check.
3. **Run a test.** Pick one of your models or click **Download starter model** (about 398 MB). Then click **Run quick test**.

After the test, expand **Use this model in VS Code** to copy the setup for Continue in Chat mode.

## What you’ll see

- **Wait for the answer** tells you how long it took for the answer to start.
- **Writing speed** tells you how quickly the model generated tokens, which are pieces of text.
- **Where it ran** shows whether Ollama reported using your CPU, graphics card, or both.

```mermaid
flowchart TD
    A["LLM Bench"] -->|Sends a writing task| B["Ollama runs the model on your PC"]
    B -->|Returns text and timings| C["LLM Bench shows results and saves a report on your PC"]
```

Open **Run history** to compare results or download a report to share. **Find a model for this computer** lets you browse by task and see estimated memory fit on Windows and Apple Silicon.

## Help improve the beta

[Report a problem, share a hardware result, or suggest a change](https://github.com/aamarnath1/llm-bench/issues/new/choose). [Want to test on a different PC? Follow the beta checklist.](WINDOWS-BETA.md)

[Benchmark guide](BENCHMARK-GUIDE.md) · [Roadmap](ROADMAP.md) · [Security](SECURITY.md)
