# Reasoning and reliability

Choose **Reasoning + tools** for 48 original questions or **Reasoning only** for the
36 text questions. Compare like profiles. The v3 digest differs from both earlier packs.

| Group | Questions | Skills |
|---|---:|---|
| Math | 12 | Rates, overlapping batches, schedules and counting |
| Code | 12 | Eight Python traces and four integer programming exercises |
| Situation | 12 | Beliefs, constraints and incomplete evidence |
| Tools | 12 | Choose locations, query each once and combine mock readings |

Return just the requested value or letter for exact checks. Case, surrounding whitespace
and inline thinking blocks are ignored. Tool order is flexible across turns. Extra calls,
missing calls, wrong arguments and wrong totals fail.

The programming exercises use a restricted interpreter for integer expressions of at
most 120 characters. It accepts x, digits, parentheses, signs, addition, subtraction,
multiplication, floor division and remainder. It tests 19 inputs without executing
Python or allowing function calls. Passing examples cannot prove general correctness.

Four tool questions include a second plausible tool. Compare the tool check pass count
with final answer grades. A model can request the right values and still compute the
wrong result. The temperature question asks for a difference to avoid ambiguity.

## Reading the comparison

The second model is the candidate. Each row pairs one question and repeat. Missing
attempts, errors and incomplete grades are excluded. If both sides skipped a question
it has no row. Check coverage on each card. Existing group averages count errors as
zero. Full IFEval shows all grades and previews 20 replies per model, misses first.

The Markdown report also groups matched attempts across all submitted runs. A split
requires at least one full pass and one lower grade. Any missing, failed or pending
attempt excludes the row. Compare the same settings and use a separate text-only
comparison for models without tools. A single split is descriptive evidence only.

Three repeats show how often fully graded questions change score. Stable scores can
still be wrong. Repeated suffixes of at least 384 characters and six cycles trigger a
warning without stopping the run or changing the score. Review intentional repetition.
Efficiency counts full passes per 1,000 decoded tokens on measured graded attempts,
including tokens spent on misses. Tokenization, coverage and thinking settings matter.

## Thinking budget

Explicitly setting Ollama thinking to On (`--think on`) for reasoning-v3 requests
8,192 context tokens and up to 4,096 output tokens. Default and Off retain the
4,096 / 512 protocol. A model that exhausts the budget on thinking may never
produce an answer. Inspect clipping before interpreting a miss. The comparison
rejects runs with different recorded budgets.

## Recovery and sharing

Resume the latest interrupted Ollama check before starting another. The dashboard
verifies model digests, the pack and the plan. Saved attempts including errors are
copied into a fresh run folder. After an abrupt exit uncheckpointed work may repeat,
up to nine attempts for IFEval. Other providers lack verified digests for resume.

Export scores JSON omits replies, tool arguments and free-form error details. Review
model names before sharing. For Hermes, compare saved trials with the CLI and keep
long sessions separate.

Under Models, inspect a local GGUF header in the browser. The reader supports
little-endian v2/v3 metadata within 16 MiB. It reports declared metadata without
verifying tensor contents or loading weights.

## What we adapted

[Truth 200 data notes](https://github.com/yunjingyu/TruthBenchmark/blob/main/docs/distribution.md)
describe math, executable coding, science and instruction following. The
[Challenge manifest](https://github.com/yunjingyu/TruthBenchmark/blob/main/src-tauri/src/challenge.json)
uses 40 tool tasks, 40 situation questions, 40 IFEval prompts and 30 coding choices.
LLM Bench already offers IFEval. This suite uses original questions and mock data.
No upstream question bank, grader code or assets are included.

- The [worker](https://github.com/yunjingyu/TruthBenchmark/blob/main/grader/worker.py)
  checks independent calls one-to-one. Here the model uses native mock tools and must
  also derive the right answer. Keep ordered checks for dependent steps.
- The [run store](https://github.com/yunjingyu/TruthBenchmark/blob/main/src-tauri/src/store.rs)
  distinguishes limits from errors. LLM Bench exposes saved stop evidence in `compare`.
  For Hermes, review repeated calls, turn limits and clipping by repetition alongside
  exclusions. Missing telemetry means unknown.
- The [runner](https://github.com/yunjingyu/TruthBenchmark/blob/main/src-tauri/src/runner.rs)
  inspired the repetition diagnostic.
