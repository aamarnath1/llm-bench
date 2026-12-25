# Reasoning pilot

`tasks/reasoning` is a CLI smoke test. Each group has two questions, so a single miss
moves its score by 50 percentage points. Use individual results to investigate failures.
Avoid ranking models or claiming equivalence with the upstream suites.

| Group | What to look for | Answer key |
|---|---|---|
| Math | Count only new rows per page and account for a worker leaving | page-overlap 6, worker-pool 35 |
| Code | Trace shared references and Python finally blocks | shared-list 6, finally-order 1324 |
| Situation | Separate belief from reality and eliminate impossible schedules | parcel-belief B, shift-cover C |
| Tools | Select the required locations and combine their mock readings | depot-stock 17, station-gap 12 |

The final response must contain just the value or letter. The existing exact scorer
ignores case, surrounding whitespace and inline thinking blocks. A correct explanation
with extra visible prose fails. Code is read as text. No generated code runs.

For tools, reverse order is valid. Duplicate or surplus calls, wrong argument types,
unrequested keys and wrong totals fail. The grader compares recorded calls across
turns, so passing does not demonstrate parallel execution.

## What we adapted

[Truth 200 data notes](https://github.com/yunjingyu/TruthBenchmark/blob/main/docs/distribution.md)
describe math, executable coding, science and instruction following. The
[Challenge manifest](https://github.com/yunjingyu/TruthBenchmark/blob/main/src-tauri/src/challenge.json)
uses 40 tool tasks, 40 situation questions, 40 IFEval prompts and 30 coding choices.
LLM Bench already offers IFEval. This pilot uses original questions and mock data.
No upstream question bank, grader code or assets are included.

- The [worker](https://github.com/yunjingyu/TruthBenchmark/blob/main/grader/worker.py)
  checks independent calls one-to-one. Here the model uses native mock tools and must
  also derive the right answer. Keep ordered checks for dependent steps.
- The [run store](https://github.com/yunjingyu/TruthBenchmark/blob/main/src-tauri/src/store.rs)
  distinguishes limits from errors. LLM Bench exposes saved stop evidence in `compare`.
  For Hermes, review repeated calls, turn limits and clipping by repetition alongside
  exclusions. Missing telemetry means unknown.
- Next, consider resuming interrupted runs by pack, model, settings, task and repetition.
  Preserve completed attempts including failures and limits. Log retries separately.
  Test interruption and duplicate prevention with the fake server before live use.
- The [runner](https://github.com/yunjingyu/TruthBenchmark/blob/main/src-tauri/src/runner.rs)
  detects repeating text. Test a diagnostic on saved output first, including legitimate
  repetitive logs and tables, before considering automatic cancellation.
