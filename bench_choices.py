"""Context screening and comparable local evidence for the model guide."""

from hashlib import sha256
import json
import math
from statistics import median

from bench_runtime import BenchError
from task_pack import filler


WINDOWS = {f"context-{k}k": k * 1024 for k in (8, 16, 32, 64, 128, 256)}
PRIORITIES = ("passes", "wait", "memory")


def context_pack(profile: str) -> dict:
    """Make reproducible prompts without shipping or saving megabytes of filler."""
    size = WINDOWS[profile]
    opts = dict(num_ctx=size, num_predict=64, seed=42, temperature=0)
    tasks = []
    for index, position in enumerate((0.1, 0.5, 0.9, 0.12)):
        first = 107 + 29 * index + size // 1024
        second = 83 + size // 4096
        notes = filler(dict(tokens=int(size * 0.82), seed=size + index, position=position,
                            needle=f"Note A: Cedar depot received {first} crates."))
        question = "How many crates did Cedar receive?"
        if index == 3:
            lines = notes.splitlines()
            lines.insert(int(len(lines) * 0.88), f"Note B: Willow received {second} crates.")
            notes = "\n".join(lines)
            question = "How many crates did Cedar and Willow receive in total?"
            first += second
        tasks.append(dict(group="combine" if index == 3 else "retrieve",
                          id=("early", "middle", "late", "two-depots")[index],
                          system="Read these notes. Reply with just the integer.",
                          prompt=f"{notes}\n\n{question}", options=opts,
                          checks=[dict(type="exact", expected=str(first))]))
    digest = sha256(json.dumps(tasks, sort_keys=True).encode()).hexdigest()
    return dict(name=profile + "-v1", sha256=digest, options=opts, tasks=tasks)


def context_info(info: dict, size: int, weights: int) -> dict:
    """Estimate a full-attention FP16 KV cache only for known dense layouts."""
    arch = info.get("general.architecture")
    limit = info.get(f"{arch}.context_length")
    result = dict(limit=limit if type(limit) is int and limit > 0 else None, estimate=None)
    if arch not in ("llama", "qwen2", "qwen3", "mistral") or not weights:
        return result
    if info.get(f"{arch}.attention.sliding_window"):
        return result
    layers, heads, kv, width = [info.get(f"{arch}.{key}") for key in
                               ("block_count", "attention.head_count",
                                "attention.head_count_kv", "embedding_length")]
    if not all(type(v) is int and v > 0 for v in (layers, heads, kv, width)) or width % heads:
        return result
    key = info.get(f"{arch}.attention.key_length", width // heads)
    value = info.get(f"{arch}.attention.value_length", width // heads)
    if all(type(v) is int and v > 0 for v in (key, value)):
        cache = layers * kv * (key + value) * 2 * size
        allowance = max(1024 ** 3, weights // 4)
        result.update(weights=weights,
                      estimate=weights + cache + allowance, cache=cache, allowance=allowance)
    return result


def inspect_context(client: object, names: list[str], profile: str) -> dict:
    """Read local metadata without loading a model."""
    entries = {m["name"]: m for m in client.get("/api/tags")["models"]}
    details = {}
    for name in names:
        if name not in entries:
            raise BenchError("Refresh the installed models first.")
        entry = entries[name]
        info = client.get("/api/show", {"model": name}).get("model_info", {})
        details[name] = dict(context_info(info, WINDOWS[profile], entry.get("size", 0)),
                             digest=entry["digest"])
    return details


def context_evidence(run: dict) -> dict:
    """Report the actual prompt range separately from the allocated context."""
    rows = run["results"]
    requested = run["pack"]["options"]["num_ctx"]
    observed = [r.get("residency", {}).get("context_length") for r in rows]
    tokens = [r.get("metrics", {}).get("prompt_tokens") for r in rows]
    valid = [v for v in tokens if type(v) is int and v > 0]
    complete = len(rows) == run["pack"]["tasks"] * run["settings"]["reps"]
    matched = (complete and len(valid) == len(rows) and all(v == requested for v in observed)
               and all(requested * 0.65 <= v <= requested - 64 for v in valid))
    passed = matched and all(r.get("status") == "ok" and r.get("score") == 1
                             and not r.get("output_limit") for r in rows)
    return dict(requested=requested, observed=observed, tokens=tokens, matched=matched,
                passed=passed, groups={g: [sum(r["score"] == 1 for r in rows if r["group"] == g),
                                           sum(r["group"] == g for r in rows)]
                                      for g in ("retrieve", "combine")})


def verdict(runs: list[dict], priority: str) -> dict:
    """Compare a single paired test, with no model-family or ordering preference."""
    unavailable = dict(priority=priority, status="inconclusive")
    left, right = runs
    digests = {(r["model"].get("digest") or "").removeprefix("sha256:") for r in runs}
    if (len(digests) != 2 or "" in digests
            or left["pack"] != right["pack"] or left["settings"] != right["settings"]
            or left.get("ollama_version") != right.get("ollama_version")):
        return unavailable
    values = []
    keys = []
    for run in runs:
        rows = run["results"]
        if (not run.get("finished_at") or not run.get("ollama_version")
                or not run["model"].get("digest") or run["runtime"] != "Ollama"
                or len(rows) != run["pack"]["tasks"] * run["settings"]["reps"]
                or not rows or run["pack"].get("benchmark")
                or any(r["status"] != "ok" or r.get("output_limit") or r.get("score") is None
                       or r.get("stop") != "answered" or not r.get("text", "").strip()
                       or not r.get("requested", {}).get("num_ctx")
                       or r.get("residency", {}).get("context_length") != r["requested"]["num_ctx"]
                       or r.get("residency", {}).get("other_models") for r in rows)):
            return unavailable
        if run["pack"]["name"].startswith("context-") and not context_evidence(run)["matched"]:
            return unavailable
        keys.append([(r["group"], r["id"], r["rep"], r["requested"]) for r in rows])
        if len(set(k[:3] for k in keys[-1])) != len(rows):
            return unavailable
        waits = [r["metrics"].get("ttft_s") for r in rows]
        memory = [r["residency"].get("size") for r in rows]
        timed = all(type(t) in (int, float) and math.isfinite(t) and t > 0 for t in waits)
        sized = all(type(size) is int and size > 0 for size in memory)
        values.append(dict(model=run["model"]["name"], passes=sum(r["score"] == 1 for r in rows),
                           total=len(rows), wait=median(waits) if timed else None,
                           memory=max(memory) if sized else None))
    if keys[0] != keys[1]:
        return unavailable
    a, b = [v[priority] for v in values]
    if a is None or b is None:
        return {**unavailable, "values": values}
    winner = max(a, b) if priority == "passes" else min(a, b)
    return dict(priority=priority, values=values, status="tie" if a == b else "winner",
                winner=None if a == b else values[int(b == winner)]["model"])
