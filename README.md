# LLM Bench

See how quickly a local AI model answers on your computer and whether it follows instructions.

## Download Beta 13

**[Windows x64][win]** · **[Mac with Apple Silicon][mac]** · [Release notes and checksums][release]

Extract the whole ZIP. Open **LLM Bench** and leave the launcher running while you use the
browser dashboard. Windows may warn about the unsigned app. The Mac app is not notarized.
[Mac opening instructions](https://support.apple.com/en-us/102445)

## Already running a model?

Open **Speed test**, choose your server and model, then run a short test.
Open **Model quality** to inspect individual answers. Compare runs in **Results**.

## Starting from scratch?

1. **Choose one app to run the model.** Install and open [Ollama](https://ollama.com/download)
   for guided downloads. Prefer [LM Studio](https://lmstudio.ai/download)? Download and
   load a chat model there, then start the server in Developer.
2. **Choose a model.** With Ollama, return to **Overview**, click **Check connection** and
   download the starter (about 398 MB). With LM Studio, select it in **Speed test**.
3. **Test it.** Run a speed test, then check whether the answers are useful.
   To use the model in your editor, choose **Get agent setup prompt** after an
   Ollama test and paste the prompt into your editor’s AI chat.

No model is bundled. Explore **Learn** before installing anything.
Memory estimates help you choose what to try. Only a completed run measures your computer.

[Setup and troubleshooting](docs/getting-started.md) · [Benchmark guide](docs/BENCHMARK-GUIDE.md)
· [Roadmap](docs/ROADMAP.md) · [Security](SECURITY.md) · [Give feedback][issues]

[issues]: https://github.com/aamarnath1/llm-bench/issues/new/choose
[win]: https://github.com/aamarnath1/llm-bench/releases/download/v0.1.0-beta.13/llm-bench-windows-x64.zip
[mac]: https://github.com/aamarnath1/llm-bench/releases/download/v0.1.0-beta.13/llm-bench-macos-arm64.zip
[release]: https://github.com/aamarnath1/llm-bench/releases/tag/v0.1.0-beta.13
