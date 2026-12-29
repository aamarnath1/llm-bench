"""Serve the local LLM Bench browser interface."""

import argparse
from collections.abc import Callable, Iterator
import gzip
from hashlib import sha256
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import os
from pathlib import Path
import re
from secrets import compare_digest, token_urlsafe
import shutil
import sys
from tempfile import mkstemp
from threading import Event, Lock, Thread
from types import SimpleNamespace
from uuid import uuid4
import webbrowser
from zipfile import ZIP_DEFLATED, ZipFile

from bench_catalog import (
    MODEL_MINIMUM_OLLAMA_VERSIONS, MODELS, STARTER, catalog_matches, model_guide,
)
from bench_choices import (
    PRIORITIES, WINDOWS, context_evidence, context_pack, inspect_context, verdict,
)
from bench_hardware import read_hardware
from bench_references import References
from bench_lm_studio import models as lm_studio_models
from bench_ifeval import load_ifeval
import bench_compatible
from bench_presets import COMPATIBLE, LABELS, PRESETS, SHORT
from bench_report import count, memory_reading, prompt_cache_evidence, render, summarize
from llm_bench import (
    BenchError, benchmark, installed_models, local_job, metadata, ollama_request, read_object,
    replay_result,
)
from task_audit import BUDGETS
from task_eval import (
    Ollama, attempt_index, compare_runs, load_runs, render as render_eval, run_model, save,
    slug, summarize_run,
)
from task_pack import PackError, load_pack


LOG = logging.getLogger(__name__)
ASSETS = Path(__file__).with_name("web")
TASK_PACK = Path(__file__).with_name("tasks") / "synthetic"
EVAL_PROFILES = {
    "agents": ({"agents"}, None),
    "programs": ({"programs"}, None),
    "reasoning": (None, None),
    "reasoning96": (None, None),
    "reasoning-advanced": (None, None),
    "reasoning-intermediate": (None, None),
    "reasoning-text": ({"math", "code", "situation"}, None),
    "quick": (None, {"failing-disk", "kernel-cleanup", "receipt-done", "device-lookup", "log-instruction"}),
    "standard": ({"alert", "tools", "hub", "injection"}, None),
    "full": (None, None),
}
IFEVAL_PROFILES = {"ifeval-pilot": "pilot", "ifeval-full": "full"}
COMPATIBLE_PORTS = {"jan": 1337, "vllm": 8000, "basalt": 8080, "basalt-alt": 18080}
STATIC = {
    "/": ("index.html", "text/html"),
    "/methodology.md": ("methodology.md", "text/plain"),
    "/app.js": ("app.js", "text/javascript"),
    "/style.css": ("style.css", "text/css"),
    "/vision-chart.png": ("vision-chart.png", "image/png"),
}
REPORTS = {"result.json": "application/json", "summary.md": "text/markdown"}
RUN_ID = re.compile(r"[a-f0-9]{32}")
MINIMUM_PULL_VERSION = (0, 35, 0)


def practice_pack(profile: str) -> dict:
    """Load the exact built-in task selection used for a quality run."""
    root = TASK_PACK
    if profile.startswith("reasoning"):
        pack_name = {"reasoning96": "reasoning96", "reasoning-advanced": "advanced",
                     "reasoning-intermediate": "intermediate"}
        root = root.with_name(pack_name.get(profile, "reasoning"))
    elif profile in ("agents", "programs"):
        root = root.with_name("applied")
    return load_pack(root, *EVAL_PROFILES[profile])


def mark_unsupported(result: dict, model: dict, pack: dict) -> None:
    """Annotate rejected tool requests only when the model lists no tool support."""
    capabilities = model.get("capabilities")
    if not isinstance(capabilities, list) or not capabilities or "tools" in capabilities:
        return
    tools = {(t["group"], t["id"]) for t in pack["tasks"] if t.get("tools")}
    for row in result["tasks"]:
        if (row.get("status") == "error"
                and row.get("error") == "Ollama /api/chat returned HTTP 400"
                and (row["group"], row["id"]) in tools):
            row["unsupported"] = "Model does not list tool calling support."


def hardware_key(hardware: dict) -> str:
    """Ignore transient available memory when matching local evidence."""
    fields = ("system", "cpu", "architecture", "ram_total_bytes", "adapters")
    return sha256(json.dumps([hardware.get(f) for f in fields], sort_keys=True).encode()).hexdigest()


def guide_scores(state: dict) -> dict:
    """Summarize full passes for complete comparable runs without exposing answers."""
    if state.get("status") != "complete" or state.get("runtime") != "Ollama":
        return {}
    results = state.get("results") or []
    if not results or len(results) > 2 or not state.get("report"):
        return {}
    size = (state.get("pack") or {}).get("tasks")
    reps = state.get("reps")
    if not isinstance(size, int) or not isinstance(reps, int) or not state.get("profile"):
        return {}
    scores = {}
    baseline = None
    for result in results:
        digest = (result.get("digest") or "").removeprefix("sha256:")
        tasks = result.get("tasks") or []
        if (not re.fullmatch("[a-f0-9]{64}", digest) or digest in scores or not tasks
                or len(tasks) != size * reps):
            return {}
        keys = set()
        groups = {}
        for task in tasks:
            key = (task.get("group"), task.get("id"), task.get("rep"))
            if (not all(key) or key in keys or task.get("status") != "ok"
                    or not isinstance(key[2], int) or not 1 <= key[2] <= reps
                    or not isinstance(task.get("score"), (float, int))
                    or not 0 <= task["score"] <= 1 or task.get("output_limit")):
                return {}
            keys.add(key)
            for group in ("overall", key[0]):
                counts = groups.setdefault(group, [0, 0])
                counts[0] += int(task["score"] == 1)
                counts[1] += 1
        if len({key[:2] for key in keys}) != size or (baseline is not None and baseline != keys):
            return {}
        baseline = keys
        scores[digest] = groups
    return {"scores": scores, "profile": state["profile"], "think": state.get("think")}


