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
8,192 context tokens and up to 4,096 output tokens per chat call. To isolate the
thinking switch, select **Off with the same limits as On** (`--think off-matched`).
It requires explicit support for disabling thinking. Default and regular Off retain
the 4,096 / 512 protocol. A model that exhausts the budget on thinking may never
produce an answer. Inspect clipping before interpreting a miss. The comparison
rejects runs with different recorded budgets.

## What is measured

Full passes and the group-weighted score answer different questions. A partial check
can earn some group credit while failing the full-pass criterion. The dashboard shows
a [95% Wilson interval](https://www.itl.nist.gov/div898/handbook/prc/section2/prc241.htm)
using one graded first attempt per question. The independent-item assumption is an
approximation for these related, hand-picked questions. It cannot quantify uncertainty
about deployment, all tasks or run-to-run variability. Report the numerator, denominator,
errors, missing attempts and clipped responses alongside the interval.

Elapsed time per attempt sums client wall time over its chat turns, including any load
time within them. It excludes the initial warm-up, scoring, mock processing between calls
and saving results. Time to first output can include a thinking chunk or a tool call.
Input and output counts come from Ollama. Multiple turns can process previous context
again. Output counts can include thinking. Thinking characters are diagnostic only.
Never convert them to tokens or compare unlike tokenizers as identical units of work.

## Replay and calibration

Run `python task_eval.py audit --pack tasks/reasoning RUN_FOLDER` from source.
Use the same selection flags as the run. Supply multiple files or folders for
distinct models with matching runtime and settings to see per-item pass counts.
The command regrades deterministic answers from recorded text and calls, checks
task identity and repetition coverage, and reconciles per-turn counts, rates,
elapsed time and output limits when present. It exits nonzero for an inconsistent
record, an error or missing attempts. Older records without turn evidence have
zero checked turn summaries. Judges and published IFEval grading are outside this
deterministic pack replay. Replay checks internal consistency. It cannot authenticate
the producer or detect a fully fabricated yet consistent file.

Use the item patterns for review. Keep easy controls. Check shared failures for
ambiguous wording, format restrictions or exhausted budgets. Review unstable items
before treating them as differences between models. Preserve existing results and
version changed questions separately. Avoid tuning test keys to observed replies.

## Applied tasks

`tasks/applied` is separate from the 48 reasoning questions. Choose **Agent decisions**
or **Restricted programs** in Model quality. Use `--groups agents` or
`--groups programs` on the CLI. The six agent tasks require exact calls on separate
turns, handling replaced keys, fallback, untrusted records and no-lookup requests.
All tools use local mock responses. No service is contacted by a mock.

Each of six program tasks checks a short `solve(xs)` function on 16 synthetic lists.
An isolated worker parses a restricted Python syntax tree and interprets integer
assignments, comparisons, branches and list traversal. It never passes model text
to Python execution. Calls, indexing, imports and arbitrary host operations are
outside the language. The worker bounds source size, tree size, statement steps,
integer size and elapsed time. The process boundary only supports this restricted
language. General Python requires a separate OS sandbox. Worker failures count as runtime errors.
A valid algorithm written outside the declared language can still fail.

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
