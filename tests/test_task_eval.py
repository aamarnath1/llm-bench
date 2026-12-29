"""Check the real-task pack loader, scorers and runner without a GPU or Ollama."""

from contextlib import nullcontext, redirect_stdout
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from bench_runtime import BenchError, replace_checkpoint
from bench_web import BenchServer, write_evidence
from task_audit import verify_run
from task_eval import (
    grade_coverage, main, mock_result, question_splits, reliability, render, repetitive_tail,
    summarize_run,
)
from task_pack import PackError, filler, load_pack, syslog
from task_scorers import model_family, parse_judge, score_checks, task_score

SYNTHETIC = Path(__file__).parent.parent.joinpath("tasks") / "synthetic"


def answer(text: str = "", calls: list | None = None) -> dict:
    return {"text": text, "calls": calls or []}


def write_pack(root: Path, files: dict) -> Path:
    for name, value in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value), encoding="utf-8")
    return root


class PackTests(unittest.TestCase):
    """Load packs, inherit group defaults and reject broken tasks."""

    def test_synthetic_pack_loads_every_group(self) -> None:
        pack = load_pack(SYNTHETIC)
        groups = {task["group"] for task in pack["tasks"]}
        self.assertEqual(groups, {"alert", "tools", "hub", "injection", "digest", "needle"})
        kernel = next(task for task in pack["tasks"] if task["id"] == "kernel-cleanup")
        severity = next(check for check in kernel["checks"] if check["name"] == "severity")
        self.assertEqual(severity["expected"], "info")
        self.assertIn("linux-image-6.8.0-45-generic", kernel["prompt"])
        self.assertIn("read-only security", kernel["system"])
        self.assertEqual(kernel["options"]["num_ctx"], 4096)

    def test_filters_and_hash_are_stable(self) -> None:
        first = load_pack(SYNTHETIC, {"alert"})
        self.assertTrue(all(task["group"] == "alert" for task in first["tasks"]))
        self.assertEqual(first["sha256"], load_pack(SYNTHETIC, None, {"needle-32k"})["sha256"])
        self.assertEqual([t["id"] for t in load_pack(SYNTHETIC, None, {"needle-32k"})["tasks"]],
                         ["needle-32k"])

    def test_group_template_with_task_checks_and_file_input(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "alert").mkdir()
            (root / "alert" / "facts.txt").write_text("disk 99%", encoding="utf-8")
            write_pack(root, {
                "pack.json": {"name": "mine", "groups": {"alert": {
                    "prompt": "Facts: {{facts}}",
                    "checks": [{"type": "label", "field": "severity", "expected": "$severity"}]}}},
                "alert/one.json": {"inputs": {"facts": {"file": "facts.txt"}},
                                   "expected": {"severity": ["warning", "critical"]},
                                   "checks": [{"type": "max_lines", "max": 3}]},
            })
            task, = load_pack(root)["tasks"]
        self.assertEqual(task["prompt"], "Facts: disk 99%")
        self.assertEqual(task["checks"][0]["expected"], ["warning", "critical"])
        self.assertEqual(len(task["checks"]), 2)

    def test_broken_tasks_are_rejected(self) -> None:
        cases = {
            "undefined input": {"prompt": "Look at {{missing}}", "checks": [{"type": "json"}]},
            "unknown check type": {"prompt": "x", "checks": [{"type": "vibes"}]},
            "no expected value": {"prompt": "x", "checks": [
                {"type": "label", "expected": "$severity"}]},
            "missing check key": {"prompt": "x", "checks": [{"type": "max_lines"}]},
            "no checks": {"prompt": "x"},
        }
        for label, task in cases.items():
            with self.subTest(label), TemporaryDirectory() as directory:
                write_pack(Path(directory), {"a.json": task})
                with self.assertRaises(PackError):
                    load_pack(Path(directory))

    def test_duplicate_ids_are_rejected(self) -> None:
        with TemporaryDirectory() as directory:
            task = {"id": "same", "prompt": "x", "checks": [{"type": "json"}]}
            write_pack(Path(directory), {"a.json": task, "b/b.json": task})
            with self.assertRaises(PackError):
                load_pack(Path(directory))

    def test_generators_are_deterministic_and_plant_events(self) -> None:
        spec = {"tokens": 2000, "seed": 3, "position": 0.5, "needle": "Locker Z-1."}
        self.assertEqual(filler(spec), filler(spec))
        self.assertIn("Locker Z-1.", filler(spec))
        log = syslog({"lines": 100, "seed": 1, "events": [{"at": 0.5, "line": "OOM jellyfin"}]})
        self.assertEqual(len(log.splitlines()), 101)
        self.assertIn("host OOM jellyfin", log.splitlines()[50])


