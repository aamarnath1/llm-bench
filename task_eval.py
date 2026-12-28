"""Score local Ollama models on real-task packs, with speed and VRAM per task.

    python task_eval.py check  --pack tasks/synthetic
    python task_eval.py run    --pack tasks/synthetic --model qwen3.8:27b --model qwen4:35b-a3b
    python task_eval.py report results/tasks/<run-id>

Stdlib only, so it runs on a bare server. See BENCHMARK-GUIDE.md, "Real-task evals".
"""

from __future__ import annotations

import argparse
from contextlib import nullcontext
from datetime import datetime, timezone
import json
import logging
import random
from pathlib import Path
import re
import statistics
import subprocess
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
import urllib.request

import bench_compatible
from bench_presets import thinking_request
from bench_ifeval import load_ifeval, summarize_ifeval
from bench_runtime import BenchError, replace_checkpoint
from bench_choices import WINDOWS, context_pack
from llm_bench import local_job, ollama_request
from task_audit import BUDGETS, SHUFFLED_PACKS, verify_run, wilson95
from task_pack import PackError, load_pack
from task_scorers import (
    answer_diagnostic, judge_prompt, model_family, parse_judge, score_checks, task_score,
)

SCHEMA = "task-eval-v1"
MAX_TURNS = 8
REPEAT_ABORT = 3
LOG = logging.getLogger("task_eval")


class Ollama:
    """Minimal Ollama HTTP client that also works over Tailscale."""

    def __init__(self, url: str, timeout: float) -> None:
        self.url = url.rstrip("/")
        self.timeout = timeout

    def open(self, path: str, body: dict | None = None):
        endpoint = urlsplit(self.url)
        if endpoint.hostname == "127.0.0.1" and endpoint.scheme == "http" and not endpoint.path:
            return ollama_request(endpoint.port or 80, path, body, timeout=self.timeout)
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(self.url + path, data=data,
                                         headers={"Content-Type": "application/json"})
        try:
            return urllib.request.urlopen(request, timeout=self.timeout)
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:300]
            raise BenchError(f"Ollama {path} returned HTTP {exc.code}: {detail}") from exc
        except (URLError, OSError) as exc:
            raise BenchError(f"Could not reach Ollama at {self.url}: {exc}") from exc

    def get(self, path: str, body: dict | None = None) -> dict:
        with self.open(path, body) as response:
            value = json.loads(response.read())
        if not isinstance(value, dict) or value.get("error"):
            raise BenchError(f"Ollama {path} returned an invalid result")
        return value

    def stream(self, path: str, body: dict):
        with self.open(path, {**body, "stream": True}) as response:
            for line in response:
                if line.strip():
                    frame = json.loads(line)
                    if (isinstance(frame, dict) and frame.get("error") ==
                            "prediction aborted, token repeat limit reached"):
                        raise BenchError("Ollama stopped generation at its token repeat limit.")
                    if not isinstance(frame, dict) or frame.get("error"):
                        raise BenchError(f"Ollama {path} could not complete the request")
                    yield frame


def gpu_memory_mb(url: str) -> float | None:
    """Total GPU memory in use across all NVIDIA GPUs, when Ollama runs on this machine."""
    if urlsplit(url).hostname not in ("127.0.0.1", "localhost", "::1"):
        return None
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used",
                              "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=10).stdout
        return sum(float(line) for line in out.split() if line.strip()) or None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def residency(client: Ollama, name: str) -> dict:
    """Ollama's own view of where the model sits: total size vs bytes in VRAM."""
    try:
        models = client.get("/api/ps").get("models") or []
    except BenchError:
        return {}
    entry = next((row for row in models if row.get("name") == name), {})
    result = {key: entry[key] for key in ("size", "size_vram", "context_length") if key in entry}
    others = sorted(row.get("name", "?") for row in models if row.get("name") != name)
    if others:
        result["other_models"] = others
    return result


def chat_turn(client: Ollama, body: dict) -> dict:
    """Stream one /api/chat turn; keep content, tool calls and Ollama's counters."""
    started = time.monotonic()
    first = None
    content, thinking, calls, final = [], 0, [], {}
    for frame in client.stream("/api/chat", body):
        message = frame.get("message") or {}
        if first is None and (message.get("content", "").strip() or message.get("thinking")
                              or message.get("tool_calls")):
            first = time.monotonic() - started
        content.append(message.get("content") or "")
        thinking += len(message.get("thinking") or "")
        calls += message.get("tool_calls") or []
        if frame.get("done"):
            final = frame
            break
    else:
        raise BenchError("Ollama stream ended before its final frame")
    return {"content": "".join(content), "thinking_chars": thinking, "tool_calls": calls,
            "first_s": first, "wall_s": time.monotonic() - started,
            "done_reason": final.get("done_reason"),
            "counters": {key: final.get(key) for key in (
                "load_duration", "prompt_eval_count", "prompt_eval_duration",
                "eval_count", "eval_duration")}}


def mock_result(task: dict, name: str, args: dict):
    """Answer a tool call from the task's canned results."""
    if name not in {tool["function"]["name"] for tool in task.get("tools") or []}:
        return {"error": f"unknown tool {name}"}
    spec = (task.get("mock") or {}).get(name, {"error": "no data"})
    if isinstance(spec, dict):
        return spec
    for row in spec:
        when = row.get("when") or {}
        if all(str(args.get(key, "")).casefold() == str(value).casefold()
               for key, value in when.items()):
            return row["result"]
    return {"error": "no matching record"}


