# Beta 12 testing notes

Windows x64 RC3 · 23 December 2026 · Application revision `1e55d5c`

## Try two models on the same task

In **Model quality**, pick Ollama, choose **Quick check**, open **Compare models or change
settings** and select a second model. After the test, open an answer and check what the
model missed. Choose **Download report** for the table with scores, timing and GPU memory.

Here is one run on Windows 11 with an RTX 5070 Ti and Ollama 0.40.21. Each model attempted
the same five synthetic tasks once. Thinking was requested off, the judge was off and
there were no runtime errors. Tool requests used simulated responses.

| Model | Score | Fully correct | Median generation | Model on GPU |
| --- | ---: | ---: | ---: | ---: |
| Qwen2.5 0.5B Instruct | 31/100 | 1 of 5 | 593.6 tokens/s | 0.5 GB |
| Qwen3.5 9B | 81/100 | 4 of 5 | 113.3 tokens/s | 5.7 GB |

The smaller model wrote more tokens per second but missed more instructions. For a task
like extracting a receipt, check whether it captured the right fields. For chat, also
time the wait for visible words. Token sizes vary between model families.

**Why 31 if only one answer passed fully?** The four task groups earned 0%, 100%, 0%
and 25%. Each group counts equally. Their mean is 31.25%, displayed as 31/100.
The same starter scored 13/100 in an earlier RC2 check. A single short run cannot
establish a stable ranking or explain why results changed. Repeat close comparisons,
hold settings constant and test examples from your own work.

