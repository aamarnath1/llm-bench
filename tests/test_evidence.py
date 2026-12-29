"""Regression tests for offline measurement replay and bounded applied tasks."""

from __future__ import annotations

from copy import deepcopy
from io import BytesIO
from pathlib import Path
from subprocess import TimeoutExpired
import unittest
from unittest.mock import Mock, patch

from bench_runtime import BenchError
from program_grader import grade_program
from task_audit import verify_run, wilson95
from task_eval import Ollama, attempt_index, calibrate, mock_result, reliability, run_task
from task_pack import load_pack
from task_scorers import score_checks, task_score

PACK = Path(__file__).parent.parent.joinpath("tasks") / "applied"


class AppliedTests(unittest.TestCase):
    def test_reference_solutions(self) -> None:
        programs = {
            "positive-total": """s=0
for n in xs:
    if n>0:
        s+=n
return s""",
            "count-rises": """s=0
seen=0
for n in xs:
    if seen:
        if n>prev:
            s+=1
    seen=1
    prev=n
return s""",
            "longest-zero": """best=0
length=0
for n in xs:
    if n==0:
        length+=1
        if length>best:
            best=length
    else:
        length=0
return best""",
            "prefix-peak": """s=0
best=0
for n in xs:
    s+=n
    if s>best:
        best=s
return best""",
            "alternating": """s=0
sign=1
for n in xs:
    s+=sign*n
    sign=-sign
return s""",
            "first-negative": """i=0
for n in xs:
    if n<0:
        return i
    i+=1
return -1""",
        }
        tasks = load_pack(PACK, {"programs"})["tasks"]
        self.assertCountEqual(programs, [t["id"] for t in tasks])
        for task in tasks:
            with self.subTest(task=task["id"]):
                source = "def solve(xs):\n    " + programs[task["id"]].replace("\n", "\n    ")
                checks = task["checks"]
                self.assertEqual(len(checks[0]["cases"]), 16)
                self.assertEqual(task_score(score_checks(checks, {"text": source})), 1)
                self.assertEqual(grade_program("def solve(xs): return 0", checks[0]["cases"])[0], 0)

    def test_program_limits(self) -> None:
        for body in ("import os", "return xs[0]", "return sum(xs)", "return xs.real",
                     "return 2**20", "return 1//0", "return 9223372036854775808",
                     "while True: pass", "return 0\n    import os",
                     "for i in xs:\n        for j in xs:\n            k = j\n    return 0"):
            with self.subTest(body=body):
                score, detail = grade_program("def solve(xs):\n    " + body, [[[1] * 80, 0]])
                self.assertEqual(score, 0)
                self.assertIn("Invalid", detail)
        with patch("program_grader.subprocess.run", side_effect=TimeoutExpired("worker", 10)):
            with self.assertRaises(BenchError):
                grade_program("def solve(xs): return 0", [[[], 0]])

    def test_agent_turn_order_and_restraint(self) -> None:
        tasks = load_pack(PACK, {"agents"})["tasks"]
        self.assertEqual(len(tasks), 6)
        for task in tasks:
            with self.subTest(task=task["id"]):
                check, final = task["checks"]
                calls = [{"name": s["name"], "arguments": s["args"]} for s in check["sequence"]]
                for call in calls:
                    self.assertNotIn("error", mock_result(task, call["name"], call["arguments"]))
                output = {"text": final["expected"], "calls": calls,
                          "call_turns": list(range(1, len(calls) + 1))}
                self.assertEqual(task_score(score_checks(task["checks"], output)), 1)
                if len(calls) > 1:
                    bad = dict(output, call_turns=[1] * len(calls))
                    self.assertEqual(task_score(score_checks(task["checks"], bad)), 0)
                bad = dict(output, calls=calls + [{"name": "update", "arguments": {}}])
                self.assertEqual(task_score(score_checks(task["checks"], bad)), 0)


class EvidenceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.pack = load_pack(PACK, tasks_filter={"no-lookup"})
        task = self.pack["tasks"][0]
        client = Mock()
        client.stream.return_value = [{"message": {"content": "12"}, "eval_count": 4,
                                       "prompt_eval_count": 32, "done_reason": "stop",
                                       "done": True}]
        output = run_task(client, "mock", task, False)
        self.row = dict(output, id=task["id"], group=task["group"], rep=1, status="ok",
                        score=1.0, checks=score_checks(task["checks"], output))
        self.run_data = {"run_id": "trial", "model": {"name": "mock"}, "settings": {"reps": 1},
                         "pack": {"sha256": self.pack["sha256"], "tasks": 1},
                         "results": [self.row]}

    def test_conditional_accuracy_excludes_noncompletion(self) -> None:
        self.run_data["results"].extend([
            dict(self.row, id="cut", output_limit=True),
            dict(self.row, id="empty", text=" "),
            dict(self.row, id="loop", stop="turn_limit"),
            dict(self.row, id="error", status="error"),
            dict(self.row, id="wrong", score=0),
        ])
        info = reliability(self.run_data)
        self.assertEqual((info["completed"], info["attempted"]), (2, 6))
        self.assertEqual((info["completed_passed"], info["completed_graded"]), (1, 2))

    def test_ollama_repeat_abort_is_an_error(self) -> None:
        client = Ollama("http://localhost", 1)
        line = b'{"error":"prediction aborted, token repeat limit reached"}'
        with (patch.object(client, "open", return_value=BytesIO(line)),
              self.assertRaisesRegex(BenchError, "token repeat limit")):
            list(client.stream("/api/chat", {}))

    def test_audit_detects_changes(self) -> None:
        result = verify_run(self.pack, self.run_data)
        self.assertEqual(result["passed"], 1)
        self.assertEqual(result["turn_summaries_checked"], 1)
        self.assertIsNone(self.row["metrics"]["ttft_s"])
        for field, replacement in (("score", 0), ("text", "13"), ("turns", 5),
                                   ("output_limit", True), ("thinking_chars", 80)):
            with patch.dict(self.row, {field: replacement}), self.assertRaises(BenchError):
                verify_run(self.pack, self.run_data)
        with patch.dict(self.row["metrics"], decode_tokens=8), self.assertRaises(BenchError):
            verify_run(self.pack, self.run_data)
        with patch.dict(self.run_data, results=[self.row] * 2), self.assertRaises(BenchError):
            verify_run(self.pack, self.run_data)
        with patch.dict(self.run_data, results=[]):
            self.assertEqual(verify_run(self.pack, self.run_data)["missing"], 1)

    def test_empty_reply_has_its_own_warning(self) -> None:
        self.row.update(text="", score=0.0, output_limit=False)
        self.assertEqual(reliability(self.run_data)["empty_replies"], 1)
        self.assertTrue(next(iter(attempt_index(self.run_data).values()))["empty_reply"])

    def test_audit_rejects_changed_wait_or_load(self) -> None:
        """Recompute the warm first output from the original first turn."""
        for key in ("ttft_s", "load_s"):
            with patch.dict(self.row["metrics"], {key: 0.001}), self.assertRaises(BenchError):
                verify_run(self.pack, self.run_data)

    def test_audit_rejects_inflated_speed(self) -> None:
        with patch.dict(self.row["metrics"], decode_tps=10000), self.assertRaises(BenchError):
            verify_run(self.pack, self.run_data)

    def test_unreported_counters_stay_unknown(self) -> None:
        self.row["metrics"]["decode_tokens"] = None
        self.row["turn_evidence"][0]["counters"]["eval_count"] = None
        self.assertIsNone(verify_run(self.pack, self.run_data)["decode_tokens"])
        self.assertIsNone(reliability(self.run_data)["tokens"])

    def test_repeats_never_inflate_first_attempt_interval(self) -> None:
        self.assertIsNone(wilson95(0, 0))
        self.assertAlmostEqual(wilson95(5, 10)[0], 0.236593, places=5)
        self.run_data["settings"]["reps"] = 3
        self.run_data["results"].extend([dict(self.row, rep=2, score=0), dict(self.row, rep=3)])
        info = reliability(self.run_data)
        self.assertEqual(info["first_graded"], 1)
        self.assertEqual(info["changed"], 1)
        self.assertEqual(info["always_passed"], 0)
        other = deepcopy(self.run_data)
        self.assertEqual(calibrate(self.pack, [self.run_data, other])[0]["pattern"], "unstable")
        other["results"].pop()
        self.assertEqual(calibrate(self.pack, [self.run_data, other])[0]["pattern"], "incomplete")
