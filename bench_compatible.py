"""Quick text measurements for a loopback OpenAI-compatible server."""

from http.client import HTTPConnection, HTTPException
import json
from time import monotonic, monotonic_ns

from bench_presets import short_prompt
from bench_runtime import BenchError


def request(port, route, body=None):
    connection = HTTPConnection("127.0.0.1", port, timeout=120 if body else 5)
    try:
        connection.request("POST" if body else "GET", route,
                           json.dumps(body) if body else None,
                           {"Content-Type": "application/json"})
        response = connection.getresponse()
        if response.status == 503 and not body:
            raise BenchError("The server may still be loading a model. "
                             "Wait a moment, then select Find local models again.")
        if response.status != 200:
            raise BenchError(f"Local server returned HTTP {response.status} on {route}.")
        yield from response
    except (OSError, HTTPException) as exc:
        raise BenchError(f"Could not read the local server on port {port}. Check that it is running.") from exc
    finally:
        connection.close()


def _owners(port: int) -> dict[str, str]:
    """Identify llama.cpp without sending its template options to other servers."""
    try:
        result = json.loads(b"".join(request(port, "/v1/models")))
        entries = result["data"]
        if not isinstance(entries, list):
            raise ValueError
        return {
            row["id"]: row.get("owned_by", "") for row in entries
            if isinstance(row, dict) and isinstance(row.get("id"), str) and row["id"]
        }
    except (ValueError, KeyError, TypeError) as exc:
        raise BenchError("The server did not return an OpenAI-compatible model list.") from exc


def models(port: int) -> list[str]:
    """List unique model names available for a quick test."""
    return sorted(_owners(port))


def quick_text(port: int, name: str) -> dict:
    """Time a visible reply and flag replies cut off by the output limit."""
    return stream_text(port, name, runtime(port, name), 1, 256)


def runtime(port: int, name: str) -> str:
    """Use only recognized runtime markers from the server."""
    owners = _owners(port)
    if name not in owners:
        raise BenchError("Choose a model listed by this local server.")
    owner = owners[name]
    if not isinstance(owner, str):
        return "Compatible"
    return {"llamacpp": "llama.cpp", "basalt": "Basalt"}.get(owner, "Compatible")


def stream_text(port: int, name: str, engine: str, index: int, limit: int) -> dict:
    """Measure one streamed request, allowing reasoning-only warm-up."""
    started = monotonic()
    first_text = None
    answer = ""
    finished = limited = False
    body = {"model": name, "messages": [{"role": "user", "content": short_prompt(index)}],
            "stream": True, "temperature": 0, "max_tokens": limit}
    rate = tokens = None
    if engine == "llama.cpp":
        body["chat_template_kwargs"] = {"enable_thinking": False}
    try:
        for line in request(port, "/v1/chat/completions", body):
            if not line.startswith(b"data:"):
                continue
            payload = line[5:].strip()
            if payload == b"[DONE]":
                finished = True
                break
            frame = json.loads(payload)
            timings = frame.get("timings")
            if isinstance(timings, dict) and type(timings.get("predicted_n")) is int:
                speed = timings.get("predicted_per_second")
                if type(speed) in (float, int) and 0 < speed < 1e7:
                    tokens, rate = timings["predicted_n"], speed
            if frame.get("error"):
                raise BenchError("The local server reported an inference error.")
            for choice in frame.get("choices", []):
                text = choice.get("delta", {}).get("content")
                if isinstance(text, str) and text:
                    if first_text is None and text.strip():
                        first_text = monotonic() - started
                    answer = (answer + text)[:2400]
                limited |= choice.get("finish_reason") == "length"
                finished = finished or bool(choice.get("finish_reason"))
    except (ValueError, TypeError, AttributeError) as exc:
        raise BenchError("The local server returned an invalid chat stream.") from exc
    if index and first_text is None and limited:
        raise BenchError("The model reached the token limit before showing an answer. "
                         "Turn off thinking in your server or try a different model.")
    if not finished or (index and first_text is None):
        raise BenchError("The server did not finish streaming a visible answer.")
    return {"model": name,
            "first_text_s": round(first_text, 6) if first_text is not None else None,
            "elapsed_s": round(monotonic() - started, 6), "answer": answer.strip(),
            "tokens": tokens, "rate": rate, "limited": limited,
            "thinking_off_requested": engine == "llama.cpp"}


def run_trial(port: int, model: dict, index: int, preset: dict, capture: bool) -> dict:
    """Keep client timings separate from optional server generation counters."""
    client = {"first_text_ns": None, "first_thinking_ns": None, "elapsed_ns": None}
    trial = {"index": index, "phase": "measure" if index else "warmup", "status": "error",
             "client": client, "ollama": {}, "residency": {}}
    started = monotonic_ns()
    limit = preset["options"]["num_predict"] if index else preset["warmup_num_predict"]
    try:
        result = stream_text(port, model["name"], preset["runtime"], index, limit)
        if result["first_text_s"] is not None:
            client["first_text_ns"] = round(result["first_text_s"] * 1e9)
        trial.update(status="complete", limited=result["limited"], compatible={
            "total_output_tokens": result["tokens"], "tokens_per_second": result["rate"],
        })
        if index and capture:
            trial["answer_excerpt"] = result["answer"][:480]
    except BenchError as exc:
        trial["error"] = str(exc)
    client["elapsed_ns"] = monotonic_ns() - started
    return trial