Read the [scoring rules](../BENCHMARK-GUIDE.md#checks) and
[report definitions](../BENCHMARK-GUIDE.md#reading-the-report). For IFEval, the headline
is the fraction of prompts meeting every strict instruction. Keep those results separate
from synthetic task scores.

## Which memory number should I use?

| Where | What the figure means |
| --- | --- |
| Models | Estimated planning budget for short text at 2,048 context tokens. |
| Speed test | Median loaded model size reported by Ollama after completed measured replies, in GiB. |
| Quality report, VRAM GB | Largest sampled model allocation on the GPU, in decimal GB. |
| Quality report, GPU used MiB | Largest sampled total used across local NVIDIA GPUs, including other applications. |

One GiB is about 1.074 GB. Process RAM and peaks during generation can exceed sampled
model sizes. Missing measurements are unknown. In a CPU-only recovery test the starter
had a 1.37 GiB budget and a 0.42 GiB loaded reading, all outside the GPU. Different
contexts and image inputs can change the memory needed.

## Hardware and release limits

- Windows x64 was tested with CPU-only inference and an NVIDIA graphics card.
  AMD and Intel GPU behavior still needs device testing. Free VRAM can be lower than
  the capacity shown. Mixed placement may slow generation.
- RC2 and RC3 started under a fresh standard Windows account. RC3 downloaded a starter
  through portable Ollama, completed five visible replies and reopened saved History.
  The Windows package is unsigned. The clean operating system, installer and browser
  download warning checks remain open.
- Apple Silicon uses shared memory. The catalog reserves the larger of 2 GiB and 25%
  for macOS and other apps. The candidate still needs a native build and device test.
- The dashboard uses a light theme under either system preference. Server features vary.
  A local server can forward prompts to an outside service. Check your server settings
  and review reports before sharing.

## Catalog evidence

The 26 entries below were checked on 23 December 2026. Each Ollama registry manifest
matched the catalog digest prefix and exact byte count for the config plus all layers.
The config blob was verified against its digest before reading the quantization field.
Publisher repository IDs were checked using Hugging Face metadata. The links point to
the package and publisher revision. This verifies metadata, not performance or licensing
for a particular use.

Browse by task, then check estimated fit and package size. The order uses these hardware
and size rules without a third-party leaderboard. The selection is curated and incomplete.
The starter is for a quick setup check. A model can have several uses beyond the one
shown. Check the publisher card for capabilities and terms.

The package tag and the config's parameter label sometimes differ. For example,
CodeGemma 7B reports 9B in the config and Qwen 4 35B A3B reports 56.4B. Treat those
labels as metadata from separate sources. Budgets use the package byte count plus the
larger of 1 GiB and 25% of that count. Use the manifest prefix to identify the build.

| Ollama package | Publisher | Manifest | Quantization | Package GB | Budget GiB |
| --- | --- | --- | --- | ---: | ---: |
| [`qwen2.5:0.5b-instruct`](https://ollama.com/library/qwen2.5:0.5b-instruct) | [Qwen](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct/tree/7ae557604adf67be50417f59c2c2f167def9a775) | `a8b0c5157701` | `Q4_K_M` | 0.398 | 1.37 |
| [`codegemma:7b`](https://ollama.com/library/codegemma:7b) | [google](https://huggingface.co/google/codegemma-7b-it/tree/078cdc51070553d1636d645c9a238f3b0914459a) | `0c96700aaada` | `Q4_0` | 5.012 | 5.83 |
| [`devstral-small-2:24b`](https://ollama.com/library/devstral-small-2:24b) | [mistralai](https://huggingface.co/mistralai/Devstral-Small-2-24B-Instruct-2512/tree/d9ff3a2e073c5593f4d4fef4513eb067e862839f) | `24277f07f62d` | `Q4_K_M` | 15.177 | 17.67 |
| [`deepseek-r1:1.5b`](https://ollama.com/library/deepseek-r1:1.5b) | [deepseek-ai](https://huggingface.co/deepseek-ai/DeepSeek-R1-Distill-Qwen-1.5B/tree/ad9f0ae0864d7fbcd1cd905e3c6c5b069cc8b562) | `e0979632db5a` | `Q4_K_M` | 1.117 | 2.04 |
| [`deepseek-r1:8b`](https://ollama.com/library/deepseek-r1:8b) | [deepseek-ai](https://huggingface.co/deepseek-ai/DeepSeek-R1-0528-Qwen3-8B/tree/6e8885a6ff5c1dc5201574c8fd700323f23c25fa) | `6995872bfe4c` | `Q4_K_M` | 5.225 | 6.08 |
| [`phi4-mini:3.8b`](https://ollama.com/library/phi4-mini:3.8b) | [microsoft](https://huggingface.co/microsoft/Phi-4-mini-instruct/tree/cfbefacb99257ffa30c83adab238a50856ac3083) | `78fad5d182a7` | `Q4_K_M` | 2.492 | 3.32 |
| [`granite4:3b`](https://ollama.com/library/granite4:3b) | [ibm-granite](https://huggingface.co/ibm-granite/granite-4.0-micro/tree/56111ae135df9c53a78c99028e7bc24035a9e979) | `89962fcc7523` | `Q4_K_M` | 2.100 | 2.96 |
| [`ministral-3:3b`](https://ollama.com/library/ministral-3:3b) | [mistralai](https://huggingface.co/mistralai/Ministral-3-3B-Instruct-2512/tree/d07744a1b69c36ce86636d90ac03c7ca710d40d4) | `f04aa1c738f6` | `Q4_K_M` | 2.954 | 3.75 |
| [`mistral-small3.2:24b`](https://ollama.com/library/mistral-small3.2:24b) | [mistralai](https://huggingface.co/mistralai/Mistral-Small-3.2-24B-Instruct-2506/tree/95a6d26c4bfb886c58daf9d3f7332c857cb27b43) | `5a408ab55df5` | `Q4_K_M` | 15.177 | 17.67 |
| [`gemma4:e2b`](https://ollama.com/library/gemma4:e2b) | [google](https://huggingface.co/google/gemma-4-E2B-it/tree/4adf15748de9e1a0097b6274cee9c15836c41c37) | `b37049369adf` | `Q4_K_M` | 4.587 | 5.34 |
| [`llama3.1:8b`](https://ollama.com/library/llama3.1:8b) | [meta-llama](https://huggingface.co/meta-llama/Llama-3.1-8B-Instruct/tree/0e9e39f249a16976918f6564b8830bc894c89659) | `46e0c10c039e` | `Q4_K_M` | 4.921 | 5.73 |
| [`nemotron-3-nano:4b`](https://ollama.com/library/nemotron-3-nano:4b) | [nvidia](https://huggingface.co/nvidia/NVIDIA-Nemotron-3-Nano-4B-BF16/tree/dfaf35de3e30f1867dd8dbc38a7fc9fb52d3914f) | `d94b6dfae26d` | `Q4_K_M` | 2.838 | 3.64 |
| [`olmo-3:7b`](https://ollama.com/library/olmo-3:7b) | [allenai](https://huggingface.co/allenai/Olmo-3-7B-Think/tree/d97e442d7cc678210054dbcc9b440894d62c89a4) | `b8d4c92ac9c1` | `Q4_K_M` | 4.472 | 5.21 |
| [`llama3.2:3b-instruct-q4_K_M`](https://ollama.com/library/llama3.2:3b-instruct-q4_K_M) | [meta-llama](https://huggingface.co/meta-llama/Llama-3.2-3B-Instruct/tree/0cb88a4f764b7a12671c53f0838cd831a0843b95) | `a80c4f17acd5` | `Q4_K_M` | 2.019 | 2.88 |
| [`gemma3:4b-it-q4_K_M`](https://ollama.com/library/gemma3:4b-it-q4_K_M) | [google](https://huggingface.co/google/gemma-3-4b-it/tree/093f9f388b31de276ce2de164bdc2081324b9767) | `68ceab7e468a` | `Q4_K_M` | 3.350 | 4.12 |
| [`qwen3.5:0.8b-mtp-q8_0`](https://ollama.com/library/qwen3.5:0.8b-mtp-q8_0) | [Qwen](https://huggingface.co/Qwen/Qwen3.5-0.8B/tree/2fc06364715b967f1860aea9cf38778875588b17) | `de63045f2975` | `Q8_0` | 1.322 | 2.23 |
| [`qwen3.5:4b-q4_K_M`](https://ollama.com/library/qwen3.5:4b-q4_K_M) | [Qwen](https://huggingface.co/Qwen/Qwen3.5-4B/tree/851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a) | `d8b0f5e9760c` | `Q4_K_M` | 3.324 | 4.10 |
| [`qwen2.5-coder:7b-instruct-q4_K_M`](https://ollama.com/library/qwen2.5-coder:7b-instruct-q4_K_M) | [Qwen](https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct/tree/c03e6d358207e414f1eca0bb1891e29f1db0e242) | `dae161e27b0e` | `Q4_K_M` | 4.683 | 5.45 |
| [`qwen3.5:9b-q4_K_M`](https://ollama.com/library/qwen3.5:9b-q4_K_M) | [Qwen](https://huggingface.co/Qwen/Qwen3.5-9B/tree/c202236235762e1c871ad0ccb60c8ee5ba337b9a) | `56671c2ab938` | `Q4_K_M` | 6.551 | 7.63 |
| [`gemma4:12b-it-q4_K_M`](https://ollama.com/library/gemma4:12b-it-q4_K_M) | [google](https://huggingface.co/google/gemma-4-12B-it/tree/43c9d014b231474fa7212dbb48a762566c2b255d) | `6114515d63c1` | `Q4_K_M` | 8.022 | 9.34 |
| [`gemma4:12b-it-q8_0`](https://ollama.com/library/gemma4:12b-it-q8_0) | [google](https://huggingface.co/google/gemma-4-12B-it/tree/43c9d014b231474fa7212dbb48a762566c2b255d) | `41c402fdddc2` | `Q8_0` | 12.845 | 14.95 |
| [`gpt-oss:20b`](https://ollama.com/library/gpt-oss:20b) | [openai](https://huggingface.co/openai/gpt-oss-20b/tree/6cee5e81ee83917806bbde320786a8fb61efebee) | `f38aa0c53da5` | `MXFP4` | 13.793 | 16.06 |
| [`qwen3.8:27b-q4_K_M`](https://ollama.com/library/qwen3.8:27b-q4_K_M) | [Qwen](https://huggingface.co/Qwen/Qwen3.8-27B/tree/37561816e66b5b9153b1b64c10968c18c1e6f4a0) | `25b843619e94` | `Q4_K_M` | 17.742 | 20.65 |
| [`qwen3-coder:30b-a3b-q4_K_M`](https://ollama.com/library/qwen3-coder:30b-a3b-q4_K_M) | [Qwen](https://huggingface.co/Qwen/Qwen3-Coder-30B-A3B-Instruct/tree/b2cff646eb4bb1d68355c01b18ae02e7cf42d120) | `06c1097efce0` | `Q4_K_M` | 18.557 | 21.60 |
| [`qwen4:35b-a3b-q4_K_M`](https://ollama.com/library/qwen4:35b-a3b-q4_K_M) | [Qwen](https://huggingface.co/Qwen/Qwen4-35B-A3B/tree/c93e56b88723044caa5fb44d752795e41f7a0cc8) | `2590105c1e3f` | `Q4_K_M` | 36.981 | 43.05 |
| [`gpt-oss:120b`](https://ollama.com/library/gpt-oss:120b) | [openai](https://huggingface.co/openai/gpt-oss-120b/tree/b5c939de8f754692c1647ca79fbf85e8c1e70f8a) | `714d86958b6e` | `MXFP4` | 65.370 | 76.10 |
