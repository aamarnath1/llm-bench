# LLM Bench

**How fast does an AI model run on your computer?** LLM Bench gives it a short writing task and shows how quickly it responds.

**[Download for Windows x64](https://github.com/aamarnath1/llm-bench/releases/download/v0.1.0-beta.3/llm-bench-windows-x64.zip)** · **[Download for Apple Silicon](https://github.com/aamarnath1/llm-bench/releases/download/v0.1.0-beta.3/llm-bench-macos-arm64.zip)** · [Release notes](https://github.com/aamarnath1/llm-bench/releases/tag/v0.1.0-beta.3)

These downloads are beta.3. The [V2 preview](V2-PLAN.md) adds guided setup, Mac hardware estimates, and a clearer quick-test result.

## Try it in three steps

1. **Start Ollama.** Already have it? Open it. Otherwise, [download and install Ollama](https://ollama.com/download).
2. **Open LLM Bench.** Unzip the download and double-click **LLM Bench** (`.exe` on Windows, `.app` on Mac). The dashboard opens in your browser. Windows may warn about the unsigned launcher. On Mac, the preview requires an Apple M-series chip and may prompt you to approve it in [Privacy & Security](https://support.apple.com/en-us/102445).
3. **Run a test.** Pick one of your models or click **Download starter model** (about 398 MB). Then click **Run benchmark**.

## What you’ll see

- **First visible text** tells you how long you waited for the answer to start.
- **Generation speed** tells you how quickly the model generated tokens, which are pieces of text.
- **Where it ran** shows whether Ollama reported using your CPU, graphics card, or both.

```mermaid
flowchart TD
    A["LLM Bench"] -->|Sends a writing task| B["Ollama runs the model on your PC"]
    B -->|Returns text and timings| C["LLM Bench shows results and saves a report on your PC"]
```

Open **Run history** to compare results or download a report to share. **Find a model to download** helps you browse by task. Hardware-based memory estimates are currently available on Windows.

## Help improve the beta

[Report a problem, share a hardware result, or suggest a change](https://github.com/aamarnath1/llm-bench/issues/new/choose). [Want to test on a different PC? Follow the beta checklist.](WINDOWS-BETA.md)

[Mac source preview and benchmark details](BENCHMARK-GUIDE.md)