def ollama_installation_found() -> bool:
    """Check common install locations without starting a program."""
    if shutil.which("ollama"):
        return True
    if sys.platform == "win32":
        local = os.environ.get("LOCALAPPDATA")
        programs = os.environ.get("ProgramFiles")
        candidates = []
        if local:
            candidates.append(Path(local) / "Programs" / "Ollama" / "ollama.exe")
        if programs:
            candidates.append(Path(programs) / "Ollama" / "ollama.exe")
    elif sys.platform == "darwin":
        home = Path.home()
        candidates = [
            folder / "Applications" / "Ollama.app" / "Contents" / "Info.plist"
            for folder in (Path(home.anchor), home)
        ]
    else:
        return False
    return any(candidate.is_file() for candidate in candidates)


def supports_model_downloads(
    port: int, minimum: tuple[int, int, int] = MINIMUM_PULL_VERSION,
) -> bool:
    """Require a verified stable Ollama version for catalog downloads."""
    try:
        version = metadata(port, "/api/version").get("version")
    except BenchError:
        return False
    match = re.fullmatch(r"v?([0-9]{1,4})\.([0-9]{1,4})\.([0-9]{1,4})", str(version))
    return bool(match and tuple(map(int, match.groups())) >= minimum)


def write_evidence(folder: Path, paths: list[Path], profile: str,
                   decision: dict | None = None) -> None:
    """Package only the run files produced by this job and their verification notes."""
    files = {f"runs/{p.name}": p.read_bytes() for p in paths}
    if decision:
        files["decision.json"] = json.dumps(decision, indent=2).encode()
    files["report.md"] = (folder / "report.md").read_bytes()
    files["methodology.md"] = (ASSETS / "methodology.md").read_bytes()
    files["profile.txt"] = profile.encode()
    manifest = "".join(f"{sha256(data).hexdigest()}  {name}\n"
                       for name, data in files.items())
    with ZipFile(folder / "evidence.zip", "w", ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
        archive.writestr("SHA256SUMS", manifest)


class BenchServer(ThreadingHTTPServer):
    """Track one browser-started job and serve its checkpointed observations."""

    def __init__(self, port: int, ollama_port: int, output: Path, compatible_port: int = 8080) -> None:
        """Bind to loopback and find the most recent saved report."""
        self.ollama_port = ollama_port
        self.compatible_port = compatible_port
        self.output = output
        self.eval_output = output.parent / "tasks"
        self.lock = Lock()
        self.history_cache: dict[tuple[str, bytes], dict] = {}
        self.latest, self.checkpoint = self.restore()
        self.running = False
        self.stop = Event()
        self.error = None
        self.pull = {"status": "idle"}
        self.references = References(output.parent / "references")
        self.eval_state = self.restore_eval()
        self.quality_cache: tuple[str, bytes] | None = None
        self.guide_key = None
        self.guide = {}
        self.compatible_running = False
        self.auth_lock = Lock()
        self.credential = token_urlsafe(32)
        self.bootstraps: dict[str, Path] = {}
        super().__init__(("127.0.0.1", port), BenchHandler)

    def browser_entry(self, url: str) -> str:
        """Create an owner-readable page carrying a one-time browser capability."""
        capability = token_urlsafe(32)
        endpoint = f"{url}/bootstrap/{capability}"
        descriptor, name = mkstemp(prefix="llm-bench-", suffix=".html")
        path = Path(name)
        try:
            if os.name != "nt":
                os.fchmod(descriptor, 0o600)
            page = (
                "<!doctype html><meta name=\"referrer\" content=\"no-referrer\">"
                f"<meta http-equiv=\"refresh\" content=\"0;url={escape(endpoint, quote=True)}\">"
                "<title>Opening LLM Bench</title><p>Opening LLM Bench…</p>"
            )
            output = os.fdopen(descriptor, "w", encoding="utf-8")
            descriptor = -1
            with output:
                output.write(page)
        except Exception:
            if descriptor >= 0:
                os.close(descriptor)
            path.unlink(missing_ok=True)
            raise
        with self.auth_lock:
            self.bootstraps[capability] = path
        return path.as_uri()

    def claim_bootstrap(self, supplied: str) -> bool:
        """Consume a matching one-time capability and remove its temporary page."""
        path = None
        with self.auth_lock:
            for capability in tuple(self.bootstraps):
                if compare_digest(capability, supplied):
                    path = self.bootstraps.pop(capability)
                    break
        if path is None:
            return False
        path.unlink(missing_ok=True)
        return True

    def server_close(self) -> None:
        """Remove unused bootstrap pages when the dashboard closes."""
        with self.auth_lock:
            paths = list(self.bootstraps.values())
            self.bootstraps.clear()
        for path in paths:
            path.unlink(missing_ok=True)
        super().server_close()

    def restore(self) -> tuple[str | None, bytes | None]:
        """Recover the newest coherent checkpoint even if Markdown was never written."""
        for identifier, payload in self.checkpoints():
            if self.validate_checkpoint(identifier, payload):
                return identifier, payload
        return None, None

    def checkpoints(self, exclude: str | None = None) -> Iterator[tuple[str, bytes]]:
        """Read checkpoints newest first, including changes that preserve file size."""
        candidates = []
        for path in self.output.glob("*/result.json"):
            if path.parent.name != exclude and RUN_ID.fullmatch(path.parent.name):
                try:
                    candidates.append((path.stat().st_mtime_ns, path))
                except OSError:
                    continue
        for _, path in sorted(candidates, reverse=True):
            try:
                yield path.parent.name, path.read_bytes()
            except OSError:
                continue

    @staticmethod
    def validate_checkpoint(identifier: str, payload: bytes) -> dict | None:
        """Recompute the report before trusting a new or changed file."""
        try:
            run = json.loads(payload)
            if run["run_id"] != identifier:
                return None
            summary = summarize(run)
            if summary != run["summary"]:
                return None
            render(run, summary=summary)
            return run
        except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
            return None

    def history(self) -> list[dict]:
        """Return the complete history for callers without a previous snapshot."""
        return self.history_snapshot()[1]

    def history_snapshot(self) -> tuple[str, list[dict]]:
        """Reuse only validated summaries from identical files, retaining current rows only."""
        with self.lock:
            active = self.latest if self.running else None
            prior = self.history_cache
        current = {}
        revision = sha256()
        for identifier, payload in self.checkpoints(exclude=active):
            digest = sha256(payload).digest()
            key = (identifier, digest)
            row = prior.get(key)
            if row is None:
                run = self.validate_checkpoint(identifier, payload)
                if run is None:
                    continue
                row = {
                    **{field: run.get(field) for field in (
                        "run_id", "started_at", "status", "model", "ollama_version",
                        "preset", "summary", "host_hardware",
                    )},
                    "markdown": True,
                    "memory": memory_reading(run),
                    "prompt_cache": prompt_cache_evidence(run),
                }
            current[key] = row
            revision.update(digest)
        with self.lock:
            self.history_cache = current
        return revision.hexdigest(), list(current.values())

    def start(self, name: str, preset_id: str = SHORT, provider: str = "compatible") -> bool:
        """Start a job unless this server already owns an active run."""
        with self.lock:
            if self.busy():
                return False
            self.latest = uuid4().hex
            self.checkpoint = None
            self.running = True
            self.stop.clear()
            self.error = None
            port = (COMPATIBLE_PORTS.get(provider, self.compatible_port)
                    if preset_id == COMPATIBLE else self.ollama_port)
            Thread(target=self.work, args=(name, self.latest, preset_id, port), daemon=True).start()
        return True

    def request_stop(self) -> bool:
        """Stop the active benchmark at its next trial boundary."""
        with self.lock:
            if not self.running and self.eval_state["status"] != "running":
                return False
            self.stop.set()
        return True

    def start_pull(self, name: str) -> bool:
        """Download a catalog model in the same job slot as benchmarks."""
        with self.lock:
            if self.busy():
                return False
            self.pull = {"status": "running", "model": name}
            Thread(target=self.download, args=(name,), daemon=True).start()
        return True

    def busy(self) -> bool:
        return (self.running or self.pull["status"] == "running"
                or self.eval_state["status"] == "running" or self.compatible_running)

    def restore_eval(self) -> dict:
        """Restore the most recent job, including one that stopped early."""
        return next(self.reports(), {"status": "idle"})

    def reports(self, filename: str = "dashboard.json") -> Iterator[dict]:
        """Read newest local checks first."""
        try:
            reports = sorted(self.eval_output.glob(f"*/{filename}"),
                             key=lambda path: path.stat().st_mtime, reverse=True)
            for report in reports:
                try:
                    if RUN_ID.fullmatch(report.parent.name):
                        saved = read_object(report.read_bytes())
                        yield saved
                except (OSError, BenchError, ValueError):
                    continue
        except OSError:
            pass


    def saved_quality(self, identifier: str, *, details: bool = True) -> dict | None:
        """Read a finished dashboard without changing the active job or its exports."""
        if not RUN_ID.fullmatch(identifier):
            return None
        folder = self.eval_output / identifier
        try:
            path = folder / "dashboard.json"
            if path.resolve().parent != self.eval_output.resolve() / identifier:
                return None
            state = json.loads(path.read_bytes())
            if not isinstance(state, dict):
                return None
            prefix = f"/eval-reports/{identifier}"
            rows = state.get("results")
            if (state.get("report") != f"{prefix}/report.md"
                    or state.get("status") not in ("complete", "failed", "stopped")
                    or not isinstance(state.get("pack"), dict)
                    or not isinstance(state["pack"].get("sha256"), str)
                    or not isinstance(rows, list) or not rows
                    or not all(isinstance(row, dict) and isinstance(row.get("model"), str)
                               and isinstance(row.get("summary"), dict)
                               and isinstance(row.get("tasks"), list) for row in rows)):
                return None
            if state.get("evidence") != f"{prefix}/evidence.zip":
                state.pop("evidence", None)
            if details and state.get("runtime") == "Ollama" and state.get("profile") in EVAL_PROFILES:
                self.restore_support(folder, state)
            return state
        except (OSError, ValueError, RuntimeError):
            return None

    @staticmethod
    def restore_support(folder: Path, state: dict) -> None:
        """Recover capabilities from matching original evidence for older dashboards."""
        try:
            pack = practice_pack(state["profile"])
            if pack["sha256"] != state["pack"]["sha256"]:
                return
            for result in state["results"]:
                name = slug(result["model"])[:120]
                if name.casefold() == "dashboard":
                    name = f"model-{name}"
                path = folder / f"{name}.json"
                if path.resolve().parent != folder.resolve():
                    continue
                run = read_object(path.read_bytes())
                if (run["run_id"] == folder.name and run["pack"] == state["pack"]
                        and run["model"]["digest"] == result["digest"]
                        and run["model"]["name"] == result["model"]):
                    result["ollama_version"] = run.get("ollama_version")
                    mark_unsupported(result, run["model"], pack)
        except (OSError, ValueError, KeyError, TypeError, BenchError, PackError):
            return

    def quality_history(self) -> list[dict]:
        """List saved reports newest first. Leave answers out of the picker response."""
        items = []
        for path in self.eval_output.glob("*/dashboard.json"):
            identifier = path.parent.name
            try:
                modified = path.stat().st_mtime
            except OSError:
                continue
            state = self.saved_quality(identifier, details=False)
            if state:
                items.append(dict(id=identifier, modified=modified, status=state["status"],
                                  profile=state.get("profile"), runtime=state.get("runtime"),
                                  models=[row["model"] for row in state["results"]]))
        return sorted(items, key=lambda item: item["modified"], reverse=True)

    def refresh_scores(self, hardware: dict) -> None:
        """Keep long-document evidence separate from the latest comparable task scores."""
        key = hardware_key(hardware)
        with self.lock:
            if self.guide_key == key:
                return
            contexts = {}
            scores = {}
            for state in self.reports("guide.json"):
                if state.get("hardware_key") != key:
                    continue
                profile = state.get("profile")
                if profile in WINDOWS:
                    size = WINDOWS[profile]
                    bucket = contexts.setdefault(size, {})
                    for digest, check in state["contexts"].items():
                        if digest not in bucket and (
                            state["pack"] == context_pack(profile)["sha256"]
                        ):
                            bucket[digest] = check
                elif not scores and profile in ("quick", "programs", "agents", "standard"):
                    root = TASK_PACK.with_name("applied") if profile in (
                        "programs", "agents") else TASK_PACK
                    if state["pack"] == load_pack(root, *EVAL_PROFILES[profile])["sha256"]:
                        scores = state["grades"]
            self.guide = dict(scores, contexts=contexts)
            self.guide_key = key

    def start_eval(self, names: list[str], profile: str, reps: int, think: str,
                   provider: str = "ollama", resume: str | None = None,
                   priority: str = "passes") -> bool:
        with self.lock:
            if self.busy():
                return False
            plan = {"models": names, "profile": profile, "reps": reps, "think": think,
                    "provider": provider}
            if priority != "passes":
                plan["priority"] = priority
            if resume and (provider != "ollama" or self.eval_state.get("resume") != resume
                           or self.eval_state.get("plan") != plan):
                return False
            self.stop.clear()
            self.quality_cache = None
            self.eval_state = {"status": "running", "done": 0, "total": None,
                               "profile": profile, "reps": reps, "think": think, "plan": plan}
            Thread(target=self.eval_work, args=(names, profile, reps, think, provider, resume),
                   daemon=True).start()
        return True

    def eval_work(self, names: list[str], profile: str, reps: int, think: str,
                  provider: str = "ollama", resume: str | None = None) -> None:
        identifier = uuid4().hex
        folder = self.eval_output / identifier
        paths = []
        outcome = {"status": "failed"}
        priority = self.eval_state.get("plan", {}).get("priority", "passes")

        def progress(row):
            with self.lock:
                self.eval_state["done"] += 1
                self.eval_state["last_task"] = row["id"]

        try:
            if profile in WINDOWS:
                pack = context_pack(profile)
            elif profile in IFEVAL_PROFILES:
                pack = load_ifeval(IFEVAL_PROFILES[profile], self.eval_output / ".ifeval-tokenizer")
            else:
                pack = practice_pack(profile)
            with self.lock:
                self.eval_state["total"] = len(names) * len(pack["tasks"]) * reps
            args = SimpleNamespace(reps=reps, think=think, keep_loaded=False)
            client = Ollama(f"http://127.0.0.1:{self.ollama_port}", 2400 if profile in WINDOWS else 600)
            port = {"ollama": self.ollama_port, "lm-studio": 1234,
                    "compatible": self.compatible_port, **COMPATIBLE_PORTS}[provider]
            with local_job(0, "LLM Bench hardware"), local_job(port, provider):
                if provider == "ollama":
                    outcome["hardware_key"] = hardware_key(read_hardware())
                    runtime = "Ollama"
                    inventory = {m["name"]: m["digest"] for m in installed_models(port)}
                    installed = set(inventory)
                elif provider == "lm-studio":
                    runtime = "LM Studio"
                    installed = set(lm_studio_models())
                else:
                    runtime = bench_compatible.runtime(port, names[0])
                    installed = set(bench_compatible.models(port))
                if not set(names) <= installed:
                    raise BenchError("Refresh the model list and choose an available model.")
                with self.lock:
                    self.eval_state["runtime"] = runtime
                    if provider != "ollama":
                        args.think = "off requested" if runtime != "Compatible" else "default"
                        self.eval_state["think"] = args.think
                if provider == "ollama":
                    if len({inventory[n].removeprefix("sha256:") for n in names}) != len(names):
                        raise BenchError("These names point to the same model. Choose another.")
                    if profile in WINDOWS:
                        info = inspect_context(client, names, profile)
                        if any((item["limit"] or 0) < WINDOWS[profile] for item in info.values()):
                            raise BenchError("Requested window exceeds a known or reported limit.")
                        outcome["context_info"] = info
                    identity = {"models": [inventory[name] for name in names],
                                "pack": pack["sha256"], "selection": pack.get("selection_sha256")}
                    if resume:
                        source = self.eval_output / resume / "dashboard.json"
                        prior = read_object(source.read_bytes())
                        if (prior.get("identity") != identity
                                or prior.get("plan") != self.eval_state["plan"]):
                            raise BenchError("Saved models or tasks changed. Start a new check.")
                    with self.lock:
                        self.eval_state["identity"] = identity
                folder.mkdir(parents=True)
                if provider == "ollama":
                    save(folder / "dashboard.json", {**self.eval_state, "status": "stopped",
                                                     "resume": identifier})
                checkpoint = self.eval_output / resume if resume else None
                for name in names:
                    if self.stop.is_set():
                        break
                    with self.lock:
                        self.eval_state["current_model"] = name
                    paths.append(run_model(client, pack, name, folder, args,
                                           on_task=progress, stop=self.stop,
                                           runtime=runtime, port=port,
                                           resume_from=checkpoint))
            completed = self.eval_state["done"] == self.eval_state["total"]
            outcome["status"] = "complete" if completed else "stopped"
        except (BenchError, OSError, PackError, ValueError) as exc:
            outcome["error"] = str(exc)
        except Exception:
            LOG.exception("Task evaluation failed")
            outcome["error"] = "The evaluation stopped. See the launcher log for details."
        finally:
            try:
                if paths:
                    runs = load_runs(paths)
                    rows = [row for run in runs for row in run["results"]]
                    if rows and all(row["status"] == "error" for row in rows):
                        outcome.update(status="failed", error="No tasks completed. "
                                       "Check the server and model, then retry.")
                    (folder / "report.md").write_text(render_eval(runs), encoding="utf-8")
                    outcome["report"] = f"/eval-reports/{identifier}/report.md"
                    if len(runs) == 2 and provider == "ollama":
                        outcome["verdict"] = verdict(runs, priority) if completed else {
                            "status": "inconclusive", "priority": priority}
                    if profile in WINDOWS:
                        outcome["windows"] = [context_evidence(run) for run in runs]
                    snapshot = self.references.current
                    outcome["reference_revision"] = snapshot["revision"]
                    decision = {k: outcome[k] for k in ("verdict", "windows", "context_info", "hardware_key",
                                 "reference_revision") if k in outcome}
                    write_evidence(folder, paths, profile, decision)
                    outcome["evidence"] = f"/eval-reports/{identifier}/evidence.zip"
                    outcome["pack"] = runs[0]["pack"]
                    if len(runs) == 2:
                        outcome["comparison"] = compare_runs(*runs)
                    elif profile in IFEVAL_PROFILES:
                        grades = [
                            [{"group": group, "id": key, "rep": rep, **item}
                             for (group, key, rep), item in attempt_index(run).items()]
                            for run in runs
                        ]
                        if len(runs) == 1:
                            outcome["grades"] = grades[0]
                        else:
                            outcome["grade_sets"] = grades
                    if profile.startswith("reasoning") or profile in ("agents", "programs"):
                        outcome["questions"] = {
                            t["id"]: t["system"] + "\n\n" + t["prompt"] for t in pack["tasks"]
                        }
                        outcome["answers"] = {
                            t["id"]: c["expected"] for t in pack["tasks"]
                            for c in t["checks"] if c["type"] == "exact"
                        }
                    outcome["results"] = [
                        {"model": run["model"]["name"], "digest": run["model"].get("digest"),
                         "quantization": run["model"].get("quantization"),
                         "summary": summarize_run(run),
                         "attempted": len(run["results"]),
                         "tasks": sorted(run["results"], key=lambda row: row["score"] == 1)[:20]
                         if run["pack"].get("benchmark") == "ifeval" else run["results"]}
                        for run in runs
                    ]
                    if provider == "ollama" and profile in EVAL_PROFILES:
                        for result, run in zip(outcome["results"], runs):
                            mark_unsupported(result, run["model"], pack)
                if provider == "ollama" and outcome["status"] == "stopped":
                    outcome["resume"] = identifier
                if resume and outcome["status"] == "failed" and not paths:
                    outcome["resume"] = resume
                if folder.exists():
                    state = {**self.eval_state, **outcome}
                    save(folder / "dashboard.json", state)
                    if (provider == "ollama" and outcome["status"] == "complete"
                            and outcome.get("verdict", {}).get("status") != "inconclusive"):
                        grades = guide_scores(state)
                        if grades and (profile not in WINDOWS or reps == 1):
                            contexts = {
                                result["digest"].removeprefix("sha256:"): check
                                for result, check in zip(state["results"], state.get("windows", []))
                                if check["matched"]
                            }
                            save(folder / "guide.json", dict(
                                hardware_key=state["hardware_key"], profile=profile,
                                pack=pack["sha256"], contexts=contexts, grades=grades,
                            ))
            except Exception:
                LOG.exception("Could not save task evaluation results")
                outcome.update(status="failed", error="Could not save the evaluation results.")
            finally:
                with self.lock:
                    self.eval_state.update(outcome)
                    if outcome.get("status") == "complete":
                        self.guide_key = None

    def compatible_test(self, name: str, port: int) -> dict | None:
        with self.lock:
            if self.busy():
                return None
            self.compatible_running = True
        try:
            with local_job(0, "LLM Bench hardware"), local_job(port, "OpenAI-compatible"):
                return bench_compatible.quick_text(port, name)
        finally:
            with self.lock:
                self.compatible_running = False

    def download(self, name: str) -> None:
        """Stream Ollama layer progress until the installed model is verified."""
        outcome = {"status": "failed", "error": "Ollama did not finish the download. Try again."}
        try:
            body = {"model": name, "stream": True}
            with local_job(self.ollama_port):
                minimum = MODEL_MINIMUM_OLLAMA_VERSIONS.get(name, MINIMUM_PULL_VERSION)
                if not supports_model_downloads(self.ollama_port, minimum):
                    if minimum == MINIMUM_PULL_VERSION:
                        outcome["update_required"] = True
                    else:
                        outcome["minimum_ollama_version"] = ".".join(map(str, minimum))
                    return
                with ollama_request(self.ollama_port, "/api/pull", body) as response:
                    for line in response:
                        if not line.strip():
                            continue
                        frame = read_object(line)
                        if frame.get("status") == "success":
                            break
                        total = count(frame.get("total"))
                        completed = count(frame.get("completed"))
                        progress = (completed * 100 // total
                                    if total and completed is not None and completed <= total
                                    else None)
                        with self.lock:
                            self.pull = {
                                "status": "running", "model": name, "layer_percent": progress,
                            }
                    else:
                        raise BenchError("Ollama closed the download before confirming success")
            if not any(row["name"] == name for row in installed_models(self.ollama_port)):
                raise BenchError("Ollama did not list the model after the download")
            outcome = {"status": "complete"}
        except BenchError as exc:
            outcome["error"] = f"{exc}. Check Ollama and retry."
        finally:
            with self.lock:
                self.pull = {**outcome, "model": name}

    def work(self, name: str, run_id: str, preset_id: str, port: int) -> None:
        """Run the same engine used by the CLI and release the job slot."""
        try:
            benchmark(name, port, self.output, run_id=run_id,
                      on_checkpoint=self.publish, stop=self.stop, preset_id=preset_id)
        except Exception:
            LOG.exception("Benchmark worker failed")
            with self.lock:
                self.error = "The benchmark worker stopped. See the launcher log for details."
        finally:
            with self.lock:
                self.running = False

    def publish(self, payload: bytes) -> None:
        """Publish the immutable checkpoint after the file has been replaced."""
        with self.lock:
            self.checkpoint = payload

    def snapshot(self, known: str | None = None) -> dict:
        """Load the latest checkpoint, including partially completed attempts."""
        with self.lock:
            identifier, running, error = self.latest, self.running, self.error
            payload = self.checkpoint
            pull = self.pull
            stopping = running and self.stop.is_set()
            quality_running = self.eval_state["status"] == "running"
            quality_stopping = quality_running and self.stop.is_set()
            auxiliary = quality_running or self.compatible_running
        files = []
        if identifier and payload and not running:
            folder = self.output / identifier
            if (folder / "result.json").is_file():
                files = list(REPORTS)
        revision = sha256(payload).hexdigest() if payload else None
        unchanged = bool(revision and revision == known)
        result = json.loads(payload) if payload and not unchanged else None
        return {"running": running, "stopping": stopping,
                "checkpoint": revision, "unchanged": unchanged,
                "result": result, "memory": memory_reading(result) if result else None,
                "error": error, "exports": files, "pull": pull, "ollama_port": self.ollama_port,
                "auxiliary": auxiliary, "quality_running": quality_running,
                "quality_stopping": quality_stopping}


class BenchHandler(BaseHTTPRequestHandler):
    """Serve a fixed dashboard and the local benchmark API."""

    server: BenchServer

    def log_message(self, format: str, *args: object) -> None:
        """Keep progress requests and bootstrap capabilities out of the launcher log."""
        if (self.path not in ("/api/run", "/api/eval") or self.command != "GET") \
                and not self.path.startswith("/bootstrap/"):
            super().log_message(format, *args)

    def accepts_gzip(self) -> bool:
        """Only use gzip when explicitly accepted without restrictions."""
        return "gzip" in self.headers.get("Accept-Encoding", "").lower().replace(" ", "").split(",")

    def respond(self, status: int, body: bytes, mime: str, filename: str = "",
                content_security_policy: str = "default-src 'self'; frame-ancestors 'none'",
                *, compressed: bool = False) -> None:
        """Return an uncached response with no external resource permissions."""
        compress = (len(body) >= 4096 and not filename and mime in {
            "application/json", "text/html", "text/css", "text/javascript",
            "application/javascript"} and not self.path.startswith("/bootstrap/")
            and self.accepts_gzip() and not compressed)
        if compress:
            body = gzip.compress(body, compresslevel=3)
        self.send_response(status)
        if compress or compressed:
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Vary", "Accept-Encoding")
        self.send_header("Content-Type", f"{mime}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", content_security_policy)
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(body)

    def respond_json(self, status: int, data: dict) -> None:
        """Encode an API response."""
        self.respond(status, json.dumps(data).encode(), "application/json")

    def bootstrap(self) -> bool:
        """Exchange a one-time capability for an origin-scoped browser credential."""
        match = re.fullmatch(r"/bootstrap/([A-Za-z0-9_-]{43})", self.path)
        if not match:
            return False
        host = f"127.0.0.1:{self.server.server_port}"
        if self.headers.get("Host") != host or not self.server.claim_bootstrap(match.group(1)):
            self.respond_json(403, {"error": "Open the dashboard from its launcher."})
            return True
        nonce = token_urlsafe(18)
        script = (
            f"sessionStorage.setItem('llm-bench-credential',"
            f"{json.dumps(self.server.credential)});location.replace('/');"
        )
        body = (
            "<!doctype html><meta name=\"referrer\" content=\"no-referrer\">"
            "<title>Opening LLM Bench</title>"
            f"<script nonce=\"{nonce}\">{script}</script>"
            "<p>Opening LLM Bench…</p>"
        ).encode()
        self.respond(
            200, body, "text/html",
            content_security_policy=(
                f"default-src 'none'; script-src 'nonce-{nonce}'; frame-ancestors 'none'"
            ),
        )
        return True

    def authenticated(self) -> bool:
        """Accept only this server launch's unguessable browser credential."""
        supplied = self.headers.get("X-LLM-Bench-Session")
        return supplied is not None and supplied.isascii() and compare_digest(supplied, self.server.credential)

    def local_request(self) -> bool:
        """Require this launch's credential and restrict browser API calls to this origin."""
        host = f"127.0.0.1:{self.server.server_port}"
        origin = self.headers.get("Origin")
        site = self.headers.get("Sec-Fetch-Site")
        public_asset = self.command == "GET" and (
            self.path in STATIC or self.path == "/favicon.ico"
        )
        same_origin = origin in (None, f"http://{host}") and site in (None, "none", "same-origin")
        authorized = self.authenticated() and same_origin and (
            self.command == "GET" or self.headers.get("X-LLM-Bench") == "1"
        )
        if self.headers.get("Host") == host and (public_asset or authorized):
            return True
        self.respond_json(403, {"error": "Open the dashboard from its launcher."})
        return False

    def do_GET(self) -> None:
        """Serve the page, job state, model selection, or a named export."""
        if self.bootstrap():
            return
        if not self.local_request():
            return
        if self.path in STATIC:
            name, mime = STATIC[self.path]
            self.respond(200, (ASSETS / name).read_bytes(), mime)
        elif self.path == "/favicon.ico":
            self.respond(204, b"", "image/x-icon")
        elif self.path == "/api/models":
            try:
                installed = installed_models(self.server.ollama_port)
                digests = {row["name"]: row["digest"].removeprefix("sha256:") for row in installed}
                matches = catalog_matches(installed)
                catalog_digests = {tag: digests[name] for tag, name in matches.items()}
                models = sorted(digests)
                self.respond_json(200, {"models": models, "starter": STARTER,
                                        "downloads_supported": supports_model_downloads(
                                            self.server.ollama_port),
                                        "model_digests": digests,
                                        "catalog_installed": matches,
                                        "catalog_digests": catalog_digests})
            except BenchError:
                self.respond_json(503, {"error": "Start Ollama, then refresh the model list.",
                                        "ollama_installed": ollama_installation_found()})
        elif self.path == "/api/run":
            self.respond_json(200, self.server.snapshot(self.headers.get("X-LLM-Bench-Checkpoint")))
        elif self.path == "/api/lm-studio/models":
            try:
                self.respond_json(200, {"models": sorted(lm_studio_models())})
            except BenchError as exc:
                self.respond_json(503, {"error": str(exc)})
        elif match := re.fullmatch(r"/api/compatible/models(?:/(jan|vllm|basalt|basalt-alt))?", self.path):
            try:
                port = COMPATIBLE_PORTS.get(match[1], self.server.compatible_port)
                self.respond_json(200, {"models": bench_compatible.models(port), "port": port})
            except BenchError as exc:
                self.respond_json(503, {"error": str(exc)})
        elif self.path == "/api/eval":
            with self.server.lock:
                state = {**self.server.eval_state, "stopping": self.server.stop.is_set()}
            if self.headers.get("X-LLM-Bench-View") == "guide":
                if self.server.guide_key is None:
                    self.server.refresh_scores(read_hardware())
                self.respond_json(200, self.server.guide)
                return
            if self.headers.get("X-LLM-Bench-View") == "quality":
                if state.get("report") and state["report"] == self.headers.get("X-LLM-Bench-Report"):
                    for key in ("results", "questions", "answers", "comparison", "grades", "grade_sets"):
                        state.pop(key, None)
                elif state.get("results"):
                    # Only immutable, completed reports can reuse the compressed view.
                    report = state.get("report")
                    cacheable = (report and state["status"] == "complete"
                                 and not state["stopping"] and self.accepts_gzip())
                    cached = self.server.quality_cache
                    if cacheable and cached and cached[0] == report:
                        self.respond(200, cached[1], "application/json", compressed=True)
                        return
                    # Full measurements remain in the raw API and downloadable evidence.
                    omit = {"turn_evidence", "requested", "residency", "started_at",
                            "answered_at", "gpu_mem_mb", "thinking_chars"}
                    state["results"] = [
                        {**result, "tasks": [
                            {k: v for k, v in task.items() if k not in omit}
                            for task in result["tasks"]
                        ]} for result in state["results"]
                    ]
                    if cacheable:
                        body = gzip.compress(json.dumps(state).encode(), compresslevel=3)
                        with self.server.lock:
                            if self.server.eval_state.get("report") == report:
                                self.server.quality_cache = (report, body)
                        self.respond(200, body, "application/json", compressed=True)
                        return
            self.respond_json(200, state)
        elif match := re.fullmatch(r"/eval-reports/([a-f0-9]{32})/(report\.md|evidence\.zip)", self.path):
            folder = self.server.eval_output / match[1]
            try:
                body = (folder / match[2]).read_bytes()
            except OSError:
                self.respond_json(404, {"error": "Evaluation report not found."})
            else:
                if match[2] == "evidence.zip":
                    self.respond(200, body, "application/zip", "task-evidence.zip")
                else:
                    self.respond(200, body, "text/markdown", "task-eval-report.md")
        elif self.path == "/api/quality-history":
            self.respond_json(200, {"reports": self.server.quality_history()})
        elif match := re.fullmatch(r"/api/quality-history/([a-f0-9]{32})", self.path):
            state = self.server.saved_quality(match[1])
            if state is None:
                self.respond_json(404, {"error": "Saved quality report unavailable."})
            else:
                self.respond_json(200, state)
        elif self.path == "/api/history":
            revision, runs = self.server.history_snapshot()
            if self.headers.get("X-LLM-Bench-History") == revision:
                self.respond_json(200, {"unchanged": True, "revision": revision})
            else:
                self.respond_json(200, {"runs": runs, "revision": revision})
        elif self.path == "/api/guide":
            guide = model_guide()
            self.server.refresh_scores(guide["hardware"])
            refs = self.server.references
            guide["references"] = dict(refs.current, enabled=refs.enabled)
            self.respond_json(200, guide)
        elif self.path == "/api/presets":
            self.respond_json(200, {"presets": [
                {**PRESETS[key], "label": label} for key, label in LABELS.items()
            ]})
        else:
            match = re.fullmatch(r"/reports/([a-f0-9]{32})/(result\.json|summary\.md)", self.path)
            if match:
                identifier, name = match.groups()
                with self.server.lock:
                    active = self.server.running and identifier == self.server.latest
                if active:
                    self.respond_json(409, {"error": "A benchmark is still running."})
                    return
                folder = self.server.output / identifier
                try:
                    try:
                        body = (folder / name).read_bytes()
                    except FileNotFoundError:
                        if name != "summary.md":
                            raise
                        body = replay_result(folder / "result.json").encode("utf-8")
                except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
                    pass
                else:
                    self.respond(200, body, REPORTS[name], name)
                    return
            self.respond_json(404, {"error": "Resource not found"})

    def do_POST(self) -> None:
        """Start a benchmark for the selected installed model."""
        if not self.local_request():
            return
        if self.path == "/api/run/stop":
            if self.server.request_stop():
                self.respond_json(202, {"stopping": True})
            else:
                self.respond_json(409, {"error": "The benchmark has already finished."})
            return
        if self.path not in ("/api/run", "/api/pull", "/api/eval", "/api/compatible/run",
                             "/api/references", "/api/context"):
            self.respond_json(404, {"error": "Resource not found"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            preset_id = SHORT
            compatible_port = self.server.compatible_port
            if length == 0 and self.path == "/api/pull":
                name = STARTER
            elif 1 <= length <= 2048 and self.headers.get_content_type() == "application/json":
                payload = json.loads(self.rfile.read(length))
                if self.path == "/api/references":
                    self.update_references(payload)
                    return
                if self.path == "/api/context":
                    self.context_request(payload)
                    return
                if self.path == "/api/eval":
                    self.start_eval_request(payload)
                    return
                name = payload["model"]
                preset_id = payload.get("preset", SHORT)
                if self.path == "/api/compatible/run":
                    provider = payload.get("provider", "compatible")
                    if provider != "compatible":
                        compatible_port = COMPATIBLE_PORTS[provider]
            else:
                raise ValueError
            if not isinstance(name, str) or not name.strip():
                raise ValueError
        except (ValueError, KeyError, TypeError):
            self.respond_json(400, {"error": "Choose an installed model."})
            return
        if self.path == "/api/compatible/run":
            try:
                result = self.server.compatible_test(name, compatible_port)
            except (BenchError, OSError) as exc:
                self.respond_json(503, {"error": str(exc)})
            else:
                if result is None:
                    self.respond_json(409, {"error": "Wait for the current download or test."})
                else:
                    self.respond_json(200, result)
            return
        if self.path == "/api/pull":
            if name not in MODELS:
                self.respond_json(400, {"error": "Choose a model from the starter guide."})
                return
            accepted = self.server.start_pull(name)
        else:
            if not isinstance(preset_id, str) or preset_id not in PRESETS:
                self.respond_json(400, {"error": "Choose a supported benchmark preset."})
                return
            provider = payload.get("provider", "compatible")
            if not isinstance(provider, str) or provider not in ("compatible", *COMPATIBLE_PORTS):
                self.respond_json(400, {"error": "Choose a supported local server."})
                return
            accepted = self.server.start(name, preset_id, provider)
        if accepted:
            self.respond_json(202, {"running": True})
        else:
            self.respond_json(409, {"error": "Wait for the current download or benchmark."})

    def update_references(self, payload: dict) -> None:
        """Update public evidence without sending any local values."""
        action = payload.get("action") if isinstance(payload, dict) else None
        if action not in ("manual", "enable", "disable", "auto"):
            self.respond_json(400, {"error": "Invalid update option."})
            return
        refs = self.server.references
        try:
            self.respond_json(200, dict(refs.refresh(action), enabled=refs.enabled))
        except (OSError, ValueError, KeyError, AttributeError, TypeError, OverflowError):
            self.respond_json(503, {"error": "Update failed. Keeping the last valid data."})

    def context_request(self, payload: dict) -> None:
        """Read metadata only from the configured loopback Ollama server."""
        try:
            names, profile = payload["models"], payload["profile"]
            if (not isinstance(names, list) or not 1 <= len(names) <= 2
                    or not all(isinstance(n, str) for n in names) or profile not in WINDOWS):
                raise ValueError
            client = Ollama(f"http://127.0.0.1:{self.server.ollama_port}", 15)
            self.respond_json(200, inspect_context(client, names, profile))
        except (BenchError, OSError, ValueError, KeyError, TypeError):
            self.respond_json(400, {"error": "Could not read the local model limits."})

    def start_eval_request(self, payload: dict) -> None:
        if not isinstance(payload, dict):
            self.respond_json(400, {"error": "Choose a supported task evaluation."})
            return
        provider = payload.get("provider", "ollama")
        if provider not in ("ollama", "lm-studio", "compatible", *COMPATIBLE_PORTS):
            self.respond_json(400, {"error": "Choose a supported local runtime."})
            return
        resume = payload.get("resume")
        if resume is not None and (not isinstance(resume, str) or not RUN_ID.fullmatch(resume)):
            self.respond_json(400, {"error": "Invalid checkpoint."})
            return
        models = payload.get("models")
        profile = payload.get("profile", "quick")
        reps = payload.get("reps", 1)
        think = payload.get("think", "off")
        if provider != "ollama":
            think = "server dependent"
        priority = payload.get("priority", "passes")
        valid = (priority in PRIORITIES and isinstance(models, list) and 1 <= len(models) <= 3
                 and all(isinstance(name, str) and name.strip() for name in models)
                 and len({slug(name)[:120].casefold() for name in models}) == len(models)
                 and isinstance(profile, str)
                 and (profile in EVAL_PROFILES or profile in IFEVAL_PROFILES
                      or profile in WINDOWS and provider == "ollama" and think == "off")
                 and type(reps) is int and reps in (1, 2, 3)
                 and (profile not in IFEVAL_PROFILES or reps == 1)
                 and (provider != "ollama" or think in ("off", "on", "default")
                      or think == "off-matched" and profile.startswith("reasoning")
                      or profile in ("reasoning96", "reasoning-advanced", "reasoning-intermediate")
                      and isinstance(think, str) and think in BUDGETS))
        if not valid:
            self.respond_json(400, {"error": "Choose distinct models and supported evaluation settings."})
        elif self.server.start_eval(models, profile, reps, think, provider, resume, priority):
            self.respond_json(202, {"running": True})
        else:
            self.respond_json(409, {"error": "Wait for the current download or test."})


def reopen_from_console(server: BenchServer, url: str) -> None:
    """Issue a fresh one-time dashboard login whenever Enter is pressed."""
    LOG.info("Press Enter here to reopen the running dashboard. Keep this window open during a test.")
    while True:
        try:
            input()
        except (EOFError, OSError):
            return
        try:
            entry = server.browser_entry(url)
        except OSError:
            LOG.exception("Could not reopen the dashboard")
        else:
            LOG.info("Open %s", entry)
            webbrowser.open(entry)


def main(launcher: Callable[[BenchServer, str], None] | None = None) -> int:
    """Handle grader subprocesses before starting either dashboard launcher."""
    if sys.argv[1:] == ["--program-worker"]:
        from program_grader import worker

        return worker()


    parser = argparse.ArgumentParser(description=__doc__)
    bundled = getattr(sys, "frozen", False)
    output = Path("results") / "short-v1"
    if bundled:
        if sys.platform == "darwin":
            app_data = Path.home() / "Library" / "Application Support"
        else:
            app_data = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        output = app_data / "LLM Bench" / output
    parser.add_argument("--port", type=int, default=0 if bundled else 8765, help="Dashboard port")
    parser.add_argument("--ollama-port", type=int, default=11434, help="Local Ollama port")
    parser.add_argument("--compatible-port", type=int, default=8080,
                        help="Local OpenAI-compatible server port")
    parser.add_argument("--out", type=Path, default=output)
    parser.add_argument("--no-browser", action="store_true", help="Skip automatic browser launch")
    parser.add_argument("--replay", type=Path, help="Verify a JSON report and output its Markdown")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if args.replay:
        try:
            sys.stdout.write(replay_result(args.replay))
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            LOG.error("%s", exc)
            return 1
        return 0
    with BenchServer(args.port, args.ollama_port, args.out, args.compatible_port) as server:
        url = f"http://127.0.0.1:{server.server_port}"
        LOG.info("Reports: %s", args.out.resolve())
        if launcher is not None and not args.no_browser:
            launcher(server, url)
            return 0
        entry = server.browser_entry(url)
        LOG.info("Open %s", entry)
        if bundled and not args.no_browser:
            Thread(target=webbrowser.open, args=(entry,), daemon=True).start()
        if not args.no_browser and sys.stdin is not None and sys.stdin.isatty():
            Thread(target=reopen_from_console, args=(server, url), daemon=True).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            LOG.info("Dashboard stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
