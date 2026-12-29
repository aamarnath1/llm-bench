# Using LLM Bench

## If you get stuck

- **The browser tab stopped working.** Keep the launcher open. If you closed it, start
  LLM Bench again and use the new tab. Check Results before repeating a speed test.
- **The model list is empty.** Ollama runs models. Installing it and downloading a model
  are separate steps. Return to Overview for the starter. For another server, load a
  chat model in that app and choose the same server in LLM Bench.
- **The download failed.** Check disk space and internet access. If prompted, update
  Ollama, reopen it and check the connection before retrying.
- **The score is low.** Check for runtime errors first. If all five tasks ran, open a
  missed answer. A small model can reply quickly and still skip an instruction.
- **The model ran out of memory.** Close other heavy apps or try a smaller model.
  The download size tells you about disk space. A model also needs working memory.

## Update on Windows

Close the previous launcher after active tests finish. Download the Windows x64 ZIP from
the release page. If a checksum is provided, compare it with the output of
`Get-FileHash .\llm-bench-windows-x64.zip -Algorithm SHA256` in PowerShell.
Extract the **entire** ZIP into a new folder. Keep the old folder until you have opened
the new executable and checked Results. Default Windows reports stay under
`%LOCALAPPDATA%\LLM Bench\results`. If you used `--out`, use that same path again.
Keep your existing runtime and models. To roll back, close the new launcher and reopen
the old one. A browser tab from a previous launch needs a new launcher session.

## Choosing a model in Beta 13

**Which model should I use?** In Models, pick your task to see up to three starting
options. **Try what I have** favors installed models and your latest matching comparison.
Switch to **Shortest measured wait** or **Smallest download** to change the priority.
Open a test directly from an installed model’s card. Review the setup before you run it.
Use **Show all matching models** for the full list. If the memory estimate is
unknown or too large, check the warning before downloading. Choose the coding task to see
a small offline comparison from the [OpenEvals leaderboard](https://huggingface.co/spaces/OpenEvals/local-llm-leaderboard).
Those results describe different files and never affect your local scores.
Local results refresh automatically. **Benchmark sources and automatic updates** lets
you check Hugging Face once or enable daily checks. This is off by default.

In **Models**, select **Compare** on two cards and review the test before starting.
A missing model needs a separate download click. Choose full passes, first output
or loaded size to decide the winner. For long documents, start with the 8K check.
The 2K speed test measures short replies. Larger checks use more memory.

**Want more depth?** Use **Show all speed tests** for longer inputs, images or startup
timing. In Model quality, try Intermediate for 24 tasks or **Show all test sets** for
longer trials. Check the number of attempts before starting.

Already use LM Studio? Start its local server, open **Speed test** and choose
**LM Studio (1234)** under **Local server**. Select **Find LM Studio models**. [Start the LM Studio server](https://lmstudio.ai/docs/developer/rest/quickstart).

Open **Model quality**, choose Ollama, LM Studio, Basalt or llama.cpp, then pick
up to three models from that server. Use **Compare models or change settings** to
add the second and third models. In **Results**, open **Quality reports** to compare
compatible saved Ollama runs. Check which questions all models finished before comparing
scores. For LM Studio, use a chat model available on both
the native model list and the local OpenAI-compatible chat endpoint. Tool tasks use
canned data only. Models need tool calling support to pass them. Non-Ollama quality
checks score answers only. Use Speed test for response times. Start with the
five-task quick check from the bundled synthetic pack, or choose **IFEval** for the
published instruction-following benchmark. **Import a llama-bench hardware test** reads native
llama-bench JSON reports for hardware throughput comparisons.

Under **Speed test**, choose Basalt under **Local server** for one timed reply
or **Run five trials and save report**. The latter excludes one warm-up and records
first visible text and elapsed time for five prompts. Writing speed requires server
timing counters. Unavailable values are left blank or marked unavailable. Use Results
to compare equivalent settings. Download Markdown or JSON from the speed result.
Choose Basalt on 8080 or 18080, llama.cpp on 8080, Jan on 1337, or vLLM on 8000. For another port,
launch with `--compatible-port PORT` and choose custom. The server must provide
`GET /v1/models` and streaming `POST /v1/chat/completions` on loopback without a key.
Quality checks also need non-streaming chat completions. If a test is interrupted,
restart the server, refresh models, and repeat the test. Check the completed trial count
before comparing results. Use a local model. A server can forward requests elsewhere even when its address is local.
