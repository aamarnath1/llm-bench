# Security

[Report a vulnerability privately on GitHub](https://github.com/aamarnath1/llm-bench/security/advisories/new).
Include the app version, platform, and affected feature. Remove model outputs, file paths, and
credentials from anything you share.

LLM Bench listens on `127.0.0.1` and uses a local Ollama server. It stores benchmark reports on
your computer. Treat the dashboard, report folder, and Ollama runtime as part of your local
user account. Downloaded models and tools such as Continue have their own trust and data settings.
The Continue handoff gives you text to review and paste. It does not change your editor,
credentials, or tools.

Release ZIPs include SHA-256 files to verify download integrity. The Windows beta is unsigned
and the Mac beta uses ad hoc signing. Check the release notes for the build and platform
verification.
