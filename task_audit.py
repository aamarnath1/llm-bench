"""Offline consistency checks for deterministic task packs and saved measurements."""

from __future__ import annotations

import math
import random
from statistics import median
from typing import Any

from bench_runtime import BenchError
from task_scorers import answer_diagnostic, score_checks, task_score


SHUFFLED_PACKS = ("reasoning-96-v1", "advanced-48-v1", "intermediate-24-v1")
BUDGETS = {"on-4k": 4096, "on-8k": 8192, "on-16k": 16384}


def wilson95(passed: int, total: int) -> list[float] | None:
    """Wilson interval for independent binary items, calculated without repeated attempts."""
    if not total:
        return None
    z = 1.959963984540054
    p = passed / total
    center = p + z * z / (2 * total)
    delta = z * math.sqrt((p * (1 - p) + z * z / (4 * total)) / total)
    scale = 1 + z * z / total
    return [max(0.0, (center - delta) / scale), min(1.0, (center + delta) / scale)]


def usable(value: Any) -> bool:
    """Check a nonnegative elapsed time without accepting booleans, NaN or infinity."""
    return type(value) in (float, int) and math.isfinite(value) and value >= 0


def verify_turns(row: dict) -> None:
    """Cross-check the recorded per-turn counts and times against the saved aggregates."""
    turns = row["turn_evidence"]
    if not turns or len(turns) != row["turns"]:
        raise BenchError(f"Wrong turn count for {row['id']}")
    for turn in turns:
        if not usable(turn["wall_s"]):
            raise BenchError(f"Invalid elapsed time for {row['id']}")
        if turn["first_s"] is not None and (
                not usable(turn["first_s"]) or turn["first_s"] > turn["wall_s"]):
            raise BenchError(f"Invalid first output time for {row['id']}")
        if type(turn["thinking_chars"]) is not int or turn["thinking_chars"] < 0:
            raise BenchError(f"Invalid thinking length for {row['id']}")
        for name in ("prompt_eval_count", "eval_count", "load_duration", "eval_duration",
                     "prompt_eval_duration"):
            value = turn["counters"][name]
            if value is not None and (type(value) is not int or value < 0):
                raise BenchError(f"Invalid {name} for {row['id']}")
    metrics = row["metrics"]
    load_ns = turns[0]["counters"]["load_duration"]
    load = load_ns / 1e9 if load_ns is not None else None
    first = turns[0]["first_s"]
    wait = None if first is None or load is None else round(max(0, first - load), 3)
    if (metrics.get("ttft_s") != wait
            or metrics.get("load_s") != (None if load is None else round(load, 2))):
        raise BenchError(f"Inconsistent first output or load time for {row['id']}")
    for key, counter in (("prompt_tokens", "prompt_eval_count"), ("decode_tokens", "eval_count")):
        counts = [turn["counters"][counter] for turn in turns]
        total = sum(counts) if None not in counts else None
        if metrics[key] != total:
            raise BenchError(f"Inconsistent {key} for {row['id']}")
    for key, prefix in (("prefill_tps", "prompt_eval"), ("decode_tps", "eval")):
        durations = [t["counters"][prefix + "_duration"] for t in turns]
        duration = sum(durations) if None not in durations else None
        n = metrics["prompt_tokens" if key == "prefill_tps" else "decode_tokens"]
        expected = round(n / (duration / 1e9), 1) if n and duration else None
        if metrics[key] != expected:
            raise BenchError(f"Inconsistent {key} for {row['id']}")
    if (round(sum(t["wall_s"] for t in turns), 2) != metrics["wall_s"]
            or sum(t["thinking_chars"] for t in turns) != row["thinking_chars"]
            or any(t["done_reason"] == "length" for t in turns) != row["output_limit"]):
        raise BenchError(f"Inconsistent turn summary for {row['id']}")


