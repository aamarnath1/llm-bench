# Security

[Report a vulnerability privately on GitHub](https://github.com/aamarnath1/llm-bench/security/advisories/new).
Include the app version, platform, and affected feature. Remove model outputs, file paths, and
credentials from anything you share.

LLM Bench listens on `127.0.0.1` and uses a local Ollama server. It stores benchmark reports on
your computer. On beta.9 and later, open the dashboard from the launcher to start an
authenticated session. After a restart, open it from the launcher again. Treat the report
folder and Ollama runtime as part of your local user account. Downloaded models and tools
such as Continue have their own trust and data settings.
The Continue handoff gives you text to review and paste. It does not change your editor,
credentials, or tools.

Use the latest stable Ollama from its official installer. Catalog downloads require Ollama
0.35.0 or newer because earlier versions lack a model-download security fix.
[CERT Polska advisory](https://cert.pl/en/posts/2026/10/CVE-2026-103663/)

Release ZIPs include SHA-256 files to verify download integrity. The Windows beta is unsigned
and the Mac beta uses ad hoc signing. Check the release notes for the build and platform
verification.