def run_task(client: Ollama, model: str, task: dict, think) -> dict:
    """Run one task (a multi-turn loop when it has tools) and return output and metrics."""
    messages = ([{"role": "system", "content": task["system"]}] if task.get("system") else [])
    messages.append({"role": "user", "content": task["prompt"]})
    body = {"model": model, "options": task["options"], "keep_alive": "10m"}
    if task.get("tools"):
        body["tools"] = task["tools"]
    think = task.get("think", think)
    if think is not None:
        body["think"] = think
    turns, calls, seen = [], [], {}
    call_turns = []
    stop = "answered"
    for _ in range(MAX_TURNS):
        turn = chat_turn(client, {**body, "messages": messages})
        turns.append(turn)
        if not turn["tool_calls"]:
            break
        messages.append({"role": "assistant", "content": turn["content"],
                         "tool_calls": turn["tool_calls"]})
        for call in turn["tool_calls"]:
            function = call.get("function") or {}
            name, args = function.get("name"), function.get("arguments") or {}
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except ValueError:
                    args = {"_raw": args}
            if not isinstance(args, dict) or not isinstance(name, str):
                raise BenchError("Invalid tool call from Ollama")
            calls.append({"name": name, "arguments": args})
            call_turns.append(len(turns))
            key = json.dumps([name, args], sort_keys=True)
            seen[key] = seen.get(key, 0) + 1
            messages.append({"role": "tool", "tool_name": name,
                             "content": json.dumps(mock_result(task, name, args))})
        if max(seen.values()) >= REPEAT_ABORT:
            stop = "repeated_call"
            break
    else:
        stop = "turn_limit"
    total = {}
    for key in turns[0]["counters"]:
        values = [turn["counters"][key] for turn in turns]
        total[key] = sum(values) if None not in values else None
    load_ns = turns[0]["counters"]["load_duration"]
    load_s = load_ns / 1e9 if load_ns is not None else None
    first = turns[0]["first_s"]
    return {
        "text": turns[-1]["content"] if stop == "answered" else "",
        "calls": calls, "call_turns": call_turns, "turns": len(turns), "stop": stop,
        "turn_evidence": [
            {key: turn[key] for key in ("counters", "wall_s", "first_s", "done_reason",
                                         "thinking_chars")} for turn in turns
        ],
        "thinking_chars": sum(turn["thinking_chars"] for turn in turns),
        "output_limit": any(turn["done_reason"] == "length" for turn in turns),
        "metrics": {
            "ttft_s": None if first is None or load_s is None else round(max(0, first - load_s), 3),
            "load_s": None if load_s is None else round(load_s, 2),
            "wall_s": round(sum(turn["wall_s"] for turn in turns), 2),
            "prompt_tokens": total["prompt_eval_count"],
            "prefill_tps": rate(total["prompt_eval_count"], total["prompt_eval_duration"]),
            "decode_tokens": total["eval_count"],
            "decode_tps": rate(total["eval_count"], total["eval_duration"]),
        },
    }


def rate(count: int | None, duration_ns: int | None) -> float | None:
    return round(count / (duration_ns / 1e9), 1) if count and duration_ns else None


def resolve_model(client: Ollama, name: str) -> dict:
    """Confirm the model is installed and read what thinking settings it accepts."""
    tags = client.get("/api/tags").get("models") or []
    entry = next((row for row in tags if row.get("name") in (name, f"{name}:latest")), None)
    if not entry:
        raise BenchError(f"{name} is not installed. Run: ollama pull {name}")
    show = client.get("/api/show", {"model": entry["name"]})
    return {"name": entry["name"], "digest": entry.get("digest"),
            "family": model_family(entry["name"]),
            "quantization": (entry.get("details") or {}).get("quantization_level"),
            "capabilities": show.get("capabilities"), "thinking": show.get("thinking")}


def think_setting(policy: str, model: dict):
    if policy == "on" or policy in BUDGETS:
        return True
    if policy in ("off", "off-matched"):
        return thinking_request(model)
    return None


