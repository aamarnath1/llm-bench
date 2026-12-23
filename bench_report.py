"""Recompute the local Ollama benchmark report from recorded observations."""

from statistics import median
from typing import Any

from bench_catalog import GIB, quick_estimate
from bench_presets import COLD, COMPATIBLE, DEEP, LM_STUDIO, PRESETS, SHORT, VISION

SCHEMA_VERSION = 1
NS_PER_SECOND = 1_000_000_000
FIELDS = (
    "total_duration", "load_duration", "prompt_eval_count", "prompt_eval_cached_count",
    "prompt_eval_duration", "eval_count", "eval_duration", "done_reason",
)
METRICS = {
    "decode_tps": "Decode tokens/s",
    "prefill_tps": "Uncached prompt tokens/s",
    "first_text_ms": "First visible text (ms)",
    "wall_ms": "Client elapsed (ms)",
}
STARTUP_METRICS = {
    "load_ms": "Ollama model load (ms)",
    "first_text_ms": "First visible text (ms)",
    "wall_ms": "Client elapsed (ms)",
}


def count(value: Any) -> int | None:
    """Return a nonnegative integer counter if the runtime provided one."""
    return value if type(value) is int and value >= 0 else None


def has_generation_counters(final: dict) -> bool:
    """Check that the final frame records a nonzero generation sample."""
    return bool(count(final.get("eval_count")) and count(final.get("eval_duration")))


def trial_metrics(trial: dict, minimum_decode_tokens: int) -> dict:
    """Calculate trial metrics without inferring missing counters or cache state."""
    metrics = dict.fromkeys(METRICS)
    if trial["status"] != "complete":
        return metrics

    final = trial["ollama"]
    output = count(final.get("eval_count"))
    decode_ns = count(final.get("eval_duration"))
    if output is not None and output >= minimum_decode_tokens and decode_ns:
        metrics["decode_tps"] = output * NS_PER_SECOND / decode_ns

    prompt = count(final.get("prompt_eval_count"))
    cached = count(final.get("prompt_eval_cached_count"))
    prefill_ns = count(final.get("prompt_eval_duration"))
    if prompt is not None and cached is not None and cached < prompt and prefill_ns:
        metrics["prefill_tps"] = (prompt - cached) * NS_PER_SECOND / prefill_ns
    native = trial.get("lm_studio") or trial.get("compatible", {})
    output = count(native.get("total_output_tokens"))
    speed = native.get("tokens_per_second")
    if output is not None and output >= minimum_decode_tokens and (
        type(speed) in (float, int) and 0 < speed < float("inf")
    ):
        metrics["decode_tps"] = speed

    client = trial["client"]
    for metric, field in (("first_text_ms", "first_text_ns"), ("wall_ms", "elapsed_ns")):
        value = count(client.get(field))
        if value is not None:
            metrics[metric] = value / 1_000_000
    return metrics


def placement(observation: dict) -> str:
    """Classify model residency from Ollama's reported loaded bytes."""
    size = count(observation.get("size"))
    gpu_bytes = count(observation.get("size_vram"))
    if not size or gpu_bytes is None or gpu_bytes > size:
        return "unknown"
    if gpu_bytes == 0:
        return "CPU"
    return "GPU" if gpu_bytes == size else "mixed"


def memory_reading(run: dict) -> str | None:
    """Explain observed Ollama residency without changing saved summary verification."""
    observations = [
        trial["residency"] for trial in run["trials"]
        if trial["phase"] == "measure" and trial["status"] == "complete"
        and placement(trial["residency"]) != "unknown"
    ]
    if not observations:
        return None
    total = median(row["size"] for row in observations)
    gpu = median(row["size_vram"] for row in observations)
    host = median(row["size"] - row["size_vram"] for row in observations)
    text = (
        f"Ollama reported {total / GIB:.2f} GiB of loaded model memory "
        f"({gpu / GIB:.2f} GiB on GPU, {host / GIB:.2f} GiB outside GPU). "
        f"Medians from {len(observations)} post-response readings. "
        "Process RAM and peak device use can be higher."
    )
    size = count(run["model"].get("package_bytes"))
    if size and run["preset"]["id"] == SHORT and all(
        row.get("context_length") == PRESETS[SHORT]["options"]["num_ctx"] for row in observations
    ):
        estimate = quick_estimate(size)
        text += f" Pre-run estimate: {estimate / GIB:.2f} GiB."
    return text


