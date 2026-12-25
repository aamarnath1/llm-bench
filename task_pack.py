"""Load real-task eval packs: a directory of JSON task files plus an optional pack.json.

Layout:
    my-pack/
      pack.json            name, description, per-group defaults (system, prompt, checks, ...)
      alert/kernel.json    one task per file; the parent folder is its default group
      tools/ports.json

A task inherits its group's defaults from pack.json. Task keys override group keys, except
`checks`, which are appended to the group's checks. Inside checks, a string that starts with
`$` is replaced by the task's `expected` value of that name, so one group template can serve
many labeled tasks. In prompts, `{{name}}` is replaced by the task's input of that name.
Inputs are literal strings, {"file": "relative/path"} or {"generate": ...} (see GENERATORS).
"""

from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import random
import re

from task_scorers import CHECK_TYPES

PACK_FILE = "pack.json"
INHERITED = ("system", "prompt", "options", "tools", "mock", "think")
PLACEHOLDER = re.compile(r"\{\{(\w+)\}\}")
DEFAULT_OPTIONS = {"num_ctx": 8192, "num_predict": 512, "temperature": 0, "seed": 42}


class PackError(ValueError):
    """A task pack that cannot be run as written."""


def filler(spec: dict) -> str:
    """Deterministic distractor notes of about `tokens` tokens with one planted needle."""
    rng = random.Random(spec.get("seed", 0))
    subjects = ("The copper ledger", "A violet harbor", "The granite queue", "Our thermal shard",
                "The meadow signal", "A quiet lantern", "The canyon orbit", "Each battery pixel")
    verbs = ("stayed", "drifted", "settled", "rotated", "paused", "returned", "glowed", "waited")
    tails = ("near the north wall.", "after the second shift.", "without any change.",
             "under a grey sky.", "beside the old gate.", "for most of the week.")
    sentences = []
    # About 16.5 Qwen tokens per sentence (measured); Ollama reports the true count anyway.
    for index in range(max(1, int(int(spec["tokens"]) / 16.5))):
        sentences.append(f"Note {index + 1}: {rng.choice(subjects)} {rng.choice(verbs)} "
                         f"{rng.choice(tails)}")
    position = int(len(sentences) * float(spec.get("position", 0.5)))
    sentences.insert(position, spec["needle"])
    return "\n".join(sentences)


def syslog(spec: dict) -> str:
    """Deterministic routine syslog noise with planted event lines at given fractions."""
    rng = random.Random(spec.get("seed", 0))
    noise = (
        "CRON[{pid}]: (root) CMD (command -v debian-sa1 > /dev/null && debian-sa1 1 1)",
        "systemd[1]: Started session-{n}.scope - Session {n} of User svc.",
        "systemd[1]: Finished apt-daily.service - Daily apt download activities.",
        "sshd[{pid}]: Accepted publickey for svc from 100.64.0.{n} port 5{pid} ssh2",
        "tailscaled[812]: magicsock: endpoints changed: 192.168.1.{n}:41641",
        "kernel: [UFW BLOCK] IN=eth0 SRC=203.0.113.{n} DST=192.168.1.20 PROTO=TCP DPT=23",
        "ollama[1044]: [GIN] 200 | {n}.2ms | 127.0.0.1 | POST \"/api/chat\"",
        "smartd[701]: Device: /dev/nvme0, SMART Health Status: OK",
    )
    lines = []
    for index in range(int(spec["lines"])):
        minute, second = divmod(index * 7, 60)
        text = rng.choice(noise).format(pid=rng.randint(1000, 9999), n=rng.randint(2, 250))
        lines.append(f"Dec 09 {2 + minute // 60:02d}:{minute % 60:02d}:{second:02d} host {text}")
    for event in sorted(spec.get("events", []), key=lambda row: row["at"], reverse=True):
        at = int(len(lines) * float(event["at"]))
        stamp = lines[min(at, len(lines) - 1)][:15]
        lines.insert(at, f"{stamp} host {event['line']}")
    return "\n".join(lines)


GENERATORS = {"filler": filler, "syslog": syslog}


def resolve_input(value, folder: Path) -> str:
    """Turn one input spec into text."""
    if isinstance(value, str):
        return value
    if isinstance(value, dict) and "file" in value:
        return (folder / value["file"]).read_text(encoding="utf-8")
    if isinstance(value, dict) and value.get("generate") in GENERATORS:
        return GENERATORS[value["generate"]](value)
    raise PackError(f"Unknown input spec: {json.dumps(value)[:80]}")


def substitute(value, expected: dict, where: str):
    """Replace `$name` strings in a check with the task's expected values."""
    if isinstance(value, str) and value.startswith("$") and len(value) > 1:
        if value[1:] not in expected:
            raise PackError(f"{where}: no expected value named {value[1:]!r}")
        return expected[value[1:]]
    if isinstance(value, list):
        return [substitute(item, expected, where) for item in value]
    if isinstance(value, dict):
        return {key: substitute(item, expected, where) for key, item in value.items()}
    return value