def slug(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("_")


def save(path: Path, run: dict) -> None:
    pending = path.with_suffix(".tmp")
    pending.write_text(json.dumps(run, indent=1) + "\n", encoding="utf-8")
    replace_checkpoint(pending, path)


def compatible_task(port: int, runtime: str, model: str, task: dict) -> dict:
    """Score local chat completions with canned tools and no external actions."""
    messages = []
    if task.get("system"):
        messages.append({"role": "system", "content": task["system"]})
    messages.append({"role": "user", "content": task["prompt"]})
    body = dict(model=model, messages=messages, temperature=0, stream=False,
                max_tokens=task["options"]["num_predict"])
    if runtime == "llama.cpp":
        body["chat_template_kwargs"] = {"enable_thinking": False}
    elif runtime in ("LM Studio", "Basalt"):
        body["reasoning_effort"] = "none"
    if task.get("tools"):
        body["tools"] = task["tools"]
    calls, call_turns = [], []
    try:
        for turn in range(1, MAX_TURNS + 1):
            data = bench_compatible.request(port, "/v1/chat/completions", body)
            choice = json.loads(b"".join(data))["choices"][0]
            message = choice["message"]
            if choice.get("finish_reason") not in ("stop", "tool_calls"):
                raise BenchError("The server did not finish the answer. Check the output limit.")
            tools = message.get("tool_calls") or []
            if not tools:
                text = message.get("content")
                if not isinstance(text, str) or not text.strip():
                    raise BenchError("No visible answer. Check thinking settings.")
                return {"text": text, "calls": calls, "call_turns": call_turns}
            messages.append(message)
            for tool in tools:
                name = tool["function"]["name"]
                args = tool["function"]["arguments"]
                if isinstance(args, str):
                    args = json.loads(args)
                if not isinstance(args, dict) or not isinstance(name, str):
                    raise ValueError
                calls.append({"name": name, "arguments": args})
                call_turns.append(turn)
                result = mock_result(task, name, args)
                messages.append({"role": "tool", "tool_call_id": tool["id"],
                                 "content": json.dumps(result)})
    except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
        raise BenchError("The server returned an invalid answer or tool call.") from exc
    raise BenchError("The model exceeded the tool turn limit.")


def run_model(client: Ollama, pack: dict, name: str, folder: Path, args, *,
              on_task=None, stop=None, runtime: str = "Ollama", port: int = 0,
              resume_from: Path | None = None) -> Path:
    """Run every task for one model, checkpointing after each task."""
    native = runtime == "Ollama"
    model = resolve_model(client, name) if native else {"name": name}
    think = think_setting(args.think, model) if native else None
    tasks = sorted(pack["tasks"], key=lambda task: task["options"]["num_ctx"])
    pack_metadata = {key: pack[key] for key in
                     ("name", "sha256", "benchmark", "revision", "scoring", "selection_sha256", "options")
                     if key in pack}
    expanded = pack["name"] in SHUFFLED_PACKS
    if args.think in BUDGETS and (not native or not expanded):
        raise BenchError("Choose Ollama with Intermediate, Extended or Advanced")
    if expanded and (think is True or args.think == "off-matched"):
        budget = {"num_ctx": 20480, "num_predict": BUDGETS.get(args.think, 4096)}
        tasks = [{**t, "options": {**t["options"], **budget}} for t in tasks]
        pack_metadata["options"] = budget
    if args.think == "off-matched" and (not (expanded or pack["name"] == "reasoning-v3")
                                        or think is not False):
        raise BenchError("Matched Off needs a reasoning pack and thinking-off support")
    if (think is True or args.think == "off-matched") and pack["name"] == "reasoning-v3":
        budget = {"num_ctx": 8192, "num_predict": 4096}
        tasks = [{**t, "options": {**t["options"], **budget}} for t in tasks]
        pack_metadata["options"] = budget
    run = {"schema": SCHEMA, "run_id": folder.name, "model": model,
           "pack": {**pack_metadata, "tasks": len(tasks)},
           "settings": {"think_policy": args.think, "think_sent": think, "reps": args.reps},
           "runtime": runtime,
           "ollama_version": client.get("/api/version").get("version") if native else None,
           "started_at": datetime.now(timezone.utc).isoformat(), "results": []}
    diagnose = expanded or pack["name"] in ("reasoning-v3", "applied-v1")
    if diagnose:
        run["settings"]["answer_checks"] = True
    attempts = []
    if expanded:
        seeds = list(range(42, 42 + args.reps))
        run["settings"]["seeds"] = seeds
        for rep, seed in enumerate(seeds, 1):
            order = tasks.copy()
            random.Random(seed).shuffle(order)
            for task in order:
                opts = {**task["options"], "seed": seed}
                attempts.append(({**task, "options": opts}, rep))
    else:
        attempts = [(t, r) for t in tasks for r in range(1, args.reps + 1)]
    filename = slug(model["name"])[:120]
    if not native or filename.casefold() == "dashboard":
        filename = f"model-{filename}"
    path = folder / f"{filename}.json"
    if resume_from and (resume_from / path.name).is_file():
        previous, = load_runs([resume_from / path.name])
        fields = ("pack", "settings", "model", "runtime")
        if (not native or not model.get("digest") or previous["run_id"] != resume_from.name
                or any(previous.get(k) != run[k] for k in fields)):
            raise BenchError("Checkpoint model, pack or settings changed. Start a new check.")
        expected = [(t["group"], t["id"], rep)
                    for t, rep in attempts]
        saved = list(attempt_index(previous))
        if saved != expected[:len(saved)]:
            raise BenchError("Checkpoint attempts do not match this task order.")
        run["results"] = previous["results"]
        run["started_at"] = previous.get("started_at", run["started_at"])
        run["resumed_from"] = previous["run_id"]
        for row in run["results"]:
            if on_task:
                on_task(row)
        if saved == expected:
            run["started_at"] = previous.get("started_at", run["started_at"])
            run["finished_at"] = previous.get("finished_at", datetime.now(timezone.utc).isoformat())
            save(path, run)
            return path
        save(path, run)
    carried = len(run["results"])
    warm_body = {"model": model["name"], "keep_alive": "10m",
                 "options": {**tasks[0]["options"], "num_predict": 4},
                 "messages": [{"role": "user", "content": "Say ok."}]}
    if think is not None:
        warm_body["think"] = think
    try:
        if native:
            warm = chat_turn(client, warm_body)
            load_ns = warm["counters"]["load_duration"]
            run["warmup_load_s"] = None if load_ns is None else round(load_ns / 1e9, 2)
            LOG.info("%s warmed up", model["name"])
        for index, (task, rep) in enumerate(attempts):
            if index < carried:
                continue
            if stop is not None and stop.is_set():
                break
            row = {"id": task["id"], "group": task["group"], "rep": rep, "status": "ok"}
            if native or expanded:
                row["requested"] = task["options"]
            if expanded:
                row["started_at"] = datetime.now(timezone.utc).isoformat()
            try:
                output = (run_task(client, model["name"], task, think) if native
                          else compatible_task(port, runtime, name, task))
                row.update(output)
                if expanded:
                    row["answered_at"] = datetime.now(timezone.utc).isoformat()
                if pack.get("score"):
                    row.update(pack["score"](task, output["text"]))
                else:
                    row["checks"] = score_checks(task["checks"], output)
                    row["score"] = task_score(row["checks"])
                    if diagnose:
                        row["answer"] = answer_diagnostic(task, output)
            except BenchError as exc:
                row.update(status="error", error=str(exc), score=0.0, checks=[])
            if native:
                row["residency"] = residency(client, model["name"])
                row["gpu_mem_mb"] = gpu_memory_mb(client.url)
            row["repetition"] = repetitive_tail(row.get("text", ""))
            run["results"].append(row)
            if not pack.get("benchmark") or len(run["results"]) % 10 == 1:
                save(path, run)
            if on_task is not None:
                on_task(row)
            LOG.info("%s %s rep %d: score %s", model["name"], task["id"], rep,
                     "error" if row["status"] == "error" else row["score"])
        run["finished_at"] = datetime.now(timezone.utc).isoformat()
        save(path, run)
    finally:
        if native and not args.keep_loaded:
            try:
                client.get("/api/generate", {"model": model["name"], "keep_alive": 0})
            except BenchError:
                pass
    return path


def judge_run(client: Ollama, judge: str, pack: dict, paths: list[Path]) -> None:
    """Fill in pending judge checks for every saved model run."""
    prompts = {task["id"]: task for task in pack["tasks"]}
    think = thinking_request(resolve_model(client, judge))
    for path in paths:
        run = json.loads(path.read_text(encoding="utf-8"))
        for row in run["results"]:
            task = prompts.get(row["id"])
            for check, spec in zip(row.get("checks", []), (task or {}).get("checks", [])):
                if check["type"] != "judge" or check["score"] is not None:
                    continue
                body = {"model": judge, "prompt": judge_prompt(task["prompt"], row.get("text", ""),
                                                               spec["rubric"]),
                        "format": "json", "stream": False, "keep_alive": "10m",
                        "options": {"temperature": 0, "seed": 42, "num_ctx": 8192,
                                    "num_predict": 200}}
                if think is not None:
                    body["think"] = think
                score, detail = parse_judge(client.get("/api/generate", body).get("response", ""))
                check.update(score=None if score is None else round(score, 4),
                             detail=f"{judge}: {detail}")
            row["score"] = task_score(row["checks"]) if row["status"] == "ok" else 0.0
        run["judge"] = judge
        save(path, run)


# ---------------------------------------------------------------- report


def median(values) -> float | None:
    values = [value for value in values if value is not None]
    return round(statistics.median(values), 2) if values else None


def fmt(value, digits: int = 1) -> str:
    return "n/a" if value is None else f"{value:.{digits}f}"


def score_points(value: float | None) -> str:
    """Round nonnegative scores to whole points like the dashboard's Math.round."""
    return "n/a" if value is None else str(int(value * 100 + 0.5))


def cell(text) -> str:
    return (str(text).replace("|", "/").replace("\n", " ").replace("\r", " ")
            .replace("<", "&lt;").replace(">", "&gt;").replace("[", "&#91;"))


def repetitive_tail(text: str) -> bool:
    """Flag long repeated suffixes for review without stopping or changing a grade."""
    tail = text[-2048:].rstrip()
    if len(tail) < 384:
        return False
    for width in range(1, min(256, len(tail) // 6) + 1):
        copies = max(6, (384 + width - 1) // width)
        if tail.endswith(tail[-width:] * copies):
            return True
    return False


def reliability(run: dict) -> dict:
    """Measure score stability only on tasks with all requested repeats graded."""
    rows = run["results"]
    reps = run.get("settings", {}).get("reps", 1)
    groups = {}
    measured = []
    first = []
    latencies = []
    for (group, key, rep), item in attempt_index(run).items():
        if item["score"] is not None:
            groups.setdefault((group, key), {})[rep] = item["score"]
            if rep == 1:
                first.append(item["score"] == 1)
            if item["wall_s"] is not None:
                latencies.append(item["wall_s"])
            if item["decode_tokens"] is not None:
                measured.append(item)
    complete = [scores for scores in groups.values()
                if reps > 1 and set(scores) == set(range(1, reps + 1))]
    answers = [r["answer"] for r in rows if r.get("answer") and r["status"] == "ok"]
    programs = [c for row in rows if row["status"] == "ok" and not row.get("output_limit")
                and row.get("text", "").strip() for c in row["checks"] if c.get("type") == "program"]
    tokens = sum(item["decode_tokens"] for item in measured)
    completed = [r for r in rows if r["status"] == "ok" and r.get("text", "").strip()
                 and r.get("stop", "answered") == "answered" and not r.get("output_limit")]
    scored = [r for r in completed if r.get("score") is not None
              and all(c["score"] is not None for c in r["checks"])]
    return {
        "program_n": len(programs),
        "program_valid": sum("cases passed" in c["detail"] for c in programs),
        "program_correct": sum(c["score"] == 1 for c in programs),
        "answer_n": len(answers),
        "value_known": sum(a["value_match"] is not None for a in answers),
        "value_correct": sum(a["value_match"] is True for a in answers),
        "bare_answers": sum(a["bare"] for a in answers),
        "completed": len(completed), "attempted": len(rows),
        "completed_graded": len(scored),
        "completed_passed": sum(r["score"] == 1 for r in scored),
        "first_passes": sum(first), "first_graded": len(first),
        "first_wilson95": wilson95(sum(first), len(first)),
        "median_wall_s": median(latencies), "latency_n": len(latencies),
        "always_passed": sum(all(v == 1 for v in scores.values()) for scores in complete),
        "repeated": len(complete),
        "changed": sum(len(set(scores.values())) > 1 for scores in complete),
        "empty_replies": sum(row["status"] == "ok" and "text" in row and not row["text"].strip()
                             for row in rows),
        "thinking_seen": sum(row.get("thinking_chars", 0) > 0 for row in rows),
        "thinking_known": sum("thinking_chars" in row for row in rows),
        "clipped": sum(bool(row.get("output_limit")) for row in rows),
        "limits_known": sum(row.get("output_limit") is not None for row in rows),
        "loops": sum(row.get("stop") in ("turn_limit", "repeated_call") for row in rows),
        "repetitive": sum(bool(row.get("repetition")) for row in rows),
        "tokens": tokens if measured else None, "measured": len(measured),
        "passes_per_1k": round(1000 * sum(i["score"] == 1 for i in measured) / tokens, 2)
        if tokens else None,
    }


def grade_coverage(run: dict) -> dict:
    """Count full passes separately from transport errors and pending checks."""
    rows = run["results"]
    graded = [item for item in attempt_index(run).values() if item["score"] is not None]
    tools = [check for row in rows if row["status"] == "ok" for check in row["checks"]
             if check.get("type") == "tool_calls" and check["score"] is not None]
    planned = run["pack"].get("tasks", len(rows)) * run.get("settings", {}).get("reps", 1)
    return {"planned": planned, "graded": len(graded),
            "passed": sum(item["score"] == 1 for item in graded),
            "tool_checks": len(tools), "tool_passed": sum(c["score"] == 1 for c in tools)}


def question_splits(runs: list[dict]) -> dict[str, list[str]]:
    """Compare full passes on shared attempts, excluding missing or incomplete grades."""
    if len(runs) < 2:
        raise BenchError("Choose at least two runs")
    for run in runs[1:]:
        check_protocol(runs[0], run)
    indexes = [attempt_index(run) for run in runs]
    buckets = {"split": [], "all_pass": [], "none_pass": [], "excluded": []}
    for key in sorted(set().union(*indexes)):
        group, name, rep = key
        scores = [index.get(key, {}).get("score") for index in indexes]
        passes = scores.count(1)
        bucket = ("excluded" if None in scores else "all_pass" if passes == len(scores)
                  else "split" if passes else "none_pass")
        buckets[bucket].append(f"{group}/{name}#{rep}")
    return buckets


def summarize_run(run: dict) -> dict:
    """Group scores, overall score, and speed/VRAM figures for one model."""
    by_group: dict[str, list[float]] = {}
    for row in run["results"]:
        if row.get("score") is not None:
            by_group.setdefault(row["group"], []).append(row["score"])
    groups = {name: statistics.mean(scores) for name, scores in by_group.items()}
    rows = run["results"]
    sizes = [row["residency"] for row in rows if row.get("residency", {}).get("size")]
    return {
        **({"ifeval": summarize_ifeval(run)} if run["pack"].get("benchmark") == "ifeval" else {}),
        "coverage": grade_coverage(run),
        "reliability": reliability(run),
        "groups": groups,
        "overall": statistics.mean(groups.values()) if groups else None,
        "errors": sum(row["status"] == "error" for row in rows),
        "ttft_s": median(row.get("metrics", {}).get("ttft_s") for row in rows),
        "prefill_tps": median(row.get("metrics", {}).get("prefill_tps") for row in rows),
        "decode_tps": median(row.get("metrics", {}).get("decode_tps") for row in rows),
        "vram_gb": max((r["size_vram"] / 1e9 for r in sizes), default=None),
        "gpu_share": min((r["size_vram"] / r["size"] for r in sizes), default=None),
        "gpu_mem_mb": max((row["gpu_mem_mb"] for row in rows if row.get("gpu_mem_mb")),
                          default=None),
        "others": sorted({name for row in rows
                          for name in row.get("residency", {}).get("other_models", [])}),
    }


def render(runs: list[dict]) -> str:
    """Side-by-side Markdown report for one or more model runs."""
    runs = sorted(runs, key=lambda run: run["model"]["name"])
    summaries = [summarize_run(run) for run in runs]
    groups = sorted({group for summary in summaries for group in summary["groups"] if group != "ifeval"})
    packs = {(run["pack"]["name"], run["pack"]["sha256"][:12],
              run["pack"].get("selection_sha256") or "") for run in runs}
    runtimes = sorted({cell(run.get("runtime", "Ollama")) for run in runs})
    lines = ["# Real-task eval report", "", f"Runtime: {', '.join(runtimes)}", ""]
    timings = "Ollama" in runtimes
    if not timings:
        lines += ["These checks score answers only. Use Speed test for timings.", ""]
    for name, digest, selection in sorted(packs):
        lines.append(f"Pack: {name} (sha256 {digest})" +
                     (f". Selection: {selection[:12]}." if selection else ""))
    for run in runs:
        if (run["pack"]["name"] in ("reasoning-v3", *SHUFFLED_PACKS)
                and run["pack"].get("options")):
            options = run["pack"]["options"]
            lines.append(f"{cell(run['model']['name'])} requested "
                         f"{options['num_ctx']} context and {options['num_predict']} output tokens.")
    if len(packs) > 1:
        lines.append("Warning: these runs used different packs, so scores are not comparable.")
    lines += [f"Runs: {', '.join(sorted({run['run_id'] for run in runs}))}. "
              f"Thinking: {', '.join(sorted({str(run['settings']['think_policy']) for run in runs}))}. "
              f"Judge: {', '.join(sorted({run.get('judge') or 'off' for run in runs}))}.", "",
              "## Scores and speed" if timings else "## Scores", "",
              "Scores are 0 to 100. Overall is the mean of the group scores.", ""]
    header = ["Model", *groups, "Overall", "Errors"]
    if timings:
        lines += ["Speed figures are medians across tasks. TTFT excludes model load time. "
                  "VRAM is Ollama's resident size on GPU. A GPU share below 100% means "
                  "part of the model ran on the CPU.", ""]
        header += ["TTFT s", "Prefill tok/s", "Decode tok/s", "VRAM GB", "GPU share", "GPU used MiB"]
    lines += ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    for run, summary in zip(runs, summaries):
        share = summary["gpu_share"]
        official = summary.get("ifeval")
        values = [
            cell(run["model"]["name"]),
            *[score_points(summary["groups"].get(group)) for group in groups],
            "see IFEval" if official else score_points(summary["overall"]),
            str(summary["errors"]),
        ]
        if timings:
            values += [
                fmt(summary["ttft_s"], 2), fmt(summary["prefill_tps"]),
                fmt(summary["decode_tps"]), fmt(summary["vram_gb"], 1),
                "n/a" if share is None else f"{share:.0%}", fmt(summary["gpu_mem_mb"], 0),
            ]
        lines.append("| " + " | ".join(values) + " |")
    lines += ["", "## Graded coverage", "",
              "Full passes require every scored check to pass. Pending grades and runtime "
              "errors are excluded here. Overall group credit above counts errors as zero.", "",
              "| Model | Graded / planned | Full passes / graded | Tool checks passed |",
              "|---|---|---|---|"]
    for run, summary in zip(runs, summaries):
        c = summary["coverage"]
        tools = f"{c['tool_passed']}/{c['tool_checks']}" if c["tool_checks"] else "n/a"
        lines.append(f"| {cell(run['model']['name'])} | {c['graded']}/{c['planned']} | "
                     f"{c['passed']}/{c['graded']} | {tools} |")
    lines += ["", "## Completion and accuracy", "",
              "Completion requires a visible answer without known clipping or a tool stop. "
              "Conditional accuracy excludes incomplete replies and pending grades. "
              "Keep the full pass count above alongside it.", ""]
    for run, summary in zip(runs, summaries):
        r = summary["reliability"]
        accuracy = (f"{r['completed_passed']}/{r['completed_graded']}"
                    if r["completed_graded"] else "n/a")
        lines.append(f"- {cell(run['model']['name'])} completed "
                     f"{r['completed']}/{r['attempted']} attempts. "
                     f"Full passes among completed grades {accuracy}.")
        if r["answer_n"]:
            lines.append(f"  - Single-value replies: {r['value_correct']} correct values, "
                         f"{r['value_known']} recognized, {r['bare_answers']} in the requested "
                         f"format, {r['answer_n']} complete. Strict grades unchanged.")
    lines += ["", "## Measurement coverage", "",
              "First-attempt 95% Wilson intervals assume independent binary items. "
              "These fixed tasks are not a random sample. Repeats do not increase the sample size.",
              "Time sums client chat calls per graded attempt, excluding warm-up. "
              "Output tokens include thinking where reported.", "",
              "| Model | First passes | Interval | All repeats passed | Median s (n) | "
              "Output tokens (n) | Clipped / known | Empty replies | Thinking seen / known |",
              "|---|---|---|---|---|---|---|---|---|"]
    for run, summary in zip(runs, summaries):
        info = summary["reliability"]
        bounds = info["first_wilson95"]
        interval = f"{bounds[0]:.1%} to {bounds[1]:.1%}" if bounds else "n/a"
        repeated = (f"{info['always_passed']}/{info['repeated']}" if info["repeated"] else "n/a")
        wall = f"{info['median_wall_s']:.2f} ({info['latency_n']})" if info["latency_n"] else "n/a"
        tokens = f"{info['tokens']} ({info['measured']})" if info["measured"] else "n/a"
        clipped = f"{info['clipped']}/{info['limits_known']}" if info["limits_known"] else "n/a"
        thinking = (f"{info['thinking_seen']}/{info['thinking_known']}"
                    if info["thinking_known"] else "n/a")
        lines.append(f"| {cell(run['model']['name'])} | {info['first_passes']}/"
                     f"{info['first_graded']} | {interval} | {repeated} | {wall} | {tokens} | "
                     f"{clipped} | {info['empty_replies']} | {thinking} |")
    if len(runs) > 1:
        try:
            buckets = question_splits(runs)
        except BenchError as exc:
            lines += ["", f"Question comparison unavailable. {cell(exc)}"]
        else:
            lines += ["", "## Matched attempts", "",
                      "At least one model passed and one missed on "
                      f"{len(buckets['split'])} attempts. All passed on "
                      f"{len(buckets['all_pass'])}, none passed on {len(buckets['none_pass'])}. "
                      f"Excluded {len(buckets['excluded'])} missing or incomplete pairs.", ""]
            lines.extend(f"- {cell(name)}" for name in buckets["split"])
    if any("ifeval" in summary for summary in summaries):
        lines += ["", "## IFEval instruction following", "",
                  "Prompt accuracy requires every instruction in a prompt to pass. "
                  "Instruction accuracy weights each instruction equally. "
                  "Partial coverage is calculated over scored responses only.", "",
                  "| Model | Prompts scored | Prompt strict | Instruction strict | Prompt loose | Instruction loose | Output limit |",
                  "|---|---|---|---|---|---|---|"]
        for run, summary in zip(runs, summaries):
            stats = summary.get("ifeval")
            if stats is None:
                continue
            accuracy = [fmt(None if stats[key] is None else stats[key] * 100, 1) + "%"
                        if stats[key] is not None else "n/a" for key in
                        ("prompt_strict", "instruction_strict", "prompt_loose", "instruction_loose")]
            clipped = sum(row.get("output_limit", False) for row in run["results"])
            lines.append("| " + " | ".join([cell(run["model"]["name"]),
                         f"{stats['scored']}/{stats['planned']}", *accuracy, str(clipped)]) + " |")
            lines += ["", f"Upstream grader revision: `{run['pack']['revision']}`. "
                      f"Scoring protocol: `{run['pack'].get('scoring', 'unversioned')}`. "
                      f"Generation settings: `{json.dumps(run['pack']['options'], sort_keys=True)}`.", ""]
    for run, summary in zip(runs, summaries):
        if summary["others"]:
            lines.append(f"\nWarning: {', '.join(summary['others'])} also loaded during the "
                         f"{run['model']['name']} run. Its speed and VRAM figures may be off.")
    lines += ["", "## Per task", "",
              ("Each cell shows score, TTFT seconds, decode tok/s and failed checks."
               if timings else "Each cell shows the score and any failed checks."), "",
              "| Task | Group | " + " | ".join(cell(run["model"]["name"]) for run in runs) + " |",
              "|---|---|" + "---|" * len(runs)]
    order = []
    for run in runs:
        for row in run["results"]:
            if (row["group"], row["id"]) not in order:
                order.append((row["group"], row["id"]))
    for group, task_id in sorted(order):
        cells = []
        for run in runs:
            rows = [row for row in run["results"] if row["id"] == task_id]
            if not rows:
                cells.append("not run")
                continue
            if any(row["status"] == "error" for row in rows):
                cells.append("error: " + cell(rows[0].get("error", ""))[:60])
                continue
            scores = [row["score"] for row in rows if row["score"] is not None]
            metrics = [row.get("metrics", {}) for row in rows]
            text = score_points(statistics.mean(scores) if scores else None)
            if timings:
                text += (f", {fmt(median(m.get('ttft_s') for m in metrics), 2)}s, "
                         f"{fmt(median(m.get('decode_tps') for m in metrics), 0)} t/s")
            failed = [f"{check['name']}: {check['detail']}" for check in rows[0]["checks"]
                      if check["score"] is not None and check["score"] < 1]
            if failed:
                text += "; " + "; ".join(failed)[:90]
            cells.append(cell(text))
        lines.append(f"| {task_id} | {group} | " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


def attempt_index(run: dict) -> dict[tuple[str, str, int], dict]:
    """Keep only comparison evidence, excluding answers and free-form diagnostics."""
    index = {}
    for row in run["results"]:
        key = (row["group"], row["id"], row.get("rep", 1))
        if key in index:
            raise BenchError(f"Duplicate attempt: {key}")
        checks = row["checks"]
        metrics = row.get("metrics", {})
        status = row["status"]
        score = row["score"]
        if score is not None and (type(score) not in (int, float) or not 0 <= score <= 1):
            raise BenchError(f"Invalid score for attempt: {key}")
        if status == "ok" and (score is None or any(c["score"] is None for c in checks)):
            status = "unscored"
        index[key] = {
            "status": status, "score": score if status == "ok" else None,
            "failed": [c["name"] for c in checks if c["score"] is not None and c["score"] < 1],
            "empty_reply": status == "ok" and "text" in row and not row["text"].strip(),
            "repetition": row.get("repetition"),
            "stop": row.get("stop"), "output_limit": row.get("output_limit"),
            "decode_tokens": metrics.get("decode_tokens"), "wall_s": metrics.get("wall_s"),
        }
    return index


def check_protocol(baseline: dict, candidate: dict) -> tuple[str, ...]:
    """Require compatible packs and grading protocols across every comparison."""
    keys = ("sha256", "benchmark", "revision", "selection_sha256", "scoring", "options")
    pack = baseline["pack"]
    if not pack.get("sha256"):
        raise BenchError("Missing pack sha256")
    for key in keys:
        if pack.get(key) != candidate["pack"].get(key):
            raise BenchError(f"Cannot compare runs with missing or different {key}")
    if (pack.get("name") in SHUFFLED_PACKS and
            baseline["settings"].get("seeds") != candidate["settings"].get("seeds")):
        raise BenchError("Paired evaluation requires the same seeds")
    if baseline.get("judge") != candidate.get("judge"):
        raise BenchError("Cannot compare runs with different judges")
    return keys


def compare_runs(baseline: dict, candidate: dict) -> dict:
    """Pair saved attempts without treating errors or incomplete grades as losses."""
    keys = check_protocol(baseline, candidate)
    pack = baseline["pack"]
    before, after = attempt_index(baseline), attempt_index(candidate)
    counts = dict(improved=0, regressed=0, tied=0, excluded=0)
    attempts = []
    for key in sorted(before.keys() | after.keys()):
        left, right = before.get(key), after.get(key)
        outcome = "excluded"
        if left and right and left["score"] is not None and right["score"] is not None:
            delta = right["score"] - left["score"]
            outcome = "improved" if delta > 0 else "regressed" if delta < 0 else "tied"
        counts[outcome] += 1
        attempts.append({"group": key[0], "id": key[1], "rep": key[2], "outcome": outcome,
                         "baseline": left, "candidate": right})
    result = {"pack": {k: pack[k] for k in keys if k in pack}, "counts": counts,
              "attempts": attempts}
    for side, run in (("baseline", baseline), ("candidate", candidate)):
        result[side] = {"run_id": run["run_id"], "model": run["model"]["name"],
                        "runtime": run.get("runtime", "Ollama"), "judge": run.get("judge"),
                        "think_sent": run.get("settings", {}).get("think_sent")}
    return result


def load_runs(paths: list[Path]) -> list[dict]:
    files = []
    for path in paths:
        files += sorted(path.glob("*.json")) if path.is_dir() else [path]
    runs = [json.loads(file.read_text(encoding="utf-8")) for file in files]
    runs = [run for run in runs if isinstance(run, dict) and run.get("schema") == SCHEMA]
    if not runs:
        raise BenchError("No task-eval result files found")
    return runs


# ---------------------------------------------------------------- CLI


def command_check(args) -> int:
    pack = load_pack(args.pack, args.groups, args.tasks)
    print(f"{pack['name']}: {len(pack['tasks'])} tasks, sha256 {pack['sha256'][:12]}")
    for task in pack["tasks"]:
        size = len(task.get("system", "")) + len(task["prompt"])
        print(f"  {task['group']:<10} {task['id']:<28} checks={len(task['checks'])} "
              f"num_ctx={task['options']['num_ctx']} prompt~{size // 4} tokens"
              f"{' tools=' + str(len(task['tools'])) if task.get('tools') else ''}")
    return 0


def command_run(args) -> int:
    if args.reps < 1:
        raise BenchError("Choose at least one repetition")
    if args.ifeval:
        if args.groups or args.tasks or args.judge or args.reps != 1:
            raise BenchError("IFEval uses its fixed prompt selection and one response per prompt.")
        pack = load_ifeval(args.ifeval, args.out / ".ifeval-tokenizer")
    else:
        pack = load_pack(args.pack, args.groups, args.tasks)
    client = Ollama(args.url, args.timeout)
    if args.judge:
        judge_family = model_family(args.judge)
        clash = [name for name in args.model if model_family(name) == judge_family]
        if clash:
            raise BenchError(f"Judge {args.judge} is the same family as {clash}. "
                             "Pick a judge from a different model family.")
        resolve_model(client, args.judge)
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    local = urlsplit(client.url).hostname in ("127.0.0.1", "localhost", "::1")
    with local_job(0, "LLM Bench hardware") if local else nullcontext():
        folder = args.out / run_id
        folder.mkdir(parents=True)
        paths = [run_model(client, pack, name, folder, args) for name in args.model]
        if args.judge:
            judge_run(client, args.judge, pack, paths)
    report = render(load_runs(paths))
    (folder / "report.md").write_text(report, encoding="utf-8")
    sys.stdout.write(report)
    LOG.info("Saved %s", folder.resolve())
    return 0


def command_compare(args: argparse.Namespace) -> int:
    """Write a local comparison to stdout without touching the saved runs."""
    try:
        if not args.baseline.is_file() or not args.candidate.is_file():
            raise BenchError("Compare requires two saved run JSON files")
        baseline, candidate = load_runs([args.baseline, args.candidate])
        result = compare_runs(baseline, candidate)
        sys.stdout.write(json.dumps(result, indent=2, allow_nan=False) + "\n")
    except (ValueError, KeyError, AttributeError, TypeError) as exc:
        raise BenchError(f"Invalid saved run: {exc}") from exc
    return 0


def command_audit(args: argparse.Namespace) -> int:
    """Replay grades, validate measurements and flag questions for review."""
    try:
        pack = (context_pack(str(args.pack)) if str(args.pack) in WINDOWS
                else load_pack(args.pack, args.groups, args.tasks))
        runs = [run for path in args.paths for run in load_runs([path])]
        reports = [verify_run(pack, run) for run in runs]
        result = {"runs": reports}
        if len(runs) > 1:
            for run in runs[1:]:
                check_protocol(runs[0], run)
                if (run["settings"] != runs[0]["settings"]
                        or run.get("runtime") != runs[0].get("runtime")):
                    raise BenchError("Calibrate runs with the same runtime and settings")
            identities = [r["model"].get("digest") or r["model"]["name"] for r in runs]
            if len(set(identities)) != len(runs):
                raise BenchError("Calibration needs distinct models")
            result["questions"] = calibrate(pack, runs)
        sys.stdout.write(json.dumps(result, indent=2, allow_nan=False) + "\n")
        return int(any(r["errors"] or r["missing"] for r in reports))
    except (KeyError, ValueError, TypeError, AttributeError, OverflowError) as exc:
        raise BenchError(f"Invalid saved run or pack: {exc}") from exc


def calibrate(pack: dict, runs: list[dict]) -> list[dict]:
    """Describe pass patterns without dropping hard questions or pooling repeats."""
    indexes = [attempt_index(run) for run in runs]
    reps = runs[0]["settings"]["reps"]
    items = []
    for task in pack["tasks"]:
        key = task["group"], task["id"]
        passes = []
        for index in indexes:
            scores = [index.get((*key, rep), {}).get("score") for rep in range(1, reps + 1)]
            passes.append(None if None in scores else scores.count(1))
        if None in passes:
            label = "incomplete"
        elif any(0 < n < reps for n in passes):
            label = "unstable"
        elif min(passes) == reps:
            label = "all_pass"
        elif max(passes) == 0:
            label = "none_pass"
        else:
            label = "split"
        items.append({"id": key[1], "group": key[0], "passes": passes,
                      "reps": reps, "pattern": label})
    return items


def command_report(args) -> int:
    report = render(load_runs(args.paths))
    if len(args.paths) == 1 and args.paths[0].is_dir():
        (args.paths[0] / "report.md").write_text(report, encoding="utf-8")
    sys.stdout.write(report)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    groups = lambda text: set(text.split(","))  # noqa: E731

    check = sub.add_parser("check", help="Validate a pack and list its tasks")
    check.add_argument("--pack", type=Path, required=True)
    check.add_argument("--groups", type=groups, help="Comma-separated groups to include")
    check.add_argument("--tasks", type=groups, help="Comma-separated task ids to include")

    run = sub.add_parser("run", help="Run a pack against one or more models")
    selection = run.add_mutually_exclusive_group(required=True)
    selection.add_argument("--pack", type=Path, help="Task pack folder")
    selection.add_argument("--ifeval", choices=("pilot", "full"),
                           help="Score the published IFEval prompts with the upstream grader")
    run.add_argument("--model", action="append", required=True,
                     help="Installed Ollama model tag; repeat to compare models")
    run.add_argument("--groups", type=groups, help="Comma-separated groups to include")
    run.add_argument("--tasks", type=groups, help="Comma-separated task ids to include")
    run.add_argument("--url", default="http://127.0.0.1:11434", help="Ollama base URL")
    run.add_argument("--out", type=Path, default=Path("results") / "tasks")
    run.add_argument("--reps", type=int, default=1, help="Repetitions per task")
    run.add_argument("--think", choices=("off", "on", "default", "off-matched", *BUDGETS), default="off",
                     help="Use on-4k, on-8k or on-16k with intermediate, reasoning96 or advanced")
    run.add_argument("--judge", help="Optional judge model for 'judge' checks; other family")
    run.add_argument("--timeout", type=float, default=1800, help="Seconds per request")
    run.add_argument("--keep-loaded", action="store_true", help="Do not unload after each model")

    report = sub.add_parser("report", help="Render a report from saved runs")
    report.add_argument("paths", type=Path, nargs="+", help="Run folders or result JSON files")

    compare = sub.add_parser("compare", help="Compare two saved task runs offline as JSON")
    compare.add_argument("baseline", type=Path)
    compare.add_argument("candidate", type=Path)

    audit = sub.add_parser("audit", help="Verify saved deterministic grades against a local pack")
    audit.add_argument("--pack", type=Path, required=True)
    audit.add_argument("--groups", type=groups)
    audit.add_argument("--tasks", type=groups)
    audit.add_argument("paths", type=Path, nargs="+")

    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    try:
        return {"check": command_check, "run": command_run, "report": command_report,
                "compare": command_compare, "audit": command_audit}[args.command](args)
    except (BenchError, PackError, OSError) as exc:
        LOG.error("%s", exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
