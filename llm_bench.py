"""Run or replay a local model performance benchmark."""

import argparse
from base64 import b64encode
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from errno import EACCES, EAGAIN
from hashlib import sha256
from http.client import HTTPConnection, HTTPException, HTTPResponse
import json
import logging
from pathlib import Path
import platform
import sys
from threading import Event
import time
from uuid import uuid4

from bench_hardware import read_hardware
import bench_compatible
import bench_lm_studio
from bench_presets import (
    COLD, COMPATIBLE, DEEP, LM_STUDIO, PRESETS, SHORT, TOPICS, VISION, short_prompt, thinking_request,
)
from bench_report import FIELDS, SCHEMA_VERSION, has_generation_counters, render, summarize
from bench_runtime import BenchError, replace_checkpoint


VISION_CHART = Path(__file__).with_name("web") / "vision-chart.png"
LOG = logging.getLogger(__name__)


@contextmanager
def local_job(port: int, runtime: str = "Ollama") -> Iterator[None]:
    """Keep this user's LLM Bench runs and downloads from sharing a runtime instance."""
    lock_dir = Path.home() / ".llm-bench"
    lock_dir.mkdir(mode=0o700, exist_ok=True)
    with (lock_dir / f"{runtime.lower().replace(' ', '-')}-{port}.lock").open("a+b") as lock:
        try:
            if sys.platform == "win32":
                import msvcrt

                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno not in (EACCES, EAGAIN):
                raise
            message = ("Another LLM Bench test is already running on this computer"
                       if port == 0 else f"Another LLM Bench job is using this {runtime} instance")
            raise BenchError(message) from exc
        yield


@contextmanager
def ollama_request(port: int, path: str, body: dict | None = None, *,
                   timeout: float | None = None) -> Iterator[HTTPResponse]:
    """Open an HTTP request directly to the local runtime."""
    if timeout is None:
        timeout = 180 if path in ("/api/generate", "/api/pull") else 5
    connection = HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        if body is None:
            connection.request("GET", path)
        else:
            connection.request("POST", path, json.dumps(body), {"Content-Type": "application/json"})
        with connection.getresponse() as response:
            if response.status != 200:
                raise BenchError(f"Ollama {path} returned HTTP {response.status}")
            yield response
    except TimeoutError as exc:
        raise BenchError(f"Ollama {path} timed out") from exc
    except (OSError, HTTPException, ValueError) as exc:
        raise BenchError(f"Ollama {path} connection or response failed") from exc
    finally:
        connection.close()


def read_object(payload: bytes) -> dict:
    """Parse an Ollama JSON object without retaining its generated content."""
    result = json.loads(payload)
    if not isinstance(result, dict):
        raise BenchError("Ollama returned an unexpected JSON value")
    if "error" in result:
        raise BenchError("Ollama reported a request error")
    return result


def metadata(port: int, path: str, body: dict | None = None) -> dict:
    """Read one JSON metadata response."""
    with ollama_request(port, path, body) as response:
        return read_object(response.read())


def installed_models(port: int) -> list[dict]:
    """List installed models that could be benchmarked locally."""
    models = metadata(port, "/api/tags").get("models") or []
    return [row for row in models if row.get("name") and row.get("digest")
            and not row["name"].lower().endswith(("-cloud", ":cloud"))
            and not (row.get("remote_model") or row.get("remote_host"))
            and (not row.get("capabilities") or "completion" in row["capabilities"])]


def local_model(port: int, name: str) -> dict:
    """Resolve a single installed local text-generation model and its digest."""
    entry = next((row for row in installed_models(port)
                  if row["name"] in (name, f"{name}:latest")), None)
    if not entry:
        raise BenchError("Choose an installed local text model. Run ollama list or ollama pull.")
    name = entry["name"]
    show = metadata(port, "/api/show", {"model": name})
    if show.get("remote_model") or show.get("remote_host"):
        raise BenchError("Choose a local model for this hardware benchmark")
    if show.get("capabilities") and "completion" not in show["capabilities"]:
        raise BenchError("Choose a model with text generation capability")
    details = entry.get("details") or {}
    configuration = {
        field: sha256(value.encode("utf-8")).hexdigest()
        for field in ("parameters", "template", "system", "renderer", "parser", "template_source")
        if isinstance(value := show.get(field), str)
    }
    return {"name": name, "digest": entry["digest"],
            "package_bytes": entry.get("size"),
            "quantization": details.get("quantization_level"),
            "capabilities": show.get("capabilities"), "thinking": show.get("thinking"),
            "configuration_sha256": configuration}


def observe_residency(port: int, name: str) -> dict:
    """Capture Ollama residency after the timed interval, if available."""
    try:
        models = metadata(port, "/api/ps").get("models") or []
    except BenchError:
        return {}
    entry = next((row for row in models if row.get("name") == name), {})
    return {key: entry[key] for key in ("size", "size_vram", "context_length", "digest")
            if key in entry}


