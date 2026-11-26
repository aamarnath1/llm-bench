# Windows beta checklist

This check takes one starter download of about 398 MB and one **Short text test**. Each run
helps verify how LLM Bench reads a Windows PC, guides the download, and reports where the model
ran. Keep the same starter and preset if you test more than one PC.

## Check the first run

1. Save the ZIP and record its SHA-256 hash. In PowerShell, use
   `Get-FileHash .\llm-bench-windows-x64.zip`. Extract the ZIP before opening `LLM Bench.exe`.
   Record any Windows launch warning. If it prevents launch, report the exact message.
2. On a clean Windows PC, open the app before installing Ollama. Check that the app explains
   how to connect and disables **Run benchmark**. If Ollama is already installed, record that
   and continue with the existing installation.
3. Start [Ollama](https://ollama.com/download) and click **Refresh**. Confirm that **This PC**
   shows your CPU, installed adapters and available system RAM. Under **Find a model to
   download**, record what the starter card says about estimated memory and available RAM.
4. If the starter is absent, click **Download starter model**. With other models already
   installed, this button is under **Ollama setup**. Check that the starter appears in the
   model picker after download. If it was already installed, record that the download step
   was skipped. Choose `qwen2.5:0.5b-instruct` and **Short text test**. Close other inference
   jobs before pressing **Run benchmark**.
5. Record how many trials completed and the placement the app shows. If placement is
   unavailable or the run fails, record the message exactly. When the result is complete,
   download both reports, close the launcher, and reopen it. Check that the same result
   appears in **Run history**.
6. Verify the numbers from the JSON. Open PowerShell in the extracted folder, replace the
   example path with your downloaded JSON path, and run:

   ```powershell
   & '.\LLM Bench.exe' --replay 'C:\path\to\result.json'
   ```

   Record whether replay printed the same summary as the Markdown download.

## Test a model near your memory limit

If you already have a model that appears in the guide and whose estimate is close to your
available system RAM or dedicated GPU capacity, try it with **Short text test**. Skip this
step if you have no suitable installed model.

1. Refresh **This PC** just before the run. Record the model card's estimate and fit message,
   the available system RAM, and the dedicated GPU capacity shown by the app.
2. Record any revision notice on the card. If the installed and catalog revisions differ,
   include both IDs so the estimate and the measured result can be attributed correctly.
3. Report whether Ollama loaded the model, its observed CPU/GPU placement and context, and how
   many trials produced visible text. Include the report or the exact error. An unexpected
   placement is useful data, since the guide estimates memory before Ollama loads the model.

## Send back one result per PC

| Item | What to record |
| --- | --- |
| Package and Windows | ZIP SHA-256, Windows edition/version from `winver`, and any launch warning |
| Hardware | CPU, adapter names and driver versions, system RAM, and anything missing from **This PC** |
| Setup | Clean Windows or existing setup, Ollama version, and whether the starter was downloaded or already installed |
| Estimated fit | Starter card’s memory estimate and fit messages, plus the optional model near the memory limit |
| Observed result | Completed trials, reported CPU/GPU placement, any errors, and history/export/replay outcomes |

Include the JSON and Markdown if you’re comfortable sharing them. Review the files first.
Reports include device model names, local model tags, and run time. A launch or download failure
is useful feedback even without a report.

For coverage, collect evidence from clean Windows x64, AMD discrete graphics, Intel
shared-memory graphics, and a system running inference on CPU. One PC can cover more than one
check. A forced CPU run on a GPU-equipped PC verifies CPU reporting. A machine with no usable
GPU is needed to exercise the CPU-first hardware guide.