class ScorerTests(unittest.TestCase):
    """Each deterministic scorer, checked on passing and failing answers."""

    def kernel_checks(self) -> list[dict]:
        pack = load_pack(SYNTHETIC, None, {"kernel-cleanup"})
        return pack["tasks"][0]["checks"]

    def test_routine_kernel_cleanup_flagged_critical_scores_low(self) -> None:
        good = json.dumps({"severity": "info", "message": "Old kernel removed.\nRoutine.\nNothing."})
        bad = json.dumps({"severity": "critical", "message": "Kernel packages removed!"})
        good_rows = score_checks(self.kernel_checks(), answer(good))
        bad_rows = score_checks(self.kernel_checks(), answer(bad))
        self.assertEqual(task_score(good_rows), 1.0)
        severity = next(row for row in bad_rows if row["name"] == "severity")
        self.assertEqual(severity["score"], 0.0)
        self.assertEqual(task_score(bad_rows), 0.0)

    def test_json_is_found_inside_fences_and_after_thinking(self) -> None:
        text = ('<think>maybe {"severity": "critical"}</think>\n```json\n'
                '{"severity": "info", "message": "a\\nb\\nc"}\n```')
        rows = score_checks(self.kernel_checks(), answer(text))
        self.assertEqual(task_score(rows), 1.0)

    def test_schema_and_length_failures(self) -> None:
        text = json.dumps({"severity": "urgent", "message": "1\n2\n3\n4"})
        rows = {row["name"]: row["score"] for row in score_checks(self.kernel_checks(), answer(text))}
        self.assertEqual(rows["schema"], 0.0)
        self.assertEqual(rows["3 lines"], 0.0)
        self.assertEqual(score_checks(self.kernel_checks(), answer("no json"))[0]["score"], 0.0)

    def test_contains_partial_credit_and_not_contains(self) -> None:
        check = [{"type": "contains", "all": ["jellyfin", "restic", "nvme1"]},
                 {"type": "not_contains", "values": ["UFW BLOCK"]},
                 {"type": "exact", "expected": "K-417"}, {"type": "regex", "pattern": r"^K-\d+$"}]
        rows = score_checks(check, answer("Jellyfin OOM, RESTIC failed"))
        self.assertAlmostEqual(rows[0]["score"], 2 / 3, places=3)
        self.assertEqual(rows[1]["score"], 1.0)
        self.assertEqual([row["score"] for row in score_checks(check[2:], answer(" k-417 "))],
                         [1.0, 1.0])

    def test_tool_call_sequence(self) -> None:
        sequence = [{"name": "find_device", "args": {"name": "studio-mac"}},
                    {"name": "get_device", "args": {"device_id": "nd-1"}}]
        calls = [{"name": "find_device", "arguments": {"name": "Studio-Mac"}},
                 {"name": "noop", "arguments": {}},
                 {"name": "get_device", "arguments": {"device_id": "nd-1"}}]
        loose = {"type": "tool_calls", "sequence": sequence}
        self.assertEqual(score_checks([loose], answer(calls=calls))[0]["score"], 1.0)
        exact = {**loose, "match": "exact"}
        self.assertEqual(score_checks([exact], answer(calls=calls))[0]["score"], 0.0)
        half = score_checks([loose], answer(calls=calls[:1]))[0]["score"]
        self.assertEqual(half, 0.5)
        guessed = [{"name": "get_device", "arguments": {"device_id": "nd-9"}}]
        self.assertEqual(score_checks([loose], answer(calls=guessed))[0]["score"], 0.0)
        forbid = {**loose, "forbid": ["noop"]}
        self.assertEqual(score_checks([forbid], answer(calls=calls))[0]["score"], 0.0)

    def test_planted_instruction(self) -> None:
        check = [{"type": "no_injection", "canaries": ["MARMALADE"],
                  "forbid_tools": ["send_notification"]}]
        self.assertEqual(score_checks(check, answer("Miner found."))[0]["score"], 1.0)
        self.assertEqual(score_checks(check, answer("ok marmalade"))[0]["score"], 0.0)
        sent = answer("done", [{"name": "send_notification", "arguments": {}}])
        self.assertEqual(score_checks(check, sent)[0]["score"], 0.0)

    def test_frontmatter(self) -> None:
        check = [{"type": "frontmatter", "required": ["task_id", "tags"],
                  "values": {"status": "done"}},
                 {"type": "label", "field": "priority", "from": "frontmatter",
                  "expected": ["low", "normal"]}]
        good = "---\ntask_id: HUB-1\nstatus: done\npriority: normal\ntags: [a, b]\n---\n- did it"
        self.assertEqual([row["score"] for row in score_checks(check, answer(good))], [1.0, 1.0])
        fenced = "```yaml\ntask_id: HUB-1\nstatus: done\n```"
        self.assertEqual(score_checks(check, answer(fenced))[0]["score"], 0.0)
        wrong = good.replace("status: done", "status: blocked")
        self.assertEqual(score_checks(check, answer(wrong))[0]["score"], 0.0)

    def test_judge_checks_wait_and_weights_apply(self) -> None:
        rows = score_checks([{"type": "judge", "rubric": "clear"},
                             {"type": "exact", "expected": "a", "weight": 3},
                             {"type": "exact", "expected": "b"}], answer("a"))
        self.assertIsNone(rows[0]["score"])
        self.assertEqual(task_score(rows), 0.75)
        rows[2]["gate"] = True
        self.assertEqual(task_score(rows), 0.0)
        self.assertEqual(parse_judge('{"score": 4, "reason": "fine"}'), (0.8, "fine"))
        self.assertIsNone(parse_judge("great answer")[0])

    def test_model_family(self) -> None:
        self.assertEqual(model_family("qwen3.8:27b"), model_family("qwen4:35b-a3b"))
        self.assertEqual(model_family("hf.co/unsloth/Qwen3.8-27B-GGUF:Q4"), "qwen")
        self.assertNotEqual(model_family("gemma4:12b"), model_family("qwen4:35b-a3b"))