def summarize(run: dict) -> dict:
    """Rebuild sample counts and descriptive statistics from measured trials."""
    if run.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("Unsupported benchmark result schema")
    preset_id = run["preset"]["id"]
    if preset_id not in PRESETS:
        raise ValueError("Unsupported benchmark preset")
    minimum = run["preset"]["minimum_decode_tokens"]
    first_phase = "cold" if preset_id == COLD else "warmup"
    if preset_id == VISION:
        hashes = {trial.get("image_sha256") for trial in run["trials"]
                  if trial["status"] == "complete"}
        if len(hashes) > 1 or None in hashes:
            raise ValueError("Image trials disagree on the input image")
    for index, trial in enumerate(run["trials"]):
        if trial["index"] != index or trial["phase"] != ("measure" if index else first_phase):
            raise ValueError("Trial order or phase disagrees with the preset")
        if trial["status"] != "complete":
            continue
        if preset_id == LM_STUDIO:
            instance = trial.get("model_instance_id")
            if not isinstance(instance, str) or not instance or (
                instance != run["trials"][0].get("model_instance_id")
            ):
                raise ValueError("Completed trial is missing a consistent LM Studio model instance")
        elif preset_id == COMPATIBLE:
            if not isinstance(trial.get("compatible"), dict):
                raise ValueError("Missing compatible server observations")
        elif not has_generation_counters(trial["ollama"]):
            raise ValueError("Completed trial is missing valid generation counters")
        client = trial["client"]
        elapsed = count(client.get("elapsed_ns"))
        if elapsed is None:
            raise ValueError("Completed trial is missing a valid client duration")
        for field in ("first_text_ns", "first_thinking_ns"):
            timestamp = client.get(field)
            if timestamp is not None and (count(timestamp) is None or timestamp > elapsed):
                raise ValueError("Completed trial has a stream timestamp outside the request")
        if preset_id == COLD:
            expected = {"model_count": int(bool(index)), "target": bool(index)}
            if trial.get("resident_before") != expected:
                raise ValueError("Missing or contradictory pre-request residency evidence")
    trials = [trial for trial in run["trials"] if trial["phase"] == "measure"]
    completed = [trial for trial in trials if trial["status"] == "complete"]
    planned = run["preset"]["repetitions"]
    if len(trials) > planned or (run["status"] == "complete" and (
        len(completed) != planned or not run["trials"] or run["trials"][0]["status"] != "complete"
    )):
        raise ValueError("Completed trial count or warm-up disagrees with the preset")
    measurements = [trial_metrics(trial, minimum) for trial in completed]
    summary = {
        "attempted": len(trials),
        "completed": len(completed),
        "short_outputs": sum(
            (output := count(trial["lm_studio"].get("total_output_tokens")
                             if preset_id == LM_STUDIO else
                             trial["compatible"].get("total_output_tokens")
                             if preset_id == COMPATIBLE else trial["ollama"].get("eval_count"))) is not None
            and output < minimum for trial in completed
        ),
        "placement": sorted({placement(trial["residency"]) for trial in completed}),
        "observed_contexts": sorted({
            context for trial in completed
            if (context := count(trial["residency"].get("context_length")))
        }),
        "metrics": {},
    }
    for metric in METRICS:
        values = [row[metric] for row in measurements if row[metric] is not None]
        summary["metrics"][metric] = {
            "n": len(values),
            "median": median(values) if values else None,
            "min": min(values) if values else None,
            "max": max(values) if values else None,
        }
    if preset_id == COLD:
        summary["startup"] = dict.fromkeys(STARTUP_METRICS)
        if run["trials"] and run["trials"][0]["status"] == "complete":
            cold = run["trials"][0]
            cold_metrics = trial_metrics(cold, minimum)
            load_ns = count(cold["ollama"].get("load_duration"))
            summary["startup"] = {
                "load_ms": load_ns / 1_000_000 if load_ns else None,
                "first_text_ms": cold_metrics["first_text_ms"], "wall_ms": cold_metrics["wall_ms"],
            }
    return summary


def display(value: Any) -> str:
    """Render a safe Markdown table cell with consistent rounding."""
    if value is None:
        return "Unavailable"
    if isinstance(value, float):
        return f"{value:.2f}"
    return str(value).replace("\n", " ").replace("\r", " ").translate(str.maketrans({
        "&": "&amp;", "<": "&lt;", ">": "&gt;", "|": "&#124;", "`": "&#96;",
        "[": "&#91;", "]": "&#93;", "\\": "&#92;", "!": "&#33;",
    }))


def prompt_cache_evidence(run: dict) -> dict:
    """Count measured trials with valid cache metadata and reported cache hits."""
    valid = hits = 0
    for trial in run["trials"]:
        if trial["phase"] != "measure" or trial["status"] != "complete":
            continue
        cached = count(trial["ollama"].get("prompt_eval_cached_count"))
        prompt = count(trial["ollama"].get("prompt_eval_count"))
        if cached is not None and prompt is not None and cached <= prompt:
            valid += 1
            hits += int(cached > 0)
    return {"reported_trials": valid, "hit_trials": hits}