def build_task(raw: dict, path: Path, root: Path, groups: dict) -> dict:
    """Merge one task file with its group defaults and render its prompt."""
    where = str(path.relative_to(root))
    group_name = raw.get("group") or (path.parent.name if path.parent != root else "default")
    group = groups.get(group_name, {})
    task = {key: group[key] for key in INHERITED if key in group}
    task.update({key: value for key, value in raw.items() if key != "checks"})
    task["id"] = raw.get("id") or path.stem
    task["group"] = group_name
    task["source"] = where
    task["options"] = {**DEFAULT_OPTIONS, **group.get("options", {}), **raw.get("options", {})}
    expected = raw.get("expected") or {}
    checks = list(group.get("checks", [])) + list(raw.get("checks", []))
    task["checks"] = [substitute(check, expected, where) for check in checks]
    inputs = {name: resolve_input(value, path.parent)
              for name, value in (raw.get("inputs") or {}).items()}
    for field in ("system", "prompt"):
        if isinstance(task.get(field), str):
            missing = sorted(set(PLACEHOLDER.findall(task[field])) - set(inputs))
            if missing:
                raise PackError(f"{where}: {field} uses undefined inputs {missing}")
            task[field] = PLACEHOLDER.sub(lambda match: inputs[match.group(1)], task[field])
    problems = validate(task)
    if problems:
        raise PackError(f"{where}: " + "; ".join(problems))
    return task


def validate(task: dict) -> list[str]:
    """Return the reasons a merged task cannot run."""
    problems = []
    if not isinstance(task.get("prompt"), str) or not task["prompt"].strip():
        problems.append("missing prompt")
    if not task["checks"]:
        problems.append("no checks")
    for check in task["checks"]:
        kind = check.get("type")
        if kind not in CHECK_TYPES:
            problems.append(f"unknown check type {kind!r}")
            continue
        missing = [key for key in CHECK_TYPES[kind] if key not in check]
        if missing:
            problems.append(f"{kind} check needs {missing}")
            continue
        if kind == "program":
            cases = check["cases"]
            if (not isinstance(cases, list) or not 1 <= len(cases) <= 32 or any(
                not isinstance(row, list) or len(row) != 2 or not isinstance(row[0], list)
                or len(row[0]) > 64 or any(type(x) is not int or not -(2**63) <= x < 2**63
                                          for x in [*row[0], row[1]]) for row in cases
            )):
                problems.append("program needs 1-32 cases with <=64 integers per input")
    if task.get("tools"):
        names = {tool.get("function", {}).get("name") for tool in task["tools"]}
        unknown = set(task.get("mock") or {}) - names
        if unknown:
            problems.append(f"mock results for undeclared tools {sorted(unknown)}")
    return problems


def load_pack(path: Path, groups_filter: set[str] | None = None,
              tasks_filter: set[str] | None = None) -> dict:
    """Load and validate every task in a pack directory, optionally keeping a subset."""
    root = Path(path)
    if not root.is_dir():
        raise PackError(f"Task pack folder not found: {root}")
    meta_path = root / PACK_FILE
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    digest = sha256()
    tasks = []
    if meta.get("name") == "reasoning-96-v1":
        if root.name != "reasoning96":
            raise PackError("Expected reasoning96 directory")
        base = load_pack(root.with_name("reasoning"))
        if base["name"] != "reasoning-v3":
            raise PackError("The 96-question pack requires reasoning-v3")
        digest.update(base["sha256"].encode())
        tasks.extend(t for t in base["tasks"]
                     if (groups_filter is None or t["group"] in groups_filter)
                     and (tasks_filter is None or t["id"] in tasks_filter))
    for file in sorted(root.rglob("*.json")):
        if file == meta_path:
            digest.update(file.read_bytes().replace(b"\r\n", b"\n"))
            continue
        digest.update(file.relative_to(root).as_posix().encode() + b"\0"
                      + file.read_bytes().replace(b"\r\n", b"\n"))
        try:
            raw = json.loads(file.read_text(encoding="utf-8"))
        except ValueError as exc:
            raise PackError(f"{file.relative_to(root)}: invalid JSON ({exc})") from exc
        task = build_task(raw, file, root, meta.get("groups") or {})
        if ((groups_filter is None or task["group"] in groups_filter)
                and (tasks_filter is None or task["id"] in tasks_filter)):
            tasks.append(task)
    ids = [task["id"] for task in tasks]
    duplicates = sorted({name for name in ids if ids.count(name) > 1})
    if duplicates:
        raise PackError(f"Duplicate task ids: {duplicates}")
    if not tasks:
        raise PackError("The pack has no tasks for the selected groups or task ids")
    return {"name": meta.get("name") or root.name, "description": meta.get("description", ""),
            "sha256": digest.hexdigest(), "tasks": tasks}