def run_trial(
    port: int, model: dict, index: int, preset: dict, *, capture_answer: bool = True,
) -> dict:
    """Stream one fixed prompt and preserve raw server and client timings."""
    phase = "measure" if index else "cold" if preset["id"] == COLD else "warmup"
    prompt = short_prompt(index)
    image = None
    if preset["id"] == DEEP:
        notes = "\n".join(
            f"{topic} route {route}: {route + section} km, "
            f"{35 + route * 20 + section * 8} minutes, "
            f"{('woodland', 'meadow', 'riverbank')[route % 3]} terrain."
            for section, topic in enumerate(TOPICS) for route in range(1, 7)
        )
        prompt = (
            f"{TOPICS[index]}\n\nUse these fictional route records to write a detailed trip plan. "
            f"Choose routes for three groups with different walking speeds, explain the tradeoffs, "
            f"and summarize the terrain and timing. Aim for 500 words.\n\n{notes}"
        )
    elif preset["id"] == VISION:
        prompt = (
            f"{TOPICS[index]} exhibit. Describe the chart in the image. Name the colors in order "
            "from left to right, identify the tallest and shortest bars, and explain how their "
            "heights compare. Use complete sentences and only information visible in the image."
        )
        image = VISION_CHART.read_bytes()
    options = dict(preset["options"])
    if phase == "warmup":
        options["num_predict"] = preset["warmup_num_predict"]
    client = {"first_text_ns": None, "first_thinking_ns": None, "elapsed_ns": None}
    trial = {"index": index, "phase": phase, "status": "error", "client": client,
             "prompt_sha256": sha256(prompt.encode()).hexdigest(), "ollama": {}, "residency": {}}
    body = {"model": model["name"], "prompt": prompt, "stream": True,
            "keep_alive": preset["keep_alive"], "options": options}
    if image is not None:
        body["images"] = [b64encode(image).decode("ascii")]
        trial["image_sha256"] = sha256(image).hexdigest()
    if preset.get("think_requested") is not None:
        body["think"] = preset["think_requested"]
    started = None
    preview = ""
    try:
        if preset["id"] == COLD:
            residents = metadata(port, "/api/ps").get("models")
            if not isinstance(residents, list) or any(
                not isinstance(row, dict) for row in residents
            ):
                raise BenchError("Could not verify Ollama residency before the request")
            matched = any(row.get("digest") == model["digest"] for row in residents)
            trial["resident_before"] = {"model_count": len(residents), "target": matched}
            if phase == "cold" and residents:
                raise BenchError(
                    "Startup test needs an empty Ollama model list. Wait for idle unload."
                )
            if phase == "measure" and (not matched or len(residents) != 1):
                raise BenchError("Selected model was not the only resident before the warm request")
        started = time.monotonic_ns()
        with ollama_request(port, "/api/generate", body) as response:
            for line in response:
                arrived = time.monotonic_ns() - started
                if not line.strip():
                    continue
                frame = read_object(line)
                if frame.get("remote_model") or frame.get("remote_host"):
                    raise BenchError("Ollama reported upstream inference")
                for channel, event in (("response", "first_text_ns"),
                                       ("thinking", "first_thinking_ns")):
                    chunk = frame.get(channel)
                    if client[event] is None and isinstance(chunk, str) and chunk.strip():
                        client[event] = arrived
                    if capture_answer and phase == "measure" and channel == "response":
                        if isinstance(chunk, str) and len(preview) < 480:
                            preview += (chunk if preview else chunk.lstrip())[:480 - len(preview)]
                if frame.get("done") is True:
                    client["elapsed_ns"] = arrived
                    trial["ollama"] = {key: frame[key] for key in FIELDS if key in frame}
                    break
            else:
                raise BenchError("Ollama stream ended before its final frame")

        final = trial["ollama"]
        if not has_generation_counters(final):
            raise BenchError("Ollama finished without valid generation counters")
        trial["residency"] = observe_residency(port, model["name"])
        observed_digest = trial["residency"].get("digest")
        if observed_digest and observed_digest != model["digest"]:
            raise BenchError("Ollama reported a different loaded model digest")
        trial["status"] = "complete"
        if preview.strip():
            trial["answer_excerpt"] = preview.strip()
    except KeyboardInterrupt:
        trial["status"] = "cancelled"
    except BenchError as exc:
        trial["error"] = str(exc)
    if client["elapsed_ns"] is None and started is not None:
        client["elapsed_ns"] = time.monotonic_ns() - started
    return trial


def save_result(folder: Path, run: dict) -> bytes:
    """Replace the JSON checkpoint atomically after each completed attempt."""
    run["summary"] = summarize(run)
    pending = folder / "result.json.tmp"
    payload = (json.dumps(run, indent=2) + "\n").encode()
    pending.write_bytes(payload)
    replace_checkpoint(pending, folder / "result.json")
    return payload


