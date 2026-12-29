"""Small offline OpenEvals selection with optional, revision-pinned refreshes."""

from datetime import datetime
from hashlib import sha1, sha256
import json
from pathlib import Path
import re
from threading import Lock
import time
from urllib.request import urlopen

from bench_catalog import OPENEVALS


SPACE = "OpenEvals/local-llm-leaderboard"
REVISION = "0348e41cf7f11d96c165d4c805cdb7c9559ba499"
# Keep the agent and reasoning effort attached to each result.
ROWS = [
    *(("Qwen4-35B-A3B", "terminus-2", "high", *row) for row in OPENEVALS),
    ("Inkling 2 Mini", "terminus-2", "high", "UD-Q4_K_XL", 34, 22.4, 39.1, 23, 23.5),
    ("Flint v1.1", "terminus-2", "default", "UD-Q4_K_XL", 14, 7.5, 19.7, 33.9, 34.2),
    ("DeepSeek-V4.1-Flash", "Pi", "high", "UD-IQ2_XXS", 87, 68.4, 83.8, 167, 302.9),
    ("LFM3-1.7B", "Pi", "default", "Q4_K_M", 0, 0, 3.3, 8.9, 9.1),
    ("Muse Glimmer 1.5", "Pi", "xhigh", "Q8_0", 83, 64.6, 80.7, 33.3, 34.7),
]
BUILTIN = dict(rows=ROWS, revision=REVISION, date="2026-12-29",
               modified=1798518563, checked=0)


def fetch(path: str) -> bytes:
    """Fetch only fixed public Hub paths, without dashboard credentials."""
    with urlopen(f"https://huggingface.co/{path}", timeout=12) as response:
        data = response.read(2_000_001)
    if len(data) > 2_000_000:
        raise ValueError("Oversize reference file")
    return data


def extract(data: bytes) -> list:
    """Reject ambiguous variants, changed protocols and partial or invalid rows."""
    source = json.loads(data)
    rows = source["rows"]
    protocol, = [m["value"] for m in source["meta"] if m["label"] == "build_rows.py"]
    if not all(term in protocol for term in (
        "DeepSWE", "all 113 tasks, 1 attempt", "unscored tasks counted as failures"
    )):
        raise ValueError("Unexpected scoring protocol")
    selected = []
    for base, agent, effort, quant, *_ in ROWS:
        label = "Qwen4" if base == "Qwen4-35B-A3B" else base
        suffix = f", {effort}" if effort != "default" else ""
        if agent == "Pi":
            suffix += ", Pi"
        matches = [r for r in rows if r["base_model"] == base and r["quant"] == quant
                   and r["model"] == f"{label} {quant} (llama.cpp{suffix})"
                   and r["serving"].startswith("llama.cpp on H200,")
                   and r["engine"] == "llama.cpp" and r["harness"] == agent
                   and r["reasoning_effort"] == effort]
        row, = matches
        values = [row[k] for k in ("passed", "ci_low", "ci_high", "min_vram_gb", "min_unified_gb")]
        passed, low, high, gpu, unified = values
        if (row["total"] != 113 or row.get("graded_tasks") not in (None, 113)
                or type(passed) is not int or not 0 <= passed <= 113
                or row["pass_rate"] != round(100 * passed / 113, 1)
                or not all(type(v) in (int, float) for v in values)
                or not 0 <= low <= round(100 * passed / 113, 1) <= high <= 100
                or not 0 < gpu <= 10000 or not 0 < unified <= 10000):
            raise ValueError("Unexpected benchmark values")
        selected.append((base, agent, effort, quant, *values))
    return selected


class References:
    """Retain the last validated snapshot and an explicit local online preference."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.enabled = (folder / "online").exists()
        self.lock = Lock()
        self.current = BUILTIN
        try:
            saved = json.loads((folder / "current.json").read_bytes())
            data = bytes.fromhex(saved.pop("payload"))
            if (sha256(data).hexdigest() == saved["sha256"]
                    and re.fullmatch("[0-9a-f]{40}", saved["revision"])
                    and saved["date"] >= BUILTIN["date"] and type(saved["checked"]) is int):
                self.current = {**saved, "rows": extract(data)}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass

    def refresh(self, action: str) -> dict:
        """Validate bytes against Hub metadata before replacing a saved reference."""
        with self.lock:
            flag = self.folder / "online"
            if action == "disable":
                flag.unlink(missing_ok=True)
                self.enabled = False
                return self.current
            if action == "enable":
                self.folder.mkdir(parents=True, exist_ok=True)
                flag.touch()
                self.enabled = True
            if action != "manual" and (
                not self.enabled or time.time() - self.current["checked"] < 86400
            ):
                return self.current
            meta = json.loads(fetch(f"api/spaces/{SPACE}?blobs=true"))
            revision = meta["sha"]
            modified = datetime.fromisoformat(meta["lastModified"].replace("Z", "+00:00"))
            if (not re.fullmatch("[0-9a-f]{40}", revision)
                    or modified.date().isoformat() < self.current["date"]
                    or modified.timestamp() < self.current.get("modified", 0)):
                raise ValueError("Stale or invalid revision")
            item, = [f for f in meta["siblings"] if f["rfilename"] == "results.json"]
            data = fetch(f"spaces/{SPACE}/resolve/{revision}/results.json")
            blob = sha1(f"blob {len(data)}\0".encode() + data, usedforsecurity=False).hexdigest()
            if item["size"] != len(data) or blob != item["blobId"]:
                raise ValueError("Hub file identity mismatch")
            rows = extract(data)
            saved = dict(revision=revision, date=modified.date().isoformat(),
                         modified=modified.timestamp(), checked=int(time.time()),
                         sha256=sha256(data).hexdigest())
            self.folder.mkdir(parents=True, exist_ok=True)
            pending = self.folder / "current.tmp"
            pending.write_text(json.dumps(dict(saved, payload=data.hex())), encoding="utf8")
            pending.replace(self.folder / "current.json")
            self.current = {**saved, "rows": rows}
            return self.current
