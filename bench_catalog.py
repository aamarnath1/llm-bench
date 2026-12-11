"""Curated Ollama model options and transparent memory guidance."""

from bench_hardware import read_hardware
from bench_presets import PRESETS, SHORT


GIB = 1024 ** 3
CHECKED = "2026-12-07"
STARTER = "qwen2.5:0.5b-instruct"
FAMILY_PULLS = {
    "qwen2.5": "49.1M", "llama3.2": "89.2M", "gemma3": "42.5M", "gemma4": "30.7M",
    "qwen2.5-coder": "24.9M", "gpt-oss": "16.3M", "qwen3.5": "28.8M",
    "qwen3-coder": "11.7M", "qwen3.8": "8.6M", "qwen4": "620K",
}
MODEL_MINIMUM_OLLAMA_VERSIONS = {"qwen4:35b-a3b-q4_K_M": (0, 40, 21)}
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
    "qwen3.5:0.8b-mtp-q8_0": (
        "Qwen3.5 0.8B", "Images and text",
        1_322_069_277, "de63045f2975", "Qwen/Qwen3.5-0.8B",
    ),
    "qwen3.5:4b-q4_K_M": (
        "Qwen3.5 4B", "General text", 3_324_173_934, "d8b0f5e9760c", "Qwen/Qwen3.5-4B",
    ),
    "qwen2.5-coder:7b-instruct-q4_K_M": (
        "Qwen2.5 Coder 7B Instruct", "Code", 4_683_087_561, "dae161e27b0e",
        "Qwen/Qwen2.5-Coder-7B-Instruct",
    ),
    "qwen3.5:9b-q4_K_M": (
        "Qwen3.5 9B", "General text", 6_550_825_550, "56671c2ab938", "Qwen/Qwen3.5-9B",
    ),
    "gemma4:12b-it-q4_K_M": (
        "Gemma 4 12B (Q4)", "Images and text", 8_021_618_941, "6114515d63c1",
        "google/gemma-4-12B-it",
    ),
    "gemma4:12b-it-q8_0": (
        "Gemma 4 12B (Q8)", "Images and text", 12_844_772_074, "41c402fdddc2",
        "google/gemma-4-12B-it",
    ),
    "gpt-oss:20b": (
        "GPT-OSS 20B", "Reasoning", 13_793_441_566, "f38aa0c53da5", "openai/gpt-oss-20b",
    ),
    "qwen3.8:27b-q4_K_M": (
        "Qwen3.8 27B", "Code", 17_741_872_132, "25b843619e94", "Qwen/Qwen3.8-27B",
    ),
    "qwen3-coder:30b-a3b-q4_K_M": (
        "Qwen3 Coder 30B A3B", "Code", 18_556_700_761, "06c1097efce0",
        "Qwen/Qwen3-Coder-30B-A3B-Instruct",
    ),
    "qwen4:35b-a3b-q4_K_M": (
        "Qwen 4 35B A3B", "Code", 36_981_025_364, "2590105c1e3f", "Qwen/Qwen4-35B-A3B",
    ),
    "gpt-oss:120b": (
        "GPT-OSS 120B", "Reasoning", 65_369_819_583, "714d86958b6e", "openai/gpt-oss-120b",
    ),
}


def _fit_details(size: int, hardware: dict) -> tuple[str, int, int | None, str]:
    """Compare an estimated workload to one memory pool at a time."""
    estimate = size + max(GIB, (size + 3) // 4)
    if hardware.get("memory_kind") == "unified":
        total = hardware.get("ram_total_bytes")
        if total is None:
            return "Fit unknown", estimate, None, "Installed unified memory was not reported."
        if estimate > total:
            return ("Probably too large", estimate, total,
                    "The estimate exceeds installed unified memory shared by the CPU and GPU.")
        budget = max(0, total - max(2 * GIB, total // 4))
        if estimate <= budget:
            return ("Good starting point", estimate, budget,
                    "The estimate leaves room for macOS in the unified memory pool. "
                    "Available memory and placement are unverified.")
        return ("May run slowly", estimate, budget,
                "The estimate fits installed unified memory but leaves little room for macOS. "
                "Close other apps before trying.")

    adapters = hardware.get("adapters")
    known_gpu = max((item["dedicated_bytes"] for item in adapters or []), default=0)
    if known_gpu >= estimate:
        return ("Good starting point", estimate, known_gpu,
                "One GPU reports enough dedicated capacity. "
                "Free VRAM and placement are unverified.")
    available = hardware.get("ram_available_bytes")
    installed = hardware.get("ram_total_bytes")
    budget = max(0, installed - max(4 * GIB, installed // 10)) if installed is not None else available
    if budget is not None and budget >= estimate:
        source = "Installed RAM with OS headroom" if installed is not None else "Available system RAM"
        return ("May run slowly", estimate, budget,
                f"{source} covers the estimate for a run that may use the CPU. "
                "Free memory and offload settings affect whether it runs now."
                + (" System RAM available right now is below the estimate."
                   if installed is not None and available is not None and available < estimate else ""))
    if budget is None or adapters is None:
        return ("Fit unknown", estimate, None,
                "Available system RAM or GPU capacity could not be verified.")
    return ("Probably too large", estimate, max(budget, known_gpu),
            "The estimate exceeds the system RAM budget and the dedicated capacity of any one GPU. "
            "A smaller quantization or mixed CPU/GPU placement may still work.")


def model_fit(size: int, hardware: dict) -> tuple[str, int]:
    """Return the user-facing fit label and estimated inference requirement."""
    fit, estimate, _, _ = _fit_details(size, hardware)
    return fit, estimate


def model_guide() -> dict:
    """Return inventory and a fixed, unranked catalog without a network request."""
    hardware = read_hardware()
    rows = []
    for tag, (name, task, size, digest_prefix, publisher_repo) in MODELS.items():
        fit, estimate, budget, reason = _fit_details(size, hardware)
        minimum = MODEL_MINIMUM_OLLAMA_VERSIONS.get(tag, ())
        rows.append({"tag": tag, "name": name, "task": task, "download_bytes": size,
                     "screening_bytes": estimate, "fit": fit, "fit_reason": reason,
                     "budget_bytes": budget, "checked_digest": digest_prefix,
                     "minimum_ollama_version": ".".join(map(str, minimum)) or None,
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
