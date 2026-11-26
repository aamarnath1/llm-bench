# LLM Bench

**How fast does an AI model run on your computer?** LLM Bench gives it a short writing task and shows how quickly it responds.

**[Download for Windows x64](https://github.com/aamarnath1/llm-bench/releases/download/v0.1.0-beta.2/llm-bench-windows-x64.zip)** · [Mac source preview](BENCHMARK-GUIDE.md#macos-source-preview) · [Release notes](https://github.com/aamarnath1/llm-bench/releases/tag/v0.1.0-beta.2)

## Try it in three steps

1. **Start Ollama.** Already have it? Open it. Otherwise, [download and install Ollama](https://ollama.com/download).
2. **Open LLM Bench.** Extract the ZIP and double-click `LLM Bench.exe`. The dashboard opens in your browser. The beta launcher is unsigned, so Windows may show a warning.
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

Open **Run history** to compare results or download a report to share. If you’re choosing a model, **Find a model to download** estimates what may fit in your computer’s memory.

## Help improve the beta

[Report a problem, share a hardware result, or suggest a change](https://github.com/aamarnath1/llm-bench/issues/new/choose). [Want to test on a different PC? Follow the beta checklist.](WINDOWS-BETA.md)

[Mac source preview and benchmark details](BENCHMARK-GUIDE.md)