def render(run: dict, *, summary: dict | None = None) -> str:
    """Generate Markdown, reusing a summary already computed from raw observations."""
    if summary is None:
        summary = summarize(run)
    preset = run["preset"]
    if preset["id"] in (LM_STUDIO, COMPATIBLE):
        return render_lm_studio(run, summary)
    model = run["model"]
    thinking = "model-default thinking"
    if preset.get("think_requested") is not None:
        requested = preset["think_requested"]
        setting = "off" if requested is False else requested
        thinking = f"requested thinking {setting}"
    lines = [
        "# Local LLM benchmark", "",
        f"- Run: {display(run['run_id'])} ({display(run['status'])})",
        f"- Model: {display(model['name'])} ({display(model.get('quantization'))})",
        f"- Model digest: {display(model.get('digest'))}",
        f"- Ollama: {display(run.get('ollama_version'))}",
        f"- Platform: {display(run['platform'])}",
        f"- Preset: {display(preset['id'])} ({preset['options']['num_ctx']} context requested, "
        f"{preset['options']['num_predict']} output cap, {display(thinking)})",
        f"- Observed context: {display(', '.join(map(str, summary['observed_contexts'])) or None)}",
        f"- Observed placement: {', '.join(summary['placement']) or 'unknown'}",
        f"- Measured trials: {summary['completed']} completed, {summary['attempted']} attempted, "
        f"{preset['repetitions']} planned, {summary['short_outputs']} short outputs",
    ]
    if reading := memory_reading(run):
        lines.append(f"- {reading}")
    if run["status"] == "running":
        lines.append("- Checkpoint saved during the run. Only recorded trials are included.")
    if run.get("error"):
        lines.append(f"- Error: {display(run['error'])}")
    if preset["id"] == VISION and run["trials"]:
        lines.append(f"- Input image SHA-256: {display(run['trials'][0].get('image_sha256'))}")
        lines.append("- Image descriptions are not scored for accuracy.")
    configuration = model.get("configuration_sha256")
    if configuration is not None:
        fields = ", ".join(sorted(configuration)) or "none exposed"
        lines.append(f"- Model settings fingerprinted from Ollama: {display(fields)}")
        cache = prompt_cache_evidence(run)
        if cache["reported_trials"]:
            lines.append(f"- Prompt-cache hits: {cache['hit_trials']} of "
                         f"{cache['reported_trials']} trials with counters "
                         f"({summary['completed']} completed).")
        else:
            lines.append("- Prompt-cache counters: unavailable.")
        lines.append("- Daemon cache precision and flash-attention settings: unverified.")
    hardware = run.get("host_hardware") or {}
    if hardware.get("cpu"):
        lines.append(f"- Host CPU: {display(hardware['cpu'])}")
    for adapter in hardware.get("adapters") or []:
        capacity = count(adapter.get("dedicated_bytes"))
        memory = f"{capacity / 1024 ** 3:.2f} GiB dedicated" if capacity is not None else "unknown"
        lines.append(f"- Host adapter: {display(adapter['name'])} ({memory}, host inventory)")
    if len(summary["placement"]) > 1 or len(summary["observed_contexts"]) > 1:
        lines.append("- Placement or context varied. Pooled values describe this run only.")
    if summary["completed"] and not summary["metrics"]["first_text_ms"]["n"]:
        lines.append("- No visible output was received. Decode may reflect thinking tokens.")
    if summary["completed"]:
        lines.append(f"- Visible text: {summary['metrics']['first_text_ms']['n']} of "
                     f"{summary['completed']} completed trials")
        completed = [trial for trial in run["trials"]
                     if trial["phase"] == "measure" and trial["status"] == "complete"]
        thinking_count = sum(trial["client"].get("first_thinking_ns") is not None
                             for trial in completed)
        capped = sum(trial["ollama"].get("done_reason") == "length" for trial in completed)
        if thinking_count:
            lines.append(f"- Ollama streamed thinking in {thinking_count} of "
                         f"{summary['completed']} completed trials.")
        if capped:
            lines.append(f"- Ollama stopped at the output limit in {capped} of "
                         f"{summary['completed']} completed trials.")
    if preset["id"] == COLD:
        lines.extend(["", "## Startup request", "",
                      "Ollama residency checked before the request. OS caches may still be warm."])
        for key, label in STARTUP_METRICS.items():
            lines.append(f"- {label}: {display(summary['startup'][key])}")
        lines.extend(["", "## Warm trial statistics"])
    workload = {DEEP: "Longer route-planning text", VISION: "Fixed chart and questions"}.get(
        preset["id"], "Short text",
    )
    lines.extend([
        "", "| Metric | Median | Min | Max | Samples |", "| --- | ---: | ---: | ---: | ---: |",
    ])
    for metric, label in METRICS.items():
        stats = summary["metrics"][metric]
        cells = " | ".join(display(stats[key]) for key in ("median", "min", "max", "n"))
        lines.append(f"| {label} | {cells} |")
    lines.extend([
        "", "## Trials", "",
        "| Phase | Status | Input tokens | Cached tokens | Output tokens | Stop reason | "
        "Ollama load (ms) | First text (ms) | Decode tokens/s | Placement |",
        "| --- | --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | --- |",
    ])
    for trial in run["trials"]:
        raw = trial["ollama"]
        load_ns = count(raw.get("load_duration"))
        metrics = trial_metrics(trial, preset["minimum_decode_tokens"])
        row = (
            f"{trial['phase']} {trial['index']}", trial.get("error", trial["status"]),
            raw.get("prompt_eval_count"), raw.get("prompt_eval_cached_count"),
            raw.get("eval_count"), raw.get("done_reason"),
            load_ns / 1_000_000 if load_ns is not None else None,
            metrics["first_text_ms"], metrics["decode_tps"], placement(trial["residency"]),
        )
        lines.append("| " + " | ".join(map(display, row)) + " |")
    phase_note = "warm-up" if preset["id"] != COLD else "startup request"
    load_note = ("The warm-up does not force a cold start." if preset["id"] != COLD else
                 "Warm trials use different prompts and require prior Ollama residency.")
    lines.extend([
        "", "## Reading the results", "",
        f"- {workload} workload with a {phase_note} excluded from aggregates. Decode uses "
        f"Ollama's output token count and requires at least {preset['minimum_decode_tokens']} "
        "output tokens. Thinking may contribute to that count.",
        "- Prefill uses uncached prompt tokens and requires a reported cache counter. "
        "An unavailable counter leaves the rate unavailable.",
        "- First visible text and total latency use the client monotonic clock. Ollama's "
        f"load timing is observational. {load_note}",
        "- Placement is sampled after each request and uses Ollama's model residency bytes. "
        "This preset measures inference performance for one setup. Compare runs using the same "
        "model digest, version, context, cache conditions, and placement.",
    ])
    return "\n".join(lines) + "\n"