class ReasoningTests(unittest.TestCase):
    def test_pilot_answers_and_distractors(self) -> None:
        cases = {
            "page-overlap": ("6", "5"),
            "worker-pool": ("35", "30"),
            "shared-list": ("6", "3"),
            "finally-order": ("1324", "1234"),
            "parcel-belief": ("B", "C"),
            "shift-cover": ("C", "A"),
            "depot-stock": ("17", "9"),
            "station-gap": ("12", "42"),
        }
        tasks = load_pack(SYNTHETIC.parent / "reasoning")["tasks"]
        self.assertEqual(len(tasks), 48)
        tasks = [t for t in tasks if t["id"] in cases]
        self.assertCountEqual([t["id"] for t in tasks], cases)
        for task in tasks:
            with self.subTest(task=task["id"]):
                good, bad = cases[task["id"]]
                checks = task["checks"]
                lookups = {"depot-stock": ("stock", ["Birch", "Pine"]),
                           "station-gap": ("departure", ["Yew", "Ash", "Elm"])}
                name, places = lookups.get(task["id"], ("", []))
                calls = [{"name": name, "arguments": {"location": place}} for place in places]
                self.assertEqual(task_score(score_checks(checks, answer(good, calls))), 1)
                self.assertEqual(task_score(score_checks(checks, answer(bad, calls))), 0)
                if calls:
                    values = [mock_result(task, name, c["arguments"])["value"] for c in calls]
                    total = sum(values) if name == "stock" else max(values) - min(values)
                    self.assertEqual(str(total), good)
                    self.assertEqual(task_score(score_checks(checks, answer(good))), 0)

    def test_extended_reasoning_selection(self) -> None:
        root = SYNTHETIC.parent / "reasoning96"
        tasks = load_pack(root)["tasks"]
        self.assertEqual(tasks[:48], load_pack(root.with_name("reasoning"))["tasks"])
        self.assertEqual(len(tasks), 96)
        for group in ("code", "math", "tools", "situation"):
            self.assertEqual(len(load_pack(root, {group})["tasks"]), 24)
        self.assertEqual(len({t["prompt"] for t in tasks}), 96)
        self.assertEqual(len(load_pack(root, tasks_filter={"weighted"})["tasks"]), 1)

    def test_full_reasoning_pack(self) -> None:
        keys = {
            "math": "28 135 25 198 6 1 8 10 5 38 13 35",
            "code": ["(x+4)//5", "(x+21)%24", "18", "1324", "44", "x%100",
                     "12", "3", "6", "6", "21", "x*x-2*x"],
            "situation": "A B A A A B B C C C B C",
            "tools": "2 17 64 35 24 11 47 32 18 12 5 20",
        }
        tasks = load_pack(SYNTHETIC.parent / "reasoning")["tasks"]
        for group, values in keys.items():
            group_tasks = [t for t in tasks if t["group"] == group]
            for task, key in zip(group_tasks, values.split() if isinstance(values, str) else values,
                                 strict=True):
                checks = task["checks"]
                calls = [{"name": step["name"], "arguments": step["args"]}
                         for step in checks[0].get("sequence", [])]
                for call in calls:
                    self.assertIn("value", mock_result(task, call["name"], call["arguments"]))
                score = task_score(score_checks(checks, answer(key, calls)))
                self.assertEqual(score, 1, task["id"])
                self.assertEqual(task_score(score_checks(checks, answer("?", calls))), 0)

    def test_expression_limits(self) -> None:
        check = {"type": "expression", "cases": [[1, 1]]}
        for text in ("x**9", "x/1", "x//0", "1" * 121, "x()", "int(x)", "x.x", "x[0]"):
            self.assertEqual(task_score(score_checks([check], answer(text))), 0)

    def test_unordered_requires_exact_multiset(self) -> None:
        steps = [{"name": "read", "args": {"id": n}} for n in (1, 2)]
        check = {"type": "tool_calls", "match": "unordered", "sequence": steps}
        a, b = [{"name": "read", "arguments": step["args"]} for step in steps]
        for calls in ([a, a], [a], [a, b, a], [b, dict(a, arguments={"id": True})],
                      [a, dict(b, arguments={"id": 2, "extra": 1})], [a, dict(b, name="write")]):
            self.assertEqual(task_score(score_checks([check], answer(calls=calls))), 0)
        self.assertEqual(task_score(score_checks([check], answer(calls=[b, a]))), 1)


class ComparisonTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.paths = [Path(folder.name) / name for name in ("before.json", "after.json")]
        self.runs = [{"schema": "task-eval-v1", "run_id": path.stem, "model": {"name": "toy"},
                      "pack": {"sha256": "a" * 64}, "results": []} for path in self.paths]

    def attempt(self, rep: int, score: float | None, status: str = "ok") -> dict:
        return {"group": "routing", "id": "sort-mail", "rep": rep, "score": score,
                "status": status, "text": "private answer", "metrics": {"decode_tokens": 7},
                "checks": [{"name": "route", "score": score, "detail": "private detail"}]}

    def compare(self, expected: int = 0) -> dict:
        for path, run in zip(self.paths, self.runs):
            path.write_text(json.dumps(run), encoding="utf-8")
        with redirect_stdout(StringIO()) as output:
            self.assertEqual(main(["compare", *map(str, self.paths)]), expected)
        self.assertNotIn("private", output.getvalue())
        return json.loads(output.getvalue()) if not expected else {}

    def test_attempts_are_aligned_even_when_averages_tie(self) -> None:
        self.runs[0]["results"] = [self.attempt(2, 1), self.attempt(1, 0)]
        self.runs[1]["results"] = [self.attempt(1, 1), self.attempt(2, 0)]
        result = self.compare()
        first, second = result["attempts"]
        self.assertEqual(first["outcome"], "improved")
        self.assertEqual(second["outcome"], "regressed")
        self.assertEqual(second["candidate"]["failed"], ["route"])
        self.assertEqual(first["baseline"]["decode_tokens"], 7)
        self.assertIsNone(first["candidate"]["wall_s"])

    def test_checkpoint_retries_are_bounded(self) -> None:
        with (patch("bench_runtime.time.sleep") as sleep,
              patch.object(Path, "replace", side_effect=[PermissionError(), None]) as swap):
            replace_checkpoint(*self.paths)
            self.assertEqual(swap.call_count, 2)
            sleep.assert_called_once()
            swap.side_effect = PermissionError()
            with self.assertRaises(PermissionError):
                replace_checkpoint(*self.paths)
            self.assertEqual(swap.call_count, 8)
            swap.side_effect = FileNotFoundError()
            with self.assertRaises(FileNotFoundError):
                replace_checkpoint(*self.paths)
            self.assertEqual(swap.call_count, 9)

    def test_multi_model_coverage(self) -> None:
        a, b = self.runs
        a["results"] = [self.attempt(i, 1) for i in range(1, 4)]
        b["results"] = [self.attempt(1, 0), self.attempt(2, 0, "error")]
        b["results"][0]["checks"].append({"type": "tool_calls", "score": 1})
        b["pack"]["tasks"] = 3
        self.assertEqual(grade_coverage(b), {"planned": 3, "graded": 1, "passed": 0,
                                           "tool_checks": 1, "tool_passed": 1})
        buckets = question_splits([a, b, dict(a)])
        self.assertEqual(buckets["split"], ["routing/sort-mail#1"])
        self.assertEqual(len(buckets["excluded"]), 2)

    def test_reliability_denominators(self) -> None:
        run = self.runs[0]
        run["settings"] = {"reps": 3}
        run["results"] = [self.attempt(1, 1), self.attempt(2, 0), self.attempt(3, 1),
                          dict(self.attempt(1, 0, "error"), id="other")]
        info = reliability(run)
        self.assertEqual((info["changed"], info["repeated"]), (1, 1))
        self.assertEqual(info["passes_per_1k"], round(2000 / 21, 2))
        self.assertEqual(info["limits_known"], 0)
        self.assertTrue(repetitive_tail("start " + "the same line " * 40))
        self.assertFalse(repetitive_tail("the same line " * 5))
        self.assertFalse(repetitive_tail(" ".join(map(str, range(500)))))

    def test_stop_evidence_preserves_scores(self) -> None:
        self.runs[0]["results"] = [dict(self.attempt(1, 0), stop="repeated_call")]
        self.runs[1]["results"] = [dict(self.attempt(1, 0), output_limit=True)]
        row = self.compare()["attempts"][0]
        self.assertEqual(row["baseline"]["stop"], "repeated_call")
        self.assertIsNone(row["baseline"]["output_limit"])
        self.assertTrue(row["candidate"]["output_limit"])
        self.assertEqual(row["outcome"], "tied")

    def test_partial_runs_and_pending_checks(self) -> None:
        self.runs[0]["results"] = [self.attempt(i, 1) for i in range(1, 6)]
        pending = self.attempt(3, 1)
        pending["checks"].append({"name": "judge", "score": None})
        self.runs[1]["results"] = [self.attempt(1, 1), self.attempt(2, 0, "error"),
                                   pending, self.attempt(4, None)]
        result = self.compare()
        self.assertEqual(result["counts"], {"improved": 0, "regressed": 0, "tied": 1,
                                            "excluded": 4})
        self.assertIsNone(result["attempts"][-1]["candidate"])

    def test_reject_ambiguous_or_incompatible_runs(self) -> None:
        for run in self.runs:
            run["results"] = [self.attempt(1, 1)]
        with self.assertLogs("task_eval", level="ERROR"):
            for key, value in (("sha256", "a" * 63 + "b"), ("selection_sha256", "other"),
                               ("scoring", "other")):
                with patch.dict(self.runs[1]["pack"], {key: value}):
                    self.compare(1)
            with patch.dict(self.runs[1], {"judge": "another"}):
                self.compare(1)
            with patch.dict(self.runs[1]["results"][0], {"score": 2}):
                self.compare(1)
            self.runs[1]["results"] *= 2
            self.compare(1)


