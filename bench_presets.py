"""Versioned Ollama benchmark protocols shared by the runner and UI."""

SHORT = "short-v1"
ANSWER = "answer-v1"
COLD = "cold-v1"
DEEP = "deep-v1"
VISION = "vision-v1"
PRESETS = {
    SHORT: {
        "id": SHORT, "repetitions": 5, "minimum_decode_tokens": 128,
        "warmup_num_predict": 32, "keep_alive": "5m", "thinking": "model-default",
        "options": {"num_ctx": 2048, "num_predict": 256, "temperature": 0, "seed": 42},
    },
    DEEP: {
        "id": DEEP, "repetitions": 8, "minimum_decode_tokens": 128,
        "warmup_num_predict": 32, "keep_alive": "5m", "thinking": "prefer-off",
        "options": {"num_ctx": 4096, "num_predict": 768, "temperature": 0, "seed": 42},
    },
    VISION: {
        "id": VISION, "repetitions": 5, "minimum_decode_tokens": 16,
        "warmup_num_predict": 32, "keep_alive": "5m", "thinking": "prefer-off",
        "options": {"num_ctx": 4096, "num_predict": 320, "temperature": 0, "seed": 42},
    },
    ANSWER: {
        "id": ANSWER, "repetitions": 5, "minimum_decode_tokens": 128,
        "warmup_num_predict": 32, "keep_alive": "5m", "thinking": "prefer-off",
        "options": {"num_ctx": 2048, "num_predict": 768, "temperature": 0, "seed": 42},
    },
    COLD: {
        "id": COLD, "repetitions": 5, "minimum_decode_tokens": 128,
        "keep_alive": "5m", "thinking": "prefer-off",
        "options": {"num_ctx": 2048, "num_predict": 256, "temperature": 0, "seed": 42},
    },
}
LABELS = {
    SHORT: "Short text test", DEEP: "Deep text test", VISION: "Image understanding",
    ANSWER: "Answer responsiveness", COLD: "Startup vs warm",
}


def thinking_request(model: dict) -> bool | str | None:
    """Request no thinking where supported. Preserve unknown modes as runtime default."""
    metadata = model.get("thinking")
    if isinstance(metadata, dict):
        values = metadata.get("values") or []
        if any(value is False for value in values):
            return False
        if "low" in values:
            return "low"
        return None
    if "thinking" in (model.get("capabilities") or []):
        # Older APIs advertise the capability but not its settings.
        return False
    return None