def render_lm_studio(run: dict, summary: dict) -> str:
    """Render a local chat run with its runtime and metric provenance."""
    model = run["model"]
    preset = run["preset"]
    thinking = "off requested" if preset.get("think_requested") is False else "model default"
    visible = summary["metrics"]["first_text_ms"]["n"]
    runtime = display(preset.get("runtime", "Compatible")
                      if preset["id"] == COMPATIBLE else "LM Studio")
    context = preset["options"].get("num_ctx")
    context_note = f"{context} context requested" if context else "server context"
    capped = sum(t.get("limited", False) for t in run["trials"] if t["index"])
    lines = [
        f"# Local LLM benchmark · {runtime}", "",
        f"- Run: {display(run['run_id'])} ({display(run['status'])})",
        f"- Model: {display(model['name'])} ({display(model.get('quantization'))})",
        f"- Platform: {display(run['platform'])}",
        f"- Preset: {display(preset['id'])}, {context_note}",
        f"- Measured trials: {summary['completed']} of {preset['repetitions']} completed",
        f"- Thinking: {thinking}. Visible answers: {visible} of {summary['completed']}.",
        f"- Writing speed uses {runtime} counters when available and may include reasoning tokens.",
        "- First visible text and full response time use the client monotonic clock.",
        "- Uncached prefill, placement and actual context are unavailable for this connector.",
    ]
    if capped:
        lines.append(f"- Replies cut off at the token limit: {capped}.")
    for trial in run["trials"]:
        if trial.get("error"):
            lines.append(f"- Request {trial['index']}: {display(trial['error'])}")
    if run.get("error"):
        lines.append(f"- Error: {display(run['error'])}")
    lines.extend([
        "", "| Metric | Median | Min | Max | Samples |", "| --- | ---: | ---: | ---: | ---: |",
    ])
    for metric, label in METRICS.items():
        if metric == "decode_tps":
            label = f"{runtime} reported tokens/s"
        stats = summary["metrics"][metric]
        cells = " | ".join(display(stats[key]) for key in ("median", "min", "max", "n"))
        lines.append(f"| {label} | {cells} |")
    lines.extend(["", "Raw trial measurements and failures are in the JSON report.", ""])
    return "\n".join(lines)