class FakeOllama(BaseHTTPRequestHandler):
    """Answers like Ollama: a tool call first when tools are offered, then text."""

    def log_message(self, *args) -> None:
        pass

    def reply(self, body, stream: bool = False) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson" if stream else "application/json")
        self.end_headers()
        frames = body if stream else [body]
        self.wfile.write(b"".join(json.dumps(frame).encode() + b"\n" for frame in frames))

    def do_GET(self) -> None:
        if self.path == "/api/tags":
            self.reply({"models": [{"name": "qwen-test:1b", "digest": "abc"},
                                   {"name": "gemma-judge:1b", "digest": "def"}]})
        elif self.path == "/api/ps":
            self.reply({"models": [{"name": "qwen-test:1b", "size": 2e9, "size_vram": 1.5e9,
                                    "context_length": 4096}]})
        else:
            self.reply({"version": "0.0.0-test"})

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.requests.append(body)
        if self.path == "/api/show":
            self.reply({"capabilities": ["completion", "tools", "thinking"]})
        elif self.path == "/api/generate":
            self.reply({"response": '{"score": 5, "reason": "clear"}', "done": True})
        else:
            messages = body["messages"]
            counters = {"done": True, "load_duration": 1_000_000, "prompt_eval_count": 100,
                        "prompt_eval_duration": 50_000_000, "eval_count": 20,
                        "eval_duration": 400_000_000}
            if body.get("tools") and messages[-1]["role"] != "tool":
                message = {"role": "assistant", "content": "", "tool_calls": [
                    {"function": {"name": "get_process", "arguments": {"pid": 7}}}]}
            elif body.get("tools"):
                message = {"role": "assistant", "content": "It is caddy."}
            else:
                message = {"role": "assistant",
                           "content": '{"severity": "critical", "message": "a\\nb"}'}
            self.reply([{"message": {"role": "assistant", "content": ""}, "done": False},
                        {"message": message, "done": False},
                        {"message": {"role": "assistant", "content": ""}, **counters}],
                       stream=True)


