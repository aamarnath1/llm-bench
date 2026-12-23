"""Quick text measurements for a loopback OpenAI-compatible server."""

from http.client import HTTPConnection, HTTPException
import json
from time import monotonic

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
    owners = _owners(port)
    if name not in owners:
        raise BenchError("Choose a model listed by this local server.")
    started = monotonic()
    first_text = None
    answer = ""
    finished = limited = False
    body = {"model": name, "messages": [{"role": "user", "content": short_prompt(1)}],
            "stream": True, "temperature": 0, "max_tokens": 256}
    if owners[name] == "llamacpp":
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
    if first_text is None and limited:
        raise BenchError("The model reached the token limit before showing an answer. "
                         "Turn off thinking in your server or try a different model.")
    if first_text is None or not finished:
        raise BenchError("The server did not finish streaming a visible answer.")
    return {"model": name, "first_text_s": round(first_text, 3),
            "elapsed_s": round(monotonic() - started, 3), "answer": answer.strip(),
            "limited": limited, "thinking_off_requested": owners[name] == "llamacpp"}
