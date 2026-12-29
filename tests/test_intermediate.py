"""Verify intermediate task keys and keep secondary answer checks separate."""

from collections import Counter
from pathlib import Path
import unittest

from program_grader import grade_program
from task_eval import mock_result
from task_pack import load_pack
from task_scorers import answer_diagnostic, score_checks, task_score

PACK = Path(__file__).parents[1] / "tasks" / "intermediate"
PROGRAMS = {
    "positive-odds": """n = 0
for v in xs:
    if v > 0:
        if v % 2 == 1:
            n += v
return n""",
    "switch-count": """prev = 0
n = 0
for v in xs:
    if v * prev < 0:
        n += 1
    prev = v
return n""",
    "run-count": """prev = 10
n = 0
for v in xs:
    if v != prev:
        n += 1
    prev = v
return n""",
    "last-even": """i = 0
last = -1
for v in xs:
    if v % 2 == 0:
        last = i
    i += 1
return last""",
    "absolute-peak": """best = 0
for v in xs:
    if v > best:
        best = v
    if -v > best:
        best = -v
return best""",
    "clamped-sum": """n = 0
for v in xs:
    n += v
    if n < 0:
        n = 0
return n""",
}


class IntermediateTests(unittest.TestCase):
    def test_pack(self) -> None:
        tasks = load_pack(PACK)["tasks"]
        self.assertEqual(Counter(t["group"] for t in tasks),
                         dict(agents=6, planning=6, reasoning=6, programs=6))
        self.assertEqual(len({t["prompt"] for t in tasks}), 24)
        for task in tasks:
            if task["group"] == "programs":
                code = "def solve(xs):\n    " + PROGRAMS[task["id"]].replace("\n", "\n    ")
                cases = task["checks"][0]["cases"]
                self.assertEqual(len({tuple(xs) for xs, _ in cases}), 32)
                self.assertEqual(grade_program(code, cases), (1.0, "32/32 cases passed"))
                self.assertEqual(grade_program("def solve(xs): return 0", cases)[0], 0)

    def test_decisions(self) -> None:
        for task in load_pack(PACK, {"agents"})["tasks"]:
            steps, answer = task["checks"]
            calls = [dict(name=c["name"], arguments=c["args"]) for c in steps["sequence"]]
            for call in calls:
                self.assertNotIn("error", mock_result(task, call["name"], call["arguments"]))
            output = dict(text=answer["expected"], calls=calls,
                          call_turns=list(range(1, len(calls) + 1)))
            self.assertEqual(task_score(score_checks(task["checks"], output)), 1)
            calls.append(dict(name="update", arguments={"key": "X"}))
            self.assertEqual(task_score(score_checks(task["checks"], output)), 0)
            self.assertTrue(answer_diagnostic(task, output)["value_match"])

    def test_exact_grade_is_preserved(self) -> None:
        task = dict(checks=[dict(type="exact", expected="35")])
        for text, match, bare in [
            ("35", True, True), ("36", False, True), ("**35**", True, False),
            ("Work\n**Answer: 35**", True, False), ("Answer: 23\nAnswer: 35", None, False),
            ("35 or 36", None, False), ("S33, 35", None, False), ("-35", False, True),
        ]:
            item = dict(text=text)
            self.assertEqual(answer_diagnostic(task, item), dict(bare=bare, value_match=match))
            self.assertEqual(task_score(score_checks(task["checks"], item)), int(text == "35"))
        for extra in (dict(output_limit=True), dict(stop="turn_limit")):
            self.assertIsNone(answer_diagnostic(task, dict(text="35", **extra)))