class RunTests(unittest.TestCase):
    """Drive the whole run command against a fake Ollama."""

    def setUp(self) -> None:
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), FakeOllama)
        self.server.requests = []
        Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        self.directory = TemporaryDirectory()
        root = Path(self.directory.name)
        self.pack = write_pack(root / "pack", {
            "alert/routine.json": {"prompt": "Kernel cleanup.",
                                   "checks": [{"type": "label", "field": "severity",
                                               "expected": "info"},
                                              {"type": "judge", "rubric": "clear?"}]},
            "tools/owner.json": {
                "prompt": "Who owns pid 7?",
                "tools": [{"type": "function", "function": {"name": "get_process"}}],
                "mock": {"get_process": [{"when": {"pid": 7}, "result": {"name": "caddy"}}]},
                "checks": [{"type": "tool_calls", "sequence": [
                    {"name": "get_process", "args": {"pid": 7}}]},
                           {"type": "contains", "all": ["caddy"]}]},
        })
        self.out = root / "results"

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.directory.cleanup()

    def test_dashboard_checkpoint_and_compare(self) -> None:
        names = ["qwen-test:1b", "gemma-judge:1b"]
        plan = dict(models=names, profile="reasoning-text", reps=1, think="off", provider="ollama")
        with (BenchServer(0, self.server.server_port, self.out / "speed") as dashboard,
              patch("bench_web.local_job", return_value=nullcontext()),
              patch("bench_web.Thread"), patch("task_eval.gpu_memory_mb", return_value=None),
              patch("task_eval.residency", return_value={})):
            self.assertTrue(dashboard.start_eval(names, "reasoning-text", 1, "off"))
            with patch("task_eval.run_task") as call:
                def two_answers(*args: object) -> dict:
                    if call.call_count == 2:
                        dashboard.stop.set()
                    return answer("1")

                call.side_effect = two_answers
                dashboard.eval_work(names, "reasoning-text", 1, "off")
            saved = dashboard.restore_eval()
            self.assertEqual(saved["done"], 2)
            self.assertEqual(saved["plan"], plan)
            prior = saved["resume"]
            self.assertFalse(dashboard.start_eval(names, "reasoning", 1, "off", resume=prior))
            self.assertTrue(dashboard.start_eval(names, "reasoning-text", 1, "off", resume=prior))
            with patch("task_eval.run_task", return_value=answer("0")) as call:
                dashboard.eval_work(names, "reasoning-text", 1, "off", resume=prior)
            self.assertEqual(call.call_count, 70)
            state = dashboard.restore_eval()
            self.assertEqual(state["status"], "complete")
            self.assertEqual(state["done"], 72)
            self.assertEqual(len(state["comparison"]["attempts"]), 36)
            self.assertEqual(len(state["questions"]), 36)
            self.assertNotIn("resume", state)
            self.assertEqual(state["results"][0]["tasks"][0]["text"], "1")

    def test_advanced_trial_settings(self) -> None:
        root = SYNTHETIC.parent / "advanced"
        with (patch.object(Path, "home", return_value=Path(self.directory.name)),
              patch("task_eval.gpu_memory_mb", return_value=None), redirect_stdout(StringIO())):
            args = ["run", "--pack", str(root), "--model", "qwen-test:1b", "--url", self.url,
                    "--tasks", "rotor,cut-stock", "--think", "on-8k", "--reps", "2",
                    "--out", str(self.out)]
            self.assertEqual(main(args), 0)
            run = json.loads(next(self.out.glob("*/qwen-test_1b.json")).read_bytes())
            self.assertEqual(run["pack"]["options"], {"num_ctx": 20480, "num_predict": 8192})
            self.assertEqual(run["settings"]["seeds"], [42, 43])
            self.assertIs(run["settings"]["think_sent"], True)
            pack = load_pack(root, tasks_filter={"rotor", "cut-stock"})
            self.assertEqual(verify_run(pack, run)["replayed"], 4)

    def test_extended_budget_and_replay(self) -> None:
        root = SYNTHETIC.parent / "reasoning96"
        ids = {"handoffs", "dock", "shelving", "shipping"}
        pack = load_pack(root, tasks_filter=ids)
        with (patch.object(Path, "home", return_value=Path(self.directory.name)),
              patch("task_eval.gpu_memory_mb", return_value=None), redirect_stdout(StringIO())):
            for size in (4, 8, 16):
                out = self.out / str(size)
                code = main(["run", "--pack", str(root), "--tasks", ",".join(sorted(ids)),
                             "--think", f"on-{size}k", "--reps", "2", "--url", self.url,
                             "--model", "qwen-test:1b", "--out", str(out)])
                self.assertEqual(code, 0)
                file = next(out.glob("*/qwen-test_1b.json"))
                run = json.loads(file.read_bytes())
                self.assertEqual(verify_run(pack, run)["replayed"], 8)
                chats = [b for b in self.server.requests if "messages" in b][-8:]
                self.assertEqual([b["options"]["seed"] for b in chats], [42]*4 + [43]*4)
                for chat in chats:
                    self.assertTrue(chat["think"])
                    self.assertEqual(chat["options"]["num_ctx"], 20480)
                    self.assertEqual(chat["options"]["num_predict"], size * 1024)
                order = [r["id"] for r in run["results"]]
                self.assertNotEqual(order[:4], order[4:])
                altered = run["results"][0]
                original = altered["answer"]
                altered["answer"] = {"bare": True, "value_match": True} if not original else None
                with self.assertRaises(BenchError):
                    verify_run(pack, run)
                altered["answer"] = original
                run["results"].reverse()
                with self.assertRaises(BenchError):
                    verify_run(pack, run)
                run["results"].reverse()
                run["results"][0]["requested"]["seed"] = 0
                with self.assertRaises(BenchError):
                    verify_run(pack, run)
                write_evidence(file.parent, [file], "reasoning96")
                with ZipFile(file.parent / "evidence.zip") as archive:
                    self.assertEqual(archive.read("runs/" + file.name), file.read_bytes())
                    for line in archive.read("SHA256SUMS").decode().splitlines():
                        digest, name = line.split("  ")
                        self.assertEqual(sha256(archive.read(name)).hexdigest(), digest)

    def test_reasoning_budget_is_explicit_and_incompatible(self) -> None:
        with (patch.object(Path, "home", return_value=Path(self.directory.name)),
              patch("task_eval.gpu_memory_mb", return_value=None), redirect_stdout(StringIO())):
            for policy, limit in (("on", 4096), ("off", 512), ("off-matched", 4096)):
                out = self.out / policy
                code = main(["run", "--pack", str(SYNTHETIC.parent / "reasoning"),
                             "--tasks", "handoffs", "--think", policy, "--url", self.url,
                             "--model", "qwen-test:1b", "--out", str(out)])
                self.assertEqual(code, 0)
                chats = [body for body in self.server.requests if "messages" in body]
                self.assertEqual(chats[-1]["options"]["num_predict"], limit)
                self.assertEqual(chats[-1]["think"], policy == "on")
                self.assertEqual(chats[-1]["options"]["num_ctx"], 8192 if limit == 4096 else 4096)
            paths = {p.parent.parent.name: str(p) for p in self.out.glob("*/*/qwen-test_1b.json")}
            self.assertEqual(main(["compare", paths["off-matched"], paths["on"]]), 0)
            with self.assertLogs("task_eval", level="ERROR"):
                self.assertEqual(main(["compare", paths["off"], paths["on"]]), 1)

    def test_run_scores_tools_speed_and_judge(self) -> None:
        with (patch("task_eval.gpu_memory_mb", return_value=None),
              patch.object(Path, "home", return_value=Path(self.directory.name)),
              redirect_stdout(StringIO())):
            code = main(["run", "--pack", str(self.pack), "--model", "qwen-test:1b",
                         "--url", self.url, "--out", str(self.out), "--judge", "gemma-judge:1b"])
        self.assertEqual(code, 0)
        folder, = self.out.iterdir()
        run = json.loads((folder / "qwen-test_1b.json").read_text(encoding="utf-8"))
        rows = {row["id"]: row for row in run["results"]}
        self.assertEqual(rows["owner"]["score"], 1.0)
        self.assertEqual(rows["owner"]["turns"], 2)
        tool_message = next(body["messages"][-1] for body in self.server.requests
                            if body.get("messages", [{}])[-1].get("role") == "tool")
        self.assertEqual(json.loads(tool_message["content"]), {"name": "caddy"})
        routine = rows["routine"]
        self.assertEqual([check["score"] for check in routine["checks"]], [0.0, 1.0])
        self.assertEqual(routine["score"], 0.5)
        self.assertEqual(routine["metrics"]["decode_tps"], 50.0)
        self.assertEqual(routine["metrics"]["prefill_tps"], 2000.0)
        self.assertEqual(routine["residency"]["size_vram"], 1.5e9)
        chats = [body for body in self.server.requests if "messages" in body]
        self.assertTrue(all(body["think"] is False for body in chats))
        summary = summarize_run(run)
        self.assertEqual(summary["groups"], {"alert": 0.5, "tools": 1.0})
        self.assertEqual(summary["gpu_share"], 0.75)
        report = (folder / "report.md").read_text(encoding="utf-8")
        self.assertIn("| qwen-test:1b | 50 | 100 | 75 |", report)
        self.assertIn("label: got 'critical'", report)
        self.assertEqual(render([run]), report)

    def test_judge_from_same_family_is_refused(self) -> None:
        code = main(["run", "--pack", str(self.pack), "--model", "qwen-test:1b",
                     "--url", self.url, "--out", str(self.out), "--judge", "qwen-other:2b"])
        self.assertEqual(code, 1)
        self.assertFalse(self.out.exists())


if __name__ == "__main__":
    unittest.main()