def benchmark(
    name: str, port: int, output: Path, *, run_id: str | None = None,
    on_checkpoint: Callable[[bytes], None] | None = None,
    stop: Event | None = None, preset_id: str = SHORT,
) -> Path:
    """Capture a run and write both report formats into a new run folder."""
    identifier = run_id or uuid4().hex
    preset = dict(PRESETS[preset_id])
    folder = output / identifier
    folder.mkdir(parents=True)
    run = {
        "schema_version": SCHEMA_VERSION, "run_id": identifier, "status": "running",
        "started_at": datetime.now(timezone.utc).isoformat(), "model": {"name": name},
        "platform": f"{platform.system()} {platform.release()} {platform.machine()}",
        "preset": preset, "trials": [],
    }
    def checkpoint() -> None:
        """Persist progress and publish a copy to an optional observer."""
        payload = save_result(folder, run)
        if on_checkpoint:
            on_checkpoint(payload)

    checkpoint()
    try:
        if preset_id == LM_STUDIO:
            port = bench_lm_studio.PORT
        with local_job(0, "LLM Bench hardware"), local_job(
            port, {LM_STUDIO: "LM Studio", COMPATIBLE: "Compatible"}.get(preset_id, "Ollama"),
        ):
            run["host_hardware"] = read_hardware()
            if preset_id == COMPATIBLE:
                preset["runtime"] = bench_compatible.runtime(port, name)
                if preset["runtime"] == "llama.cpp":
                    preset["think_requested"] = False
            elif preset_id == LM_STUDIO:
                selected = bench_lm_studio.models().get(name)
                if selected is None:
                    raise BenchError("Choose a downloaded LM Studio language model.")
                run["model"] = selected
                if selected.get("can_disable_reasoning"):
                    preset["thinking"] = "prefer-off"
                    preset["think_requested"] = False
            else:
                run["ollama_version"] = metadata(port, "/api/version").get("version")
                run["model"] = local_model(port, name)
            if preset_id == VISION and "vision" not in (run["model"]["capabilities"] or []):
                raise BenchError("Choose a model that Ollama lists as supporting images.")
            if preset_id != LM_STUDIO and preset["thinking"] == "prefer-off":
                preset["think_requested"] = thinking_request(run["model"])
            capture_answer = True
            for index in range(preset["repetitions"] + 1):
                if stop and stop.is_set():
                    raise KeyboardInterrupt
                label = f"trial {index}/{preset['repetitions']}" if index else (
                    "startup" if preset_id == COLD else "warm-up"
                )
                LOG.info("Running %s", label)
                if preset_id == COMPATIBLE:
                    trial = bench_compatible.run_trial(port, run["model"], index, preset,
                                                       capture_answer)
                elif preset_id == LM_STUDIO:
                    trial = bench_lm_studio.run_trial(
                        run["model"], index, preset, capture_answer=capture_answer,
                    )
                    if index and trial["status"] == "complete" and (
                        trial["model_instance_id"] != run["trials"][0]["model_instance_id"]
                    ):
                        trial.update(status="error", error="LM Studio changed model instances.")
                else:
                    trial = run_trial(
                        port, run["model"], index, preset, capture_answer=capture_answer,
                    )
                capture_answer = capture_answer and "answer_excerpt" not in trial
                run["trials"].append(trial)
                checkpoint()
                if trial["status"] == "cancelled":
                    raise KeyboardInterrupt
                if index == 0 and trial["status"] != "complete":
                    if preset_id == COLD:
                        raise BenchError(trial.get("error") or "Startup trial failed")
                    raise BenchError("Warm-up failed. See the trial details.")
                if preset_id in (COMPATIBLE, LM_STUDIO) and trial["status"] == "error":
                    break
                if preset_id == COLD and trial["client"]["elapsed_ns"] is None:
                    break
            completed = run["summary"]["completed"]
            run["status"] = ("complete" if completed == preset["repetitions"] else
                             "partial" if completed or preset_id == COLD else "failed")
    except KeyboardInterrupt:
        run["status"] = "cancelled"
    except BenchError as exc:
        run.update(status="failed", error=str(exc))
    checkpoint()
    (folder / "summary.md").write_bytes(render(run).encode())
    return folder


def replay_result(path: Path) -> str:
    """Verify saved statistics against trial observations and return the report."""
    run = json.loads(path.read_text(encoding="utf-8"))
    summary = summarize(run)
    if summary != run.get("summary"):
        raise ValueError("Saved statistics disagree with the raw measurements")
    return render(run, summary=summary)


def main() -> int:
    """Run the benchmark or verify and regenerate an existing report."""
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--model", help="One installed local model tag from ollama list")
    mode.add_argument("--replay", type=Path, help="Recompute the summary from result.json")
    parser.add_argument("--port", type=int, default=11434, help="Local Ollama port")
    parser.add_argument("--out", type=Path, default=Path("results") / "short-v1",
                        help="Parent directory for new runs")
    parser.add_argument("--preset", choices=PRESETS, default=SHORT, help="Benchmark protocol")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    try:
        if args.replay:
            sys.stdout.write(replay_result(args.replay))
            LOG.info("Verified the saved statistics against the raw observations")
            return 0
        folder = benchmark(args.model, args.port, args.out, preset_id=args.preset)
        run = json.loads((folder / "result.json").read_text(encoding="utf-8"))
        LOG.info("Run %s. Reports: %s", run["status"], folder.resolve())
        return {"complete": 0, "cancelled": 130}.get(run["status"], 1)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        LOG.error("%s", exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
