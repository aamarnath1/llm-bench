# Security

[Report a vulnerability privately on GitHub](https://github.com/aamarnath1/llm-bench/security/advisories/new).
Include the app version, platform, and affected feature. Remove model outputs, file paths, and
credentials from anything you share.

LLM Bench listens on `127.0.0.1` and contacts the selected runtime on loopback.
Choose a local model and check whether your runtime forwards requests to another service. It stores benchmark reports on
your computer. On beta.9 and later, open the dashboard from the launcher to start an
authenticated session. After a restart, open it from the launcher again. Treat the report
folder and local runtime as part of your local user account. Downloaded models and tools
such as Continue have their own trust and data settings.
The Continue handoff gives you text to review and paste. It does not change your editor,
credentials, or tools.

The optional public benchmark refresh contacts Hugging Face for OpenEvals metadata and
results. Automatic checks are off by default. They send no model list, hardware, prompts
or answers. Use Models to turn off daily checks or request a single update.

Review files before sharing. Speed JSON can include hardware details, model identifiers,
configuration fingerprints, errors and an answer excerpt. Quality run files can include full
answers, mock tool calls and other loaded model names. Markdown can include model names,
task failures and excerpts in check details. Treat generated text as untrusted. Reports are
saved locally until you remove them. Copying a report to a cloud assistant shares its contents.

Use the latest stable Ollama from its official installer. Catalog downloads require Ollama
0.35.0 or newer because earlier versions lack a model-download security fix.
[CERT Polska advisory](https://cert.pl/en/posts/2026/10/CVE-2026-103663/)

Release ZIPs include SHA-256 files to verify download integrity. The Windows beta is unsigned
and the Mac beta uses ad hoc signing. Check the release notes for the build and platform
verification.
