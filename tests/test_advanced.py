"""Reference checks for the Advanced 48 fixtures."""

from collections import Counter
from pathlib import Path
import unittest

from program_grader import grade_program
from task_eval import mock_result
from task_pack import load_pack
from task_scorers import score_checks, task_score

ROOT = Path(__file__).parents[1] / "tasks" / "advanced"
REFERENCE = {
    "stock-drawdown": """peak = -10
best = 0
for v in xs:
    if peak - v > best:
        best = peak - v
    if v > peak:
        peak = v
return best""",
    "nonadjacent": """a = 0
b = 0
for v in xs:
    t = a + v
    a = b
    if t > b:
        b = t
return b""",
    "alternating-parity": """last = 2
n = 0
best = 0
for v in xs:
    if v % 2 == last:
        n = 0
    n += 1
    if n > best:
        best = n
    last = v % 2
return best""",
    "second-distinct": """a = -10
b = -10
for v in xs:
    if v > a:
        b = a
        a = v
    elif v < a:
        if v > b:
            b = v
return b""",
    "below-peaks": """lo = 10
hi = -10
n = 0
for v in xs:
    if v < hi:
        if v > lo:
            n += 1
    if v > hi:
        hi = v
    if v < lo:
        lo = v
return n""",
    "valley-count": """a = -10
b = -10
n = 0
for v in xs:
    if a > b:
        if b < v:
            n += 1
    a = b
    b = v
return n""",
    "max-window": """a = -100
b = -100
best = -30
for v in xs:
    if a + b + v > best:
        best = a + b + v
    a = b
    b = v
return best""",
    "recover-balance": """balance = 0
n = 0
best = 0
for v in xs:
    balance += v
    if balance < 0:
        n += 1
        if n > best:
            best = n
    else:
        n = 0
return best""",
    "even-slices": """evens = 1
odds = 0
total = 0
n = 0
for v in xs:
    total += v
    if total % 2 == 0:
        n += evens
        evens += 1
    else:
        n += odds
        odds += 1
return n""",
    "equal-groups": """run = 0
prev = 10
n = 0
for v in xs:
    if v != prev:
        run = 0
    n += 2 * run + 1
    run += 1
    prev = v
return n""",
    "odd-distance": """first = -1
best = -1
i = 0
for v in xs:
    if v % 2 == 1:
        if first < 0:
            first = i
        else:
            best = i - first
    i += 1
return best""",
    "exact-reset": """s = 0
n = 0
for v in xs:
    if s != 0:
        if s + v == 0:
            n += 1
    s += v
return n""",
}


class AdvancedTests(unittest.TestCase):
    def test_coverage(self) -> None:
        tasks = load_pack(ROOT)["tasks"]
        self.assertEqual(Counter(t["group"] for t in tasks),
                         dict(reasoning=12, planning=12, programs=12, agents=12))
        self.assertEqual(len({t["prompt"] for t in tasks}), 48)

    def test_agent_paths(self) -> None:
        for t in load_pack(ROOT, {"agents"})["tasks"]:
            steps, final = t["checks"]
            calls = [{"name": step["name"], "arguments": step["args"]}
                     for step in steps["sequence"]]
            for call in calls:
                self.assertNotIn("error", mock_result(t, call["name"], call["arguments"]))
            output = dict(text=final["expected"], calls=calls,
                          call_turns=list(range(1, len(calls) + 1)))
            self.assertEqual(task_score(score_checks(t["checks"], output)), 1)
            calls.append({"name": "update", "arguments": {"key": "unused"}})
            self.assertEqual(task_score(score_checks(t["checks"], output)), 0)

    def test_program_oracles(self) -> None:
        for t in load_pack(ROOT, {"programs"})["tasks"]:
            with self.subTest(task=t["id"]):
                cases = t["checks"][0]["cases"]
                self.assertEqual(len({tuple(x) for x, _ in cases}), 32)
                code = "def solve(xs):\n    " + REFERENCE[t["id"]].replace("\n", "\n    ")
                self.assertEqual(grade_program(code, cases), (1.0, "32/32 cases passed"))
                self.assertEqual(grade_program("def solve(xs): return 0", cases)[0], 0)
