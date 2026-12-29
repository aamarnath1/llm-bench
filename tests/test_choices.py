"""Offline checks for the guided comparison and public reference updates."""

from copy import deepcopy
from hashlib import sha1
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from bench_choices import WINDOWS, context_evidence, context_info, context_pack, verdict
from bench_references import ROWS, References, extract


def sample(name: str, score: int, wait: float) -> dict:
    """Make one fully observed comparison attempt."""
    row = dict(status="ok", score=score, stop="answered", text="answer", rep=1, id="first",
               group="retrieve", requested=dict(num_ctx=8192), metrics=dict(ttft_s=wait),
               residency=dict(context_length=8192, size=1000))
    return dict(model=dict(name=name, digest=name), runtime="Ollama", ollama_version="fixture",
                pack=dict(name="quick", tasks=1), settings=dict(reps=1), finished_at="done",
                results=[row])


class Choices(TestCase):
    def test_comparison(self) -> None:
        """The user's priority determines a winner independently of order."""
        a, b = sample("A", 1, 2), sample("B", 0, 1)
        for pair in ([a, b], [b, a]):
            self.assertEqual(verdict(pair, "passes")["winner"], "A")
            self.assertEqual(verdict(pair, "wait")["winner"], "B")
            self.assertEqual(verdict(pair, "memory")["status"], "tie")
        for invalid in (a, dict(b, finished_at=None), dict(b, results=[]),
                        dict(b, settings=dict(reps=2)), dict(b, ollama_version="other")):
            self.assertEqual(verdict([a, invalid], "passes")["status"], "inconclusive")
        for change in (dict(status="timeout"), dict(output_limit=True), dict(residency={}),
                       dict(metrics={}), dict(requested=dict(num_ctx=4096))):
            bad = deepcopy(b)
            bad["results"][0].update(change)
            self.assertEqual(verdict([a, bad], "wait")["status"], "inconclusive")

    def test_invalid_measurements(self) -> None:
        """Bad measurements cannot win a speed or size comparison."""
        a, b = sample("A", 1, 2), sample("B", 0, 1)
        for value in (-1, True, float("inf")):
            a["results"][0]["metrics"]["ttft_s"] = value
            a["results"][0]["residency"]["size"] = value
            for metric in ("wait", "memory"):
                self.assertEqual(verdict([a, b], metric)["status"], "inconclusive")
        b["model"]["digest"] = "sha256:A"
        self.assertEqual(verdict([a, b], "passes")["status"], "inconclusive")

    def test_context(self) -> None:
        """A configured window alone cannot qualify an answer."""
        for profile, size in WINDOWS.items():
            pack = context_pack(profile)
            self.assertEqual(len(pack["tasks"]), 4)
            self.assertEqual(pack["options"]["num_ctx"], size)
            self.assertEqual(pack["sha256"], context_pack(profile)["sha256"])
        run = sample("A", 1, 1)
        run["pack"]["options"] = dict(num_ctx=8192)
        row = run["results"][0]
        for count, passed in ((None, False), (2000, False), (7000, True), (8192, False)):
            row["metrics"]["prompt_tokens"] = count
            self.assertEqual(context_evidence(run)["passed"], passed)
        row["metrics"]["prompt_tokens"] = 7000
        row["residency"]["context_length"] = 4096
        self.assertFalse(context_evidence(run)["matched"])

    def test_cache(self) -> None:
        """Only the KV cache should double at twice the context."""
        meta = {"general.architecture": "llama", "llama.block_count": 32,
                "llama.attention.head_count": 32, "llama.attention.head_count_kv": 8,
                "llama.embedding_length": 4096}
        a, b = [context_info(meta, n, 10**9) for n in (8192, 16384)]
        self.assertEqual(a["cache"], 1024**3)
        self.assertEqual(b["estimate"] - a["estimate"], a["cache"])
        meta["llama.attention.sliding_window"] = 2048
        self.assertIsNone(context_info(meta, 8192, 10**9)["estimate"])
        self.assertIsNone(context_info({}, 8192, 10**9)["estimate"])

    def test_import(self) -> None:
        """Malformed, duplicate, stale or interrupted updates cannot replace valid data."""
        rows = []
        for base, agent, effort, quant, passed, low, high, gpu, unified in ROWS:
            label = "Qwen4" if base.startswith("Qwen4-") else base
            suffix = f", {effort}" if effort != "default" else ""
            if agent == "Pi":
                suffix += ", Pi"
            rows.append(dict(base_model=base, quant=quant, engine="llama.cpp", harness=agent,
                             model=f"{label} {quant} (llama.cpp{suffix})", total=113,
                             reasoning_effort=effort, passed=passed, ci_low=low, ci_high=high,
                             min_vram_gb=gpu, min_unified_gb=unified, serving="llama.cpp on H200,",
                             pass_rate=round(100 * passed / 113, 1)))
        info = dict(label="build_rows.py",
                    value="DeepSWE all 113 tasks, 1 attempt unscored tasks counted as failures")
        data = json.dumps(dict(rows=rows, meta=[info])).encode()
        self.assertEqual(extract(data), ROWS)
        for invalid in (rows[:-1] + [dict(rows[-1], graded_tasks=112)], rows[:-1], rows + rows, [dict(rows[0], total=114)] + rows[1:],
                        [dict(rows[0], model="other")] + rows[1:]):
            with self.assertRaises(ValueError):
                extract(json.dumps(dict(rows=invalid, meta=[info])).encode())
        blob = sha1(f"blob {len(data)}\0".encode() + data, usedforsecurity=False).hexdigest()
        item = dict(rfilename="results.json", size=len(data), blobId=blob)
        meta = dict(sha="a" * 40, lastModified="2026-12-30T00:00:00Z", siblings=[item])
        with TemporaryDirectory() as folder, patch("bench_references.fetch") as fetch:
            refs = References(Path(folder))
            refs.refresh("auto")
            fetch.assert_not_called()
            fetch.side_effect = [json.dumps(meta), data]
            saved = refs.refresh("enable")
            refs.refresh("auto")
            self.assertEqual(fetch.call_count, 2)
            fetch.side_effect = [json.dumps(meta), data + b" ", OSError(),
                                 json.dumps(dict(meta, lastModified="2026-12-27T00:00:00Z"))]
            for error in (ValueError, OSError, ValueError):
                with self.assertRaises(error):
                    refs.refresh("manual")
                self.assertEqual(References(Path(folder)).current, saved)
            refs.refresh("disable")
            self.assertFalse(References(Path(folder)).enabled)