def verify_run(pack: dict, run: dict) -> dict:
    """Replay deterministic grades. Incomplete coverage is reported, never filled in."""
    if pack["sha256"] != run["pack"]["sha256"] or len(pack["tasks"]) != run["pack"]["tasks"]:
        raise BenchError("Select the same pack and tasks as the saved run")
    tasks = {(t["group"], t["id"]): t for t in pack["tasks"]}
    if pack["name"] == "reasoning-v3":
        settings = run["settings"]
        policy = settings["think_policy"]
        if policy in ("on", "off-matched"):
            budget = {"num_ctx": 8192, "num_predict": 4096}
            if (settings["think_sent"] is not (policy == "on")
                    or run["pack"].get("options") != budget):
                raise BenchError("Thinking request and recorded limits disagree")
    reps = run["settings"]["reps"]
    if type(reps) is not int or reps < 1:
        raise BenchError("Invalid repeat count")
    expanded = pack["name"] in SHUFFLED_PACKS
    if expanded:
        settings = run["settings"]
        policy = settings["think_policy"]
        if (run["pack"].get("name") != pack["name"]
                or policy not in (*BUDGETS, "on", "off", "default", "off-matched",
                                  "server dependent")):
            raise BenchError("Invalid extended reasoning configuration")
        if settings.get("seeds") != list(range(42, 42 + reps)):
            raise BenchError("Unexpected sampling seeds")
        if policy in BUDGETS or policy in ("on", "off-matched"):
            budget = {"num_ctx": 20480, "num_predict": BUDGETS.get(policy, 4096)}
            if (settings["think_sent"] is not (policy != "off-matched")
                    or run["pack"].get("options") != budget):
                raise BenchError("Thinking request and recorded limits disagree")
        elif "options" in run["pack"] or settings.get("think_sent") is True:
            raise BenchError("Unexpected thinking or output budget")
        order = []
        for attempt, seed in enumerate(settings["seeds"], 1):
            keys = sorted(tasks, key=lambda k: tasks[k]["options"]["num_ctx"])
            random.Random(seed).shuffle(keys)
            order.extend((k, attempt) for k in keys)
    seen = set()
    replayed = errors = verified = passed = 0
    wall, decoded = [], []
    for row in run["results"]:
        key = row["group"], row["id"]
        if pack["name"].startswith("context-") and row.get("requested") != pack["options"]:
            raise BenchError("Context request differs from the selected test")
        rep = row["rep"]
        if (key not in tasks or (key, rep) in seen or type(rep) is not int
                or not 1 <= rep <= reps):
            raise BenchError(f"Unexpected or duplicate attempt {key} repeat {rep}")
        if expanded:
            if order[len(seen)] != (key, rep):
                raise BenchError("Unexpected attempt order")
            opts = {**tasks[key]["options"], **run["pack"].get("options", {}),
                    "seed": settings["seeds"][rep - 1]}
            if row.get("requested") != opts:
                raise BenchError("Per-attempt options changed")
        seen.add((key, rep))
        if row["status"] == "error":
            errors += 1
            continue
        if row["status"] != "ok" or not isinstance(row["text"], str):
            raise BenchError(f"Invalid result for {key}")
        checks = score_checks(tasks[key]["checks"], row)
        if any(c["score"] is None for c in checks):
            raise BenchError("Replay requires deterministic checks without an LLM judge")
        if checks != row["checks"] or task_score(checks) != row["score"]:
            raise BenchError(f"Grade mismatch for {key} repeat {rep}")
        if "answer" in row or run["settings"].get("answer_checks"):
            if answer_diagnostic(tasks[key], row) != row.get("answer"):
                raise BenchError(f"Answer diagnostic mismatch for {key}")
        replayed += 1
        passed += row["score"] == 1
        if "turn_evidence" in row:
            verify_turns(row)
            verified += 1
        metrics = row.get("metrics", {})
        elapsed, tokens = metrics.get("wall_s"), metrics.get("decode_tokens")
        if elapsed is not None:
            if not usable(elapsed):
                raise BenchError(f"Invalid latency for {key}")
            wall.append(elapsed)
        if tokens is not None:
            if type(tokens) is not int or tokens < 0:
                raise BenchError(f"Invalid token count for {key}")
            decoded.append(tokens)
    planned = len(tasks) * reps
    return {
        "model": run["model"]["name"], "digest": run["model"].get("digest"),
        "run_id": run["run_id"], "pack_sha256": pack["sha256"],
        "planned": planned, "missing": planned - len(seen), "errors": errors,
        "replayed": replayed, "passed": passed, "turn_summaries_checked": verified,
        "latency_n": len(wall), "median_s": round(median(wall), 3) if wall else None,
        "decode_n": len(decoded), "decode_tokens": sum(decoded) if decoded else None,
    }
