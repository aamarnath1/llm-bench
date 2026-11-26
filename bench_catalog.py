"""Curated Ollama model options and transparent memory guidance."""

from bench_hardware import read_hardware
from bench_presets import PRESETS, SHORT


GIB = 1024 ** 3
CHECKED = "2026-11-26"
STARTER = "qwen2.5:0.5b-instruct"
FAMILY_PULLS = {
    "qwen2.5": "47.2M", "llama3.2": "88.5M", "gemma3": "42.2M",
    "qwen2.5-coder": "24.3M", "gpt-oss": "16M", "qwen3.5": "27.5M",
}
# Download sizes sum the config and layer bytes from the referenced registry manifest.
MODELS = {
    STARTER: (
        "Qwen2.5 0.5B Instruct", "Quick setup test", 397_821_319, "a8b0c5157701",
        "Qwen/Qwen2.5-0.5B-Instruct",
    ),
    "llama3.2:3b-instruct-q4_K_M": (
        "Llama 3.2 3B Instruct", "General text", 2_019_393_189, "a80c4f17acd5",
        "meta-llama/Llama-3.2-3B-Instruct",
    ),
    "gemma3:4b-it-q4_K_M": (
        "Gemma 3 4B Instruct", "Images and text",
        3_350_272_403, "68ceab7e468a", "google/gemma-3-4b-it",
    ),
    "qwen3.5:0.8b": (
        "Qwen3.5 0.8B", "Images and text",
        1_322_069_277, "de63045f2975", "Qwen/Qwen3.5-0.8B",
    ),
    "qwen2.5-coder:7b-instruct-q4_K_M": (
        "Qwen2.5 Coder 7B Instruct", "Code", 4_683_087_561, "dae161e27b0e",
        "Qwen/Qwen2.5-Coder-7B-Instruct",
    ),
    "gpt-oss:20b": (
        "GPT-OSS 20B", "Reasoning", 13_793_441_566, "f38aa0c53da5", "openai/gpt-oss-20b",
    ),
}


def model_fit(size: int, hardware: dict) -> tuple[str, int]:
    """Classify a screening estimate without assuming a runtime placement."""
    estimate = size + max(GIB, (size + 3) // 4)
    adapters = hardware["adapters"]
    known_gpu = max((item["dedicated_bytes"] for item in adapters or []), default=0)
    if known_gpu >= estimate:
        return "GPU capacity candidate", estimate
    available = hardware["ram_available_bytes"]
    if available is None:
        return "Fit unverified", estimate
    if available >= estimate:
        return "Check placement with a run", estimate
    if adapters is None:
        return "Fit unverified", estimate
    return "Limited memory headroom", estimate


def model_guide() -> dict:
    """Return inventory and a fixed, unranked catalog without a network request."""
    hardware = read_hardware()
    rows = []
    for tag, (name, task, size, digest_prefix, publisher_repo) in MODELS.items():
        fit, estimate = model_fit(size, hardware)
        rows.append({"tag": tag, "name": name, "task": task, "download_bytes": size,
                     "screening_bytes": estimate, "fit": fit, "checked_digest": digest_prefix,
                     "source": f"https://ollama.com/library/{tag}",
                     "family_pulls": FAMILY_PULLS[tag.split(":")[0]],
                     "publisher_card": f"https://huggingface.co/{publisher_repo}"})
    return {"hardware": hardware, "models": rows, "checked": CHECKED,
            "context": PRESETS[SHORT]["options"]["num_ctx"]}


def catalog_matches(installed: list[dict]) -> dict[str, str]:
    """Find matching installed tags or aliases of the catalog's verified manifests."""
    by_name = {row["name"] for row in installed}
    matches = {}
    for tag, (_, _, _, digest_prefix, _) in MODELS.items():
        if tag in by_name:
            matches[tag] = tag
            continue
        for row in installed:
            if row["digest"].removeprefix("sha256:").startswith(digest_prefix):
                matches[tag] = row["name"]
                break
    return matches
