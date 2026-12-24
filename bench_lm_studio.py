"""Read model inventory and native streaming measurements from local LM Studio."""

from collections.abc import Iterator
from contextlib import contextmanager
from hashlib import sha256
from http.client import HTTPConnection, HTTPException, HTTPResponse
import json
from math import isfinite
import time

from bench_presets import short_prompt
from bench_runtime import BenchError


PORT = 1234
STATS = (
    "input_tokens", "total_output_tokens", "reasoning_output_tokens", "tokens_per_second",
    "time_to_first_token_seconds", "model_load_time_seconds",
)
MAX_EVENT_BYTES = 1024 ** 2


@contextmanager
def request(path: str, body: dict | None = None) -> Iterator[HTTPResponse]:
    """Connect directly to the default loopback port without following redirects."""
    connection = HTTPConnection("127.0.0.1", PORT, timeout=180 if body else 5)
    try:
        if body is None:
            connection.request("GET", path)
        else:
            connection.request("POST", path, json.dumps(body), {"Content-Type": "application/json"})
        with connection.getresponse() as response:
            if response.status == 401:
                raise BenchError("This LM Studio server requires authentication.")
            if response.status != 200:
                raise BenchError(f"LM Studio returned HTTP {response.status}.")
            yield response
    except (OSError, HTTPException, ValueError) as exc:
        raise BenchError("Could not read the local LM Studio server on port 1234.") from exc
    finally:
        connection.close()


def models() -> dict[str, dict]:
    """List local language model files and preserve reported quantization."""
    with request("/api/v1/models") as response:
        entries = native_object(response.read(4 * MAX_EVENT_BYTES)).get("models")
    if not isinstance(entries, list):
        raise BenchError("LM Studio did not return a native model inventory.")
    result = {}
    for entry in entries:
        if not isinstance(entry, dict) or entry.get("type") != "llm":
            continue
        key = entry.get("key")
        if not isinstance(key, str) or not key or entry.get("format") not in ("gguf", "mlx"):
            continue
        quantization = entry.get("quantization")
        caps = entry.get("capabilities")
        reasoning = caps.get("reasoning") if isinstance(caps, dict) else None
        options = reasoning.get("allowed_options") if isinstance(reasoning, dict) else None
        result[key] = {
            "can_disable_reasoning": isinstance(options, list) and "off" in options,
            "name": key,
            "quantization": quantization.get("name") if isinstance(quantization, dict) else None,
        }
    return result


def native_object(payload: bytes) -> dict:
    """Reject invalid native messages before using their fields."""
    data = json.loads(payload)
    if not isinstance(data, dict) or "error" in data:
        raise BenchError("LM Studio returned an invalid response or inference error.")
    return data


def events(response: HTTPResponse) -> Iterator[dict]:
    """Yield native SSE objects when an entire event has arrived."""
    data: list[bytes] = []
    size = 0
    while line := response.readline(MAX_EVENT_BYTES + 1):
        size += len(line)
        if size > MAX_EVENT_BYTES:
            raise BenchError("LM Studio returned an oversized event.")
        if not line.strip():
            if data:
                yield native_object(b"\n".join(data))
                data.clear()
            size = 0
        elif line.startswith(b"data:"):
            data.append(line[5:].strip())


def run_trial(
    model: dict, index: int, preset: dict, *, capture_answer: bool,
) -> dict:
    """Capture client latency and retain native statistics without inventing decode timing."""
    input_text = short_prompt(index)
    options = preset["options"]
    body = {
        "model": model["name"], "input": input_text, "store": False, "stream": True,
        "context_length": options["num_ctx"], "temperature": options["temperature"],
        "max_output_tokens": options["num_predict"] if index else preset["warmup_num_predict"],
    }
    if preset.get("think_requested") is False:
        body["reasoning"] = "off"
    client = {"first_text_ns": None, "first_thinking_ns": None, "elapsed_ns": None}
    trial = {
        "index": index, "phase": "measure" if index else "warmup", "status": "error",
        "client": client, "lm_studio": {}, "ollama": {}, "residency": {},
        "prompt_sha256": sha256(input_text.encode()).hexdigest(),
    }
    preview = ""
    started = time.monotonic_ns()
    try:
        with request("/api/v1/chat", body) as response:
            for frame in events(response):
                arrived = time.monotonic_ns() - started
                event = frame.get("type")
                if event == "error":
                    raise BenchError("LM Studio reported an inference error.")
                if event in ("message.delta", "reasoning.delta"):
                    text = frame.get("content")
                    timestamp = "first_text_ns" if event == "message.delta" else "first_thinking_ns"
                    if isinstance(text, str) and text.strip() and client[timestamp] is None:
                        client[timestamp] = arrived
                    if index and capture_answer and timestamp == "first_text_ns":
                        if isinstance(text, str) and len(preview) < 480:
                            preview += (text if preview else text.lstrip())[:480 - len(preview)]
                elif event == "chat.end":
                    result = frame.get("result")
                    if not isinstance(result, dict) or not isinstance(
                        result.get("model_instance_id"), str
                    ):
                        raise BenchError("LM Studio did not identify the model instance.")
                    trial["model_instance_id"] = result["model_instance_id"]
                    stats = result.get("stats")
                    if isinstance(stats, dict):
                        trial["lm_studio"] = {
                            key: value for key in STATS
                            if type(value := stats.get(key)) in (int, float)
                            and abs(value) <= 10 ** 15 and isfinite(value)
                        }
                    client["elapsed_ns"] = arrived
                    trial["status"] = "complete"
                    if preview.strip():
                        trial["answer_excerpt"] = preview.strip()
                    break
            else:
                raise BenchError("LM Studio closed the stream before the final event.")
    except BenchError as exc:
        trial["error"] = str(exc)
    if client["elapsed_ns"] is None:
        client["elapsed_ns"] = time.monotonic_ns() - started
    return trial
