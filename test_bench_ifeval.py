"""Protect prompt selection and score denominators."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from bench_ifeval import load_ifeval, score_response, summarize_ifeval


class IFEvalTests(unittest.TestCase):
    def test_pinned_full_and_pilot_prompts(self):
        with TemporaryDirectory() as folder, patch("bench_ifeval.punkt_data", return_value=Path(folder)):
            full = load_ifeval("full", Path(folder))
            pilot = load_ifeval("pilot", Path(folder))
        self.assertEqual(len(full["tasks"]), 541)
        self.assertEqual(len(pilot["tasks"]), 20)
        self.assertEqual(pilot["tasks"][0]["id"], "ifeval-32")
        self.assertNotEqual(pilot["selection_sha256"], full["selection_sha256"])
        prompts = {task["id"]: task["prompt"] for task in full["tasks"]}
        self.assertTrue(all(prompts[task["id"]] == task["prompt"] for task in pilot["tasks"]))

    def test_upstream_strict_and_loose_can_disagree(self):
        from instruction_following_eval.evaluation_lib import InputExample

        example = InputExample(key=0, instruction_id_list=["detectable_format:json_format"],
                               prompt="Return JSON.", kwargs=[{}])
        outcome = score_response({"example": example}, 'Here is the result:\n{"answer": 7}')
        self.assertEqual(outcome["ifeval"], {"strict": [False], "loose": [True]})

    def test_instruction_accuracy_weights_instructions_and_tracks_coverage(self):
        run = {"pack": {"tasks": 3}, "settings": {"reps": 1}, "results": [
            {"ifeval": {"strict": [True, False], "loose": [True, True]}},
            {"ifeval": {"strict": [True], "loose": [True]}},
            {"status": "error"},
        ]}
        self.assertEqual(summarize_ifeval(run), {
            "scored": 2, "planned": 3, "prompt_strict": 0.5, "instruction_strict": 2 / 3,
            "prompt_loose": 1.0, "instruction_loose": 1.0,
        })

    def test_requested_punctuation_is_counted(self):
        from instruction_following_eval.evaluation_lib import InputExample

        example = InputExample(key=1122, instruction_id_list=["keywords:letter_frequency"],
                               prompt="Provide four hashtag markers.",
                               kwargs=[{"letter": "#", "let_frequency": 4, "let_relation": "at least"}])
        task = {"example": example}
        self.assertEqual(score_response(task, "#one #two #three #four")["score"], 1)
        self.assertEqual(score_response(task, "one two three four")["score"], 0)
