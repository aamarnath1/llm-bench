# How LLM Bench measures task quality

Use the same question digest, selection, model digest, runtime, output cap and context
when repeating a run. Record hardware and model placement separately when comparing speed.
The dashboard score averages task scores within each group and weights groups equally.
A full pass requires all scored checks to pass. Runtime errors count as zero in the overall
score but are reported separately from graded answers. An unfinished run has partial coverage.

## Completion and accuracy

A complete reply has visible text, no reported output clipping and no tool-loop or turn-limit
stop. Completion is measured over attempted questions. Some connectors provide no stop details.
A full pass among complete graded replies measures conditional accuracy. It can look excellent
when many questions never finish. Always publish attempted, planned, completed, graded and
passed counts together. Clipping and empty answers can overlap. Code traces use exact answers.
Mock tool checks can require both the calls and the answer to pass.

## Extended reasoning

The 96 items combine the original 48 with 12 more each in math, code, situations and tools.
These are fixed, original practice questions. They are neither a random population sample nor
a held-out test of general ability. The new lookup tasks share a tool schema. Report results
per group and watch for questions where the output limit determines the apparent winner.

Ollama on-4k, on-8k and on-16k ask for 4096, 8192 and 16384 generated tokens respectively
per model call, including reasoning and visible text. Context is requested at 20480 tokens
for all three. A question with tools can use multiple calls. Thinking seen means at least
one nonempty thinking fragment. Character counts are never converted into token estimates.
Each pass uses a shuffled order and sampling seed 42, 43 and so on at temperature zero.
Each condition shares the same order for a given pass. Different seeds do not guarantee
independent samples. Use paired pass changes and variation in observed times descriptively.
First-pass Wilson intervals assume independent binary questions. Repeats do not enlarge
that sample. No claim of statistical superiority follows from this check.

## Intermediate 24

Quick check runs five tasks once by default. Selecting a larger set replaces the five
tasks. It does not queue other packs. Intermediate has six short reasoning questions,
six planning tasks, six simulated agent decisions and six restricted programming tasks.
Each of three decision pairs changes a threshold, record status or permission. No tool
touches a real service. For text-only models, use the CLI selection
--groups reasoning,planning,programs and compare only that subset.

For offline replay use tasks/intermediate. Off uses a 4,096-token context and at most
1,024 generated tokens per call. The optional long budgets follow Extended reasoning.
The actual number of model calls can exceed the displayed task count for tool use.
A runtime may ignore the thinking request. We count generated tokens as reported
and show if the runtime streamed thinking. A character count is not a token count.

## Answer value and format

Strict scores remain unchanged. For completed single-value exact checks, the diagnostics
look for one number or code by itself, simple Markdown emphasis, or one explicit
Answer or Final answer label on the last line. Ambiguous replies stay unrecognized.
The format check asks whether the model returned just one integer or code of the
expected kind. A wrong number can be well formatted. A correct value can still fail
an instruction or a tool check. This is a limited deterministic value check, not a
general judgment of meaning. Rejected programs are distinguished from failed cases.
Clipped, empty and stopped replies remain visible in overall completion statistics.

## Advanced 48

Select Advanced, two repeats and On with 8,192 tokens for the matched trial.
Use a model with tool and thinking support. Each of the four groups has 12 items.

- Reasoning and planning require the requested integer. An explanation can fail
  exact matching even if it mentions the correct value.
- Agent decisions require both the exact ordered calls on separate turns and the
  final value. All tools are simulated. Some tasks require no call.
- Programs must implement solve(xs) in the stated restricted Python subset and
  pass all 32 fixed cases. A bounded child interpreter grades the reply. Rejected
  syntax is a failed submission, distinct from a program returning wrong values.
  These results do not measure arbitrary Python or general software engineering.

A stable split means at least one model passed both attempts and another failed
both, with complete grading and consistent outcomes for all compared models.
Check for missing replies, output limits, invalid programs and tool stops before
attributing a split to reasoning ability. The seeds, context and timing conventions
match extended reasoning. For offline verification use tasks/advanced in the audit
command below.

## Timing and verification

Elapsed time sums client chat calls including streaming and transport. It excludes the
warm-up, grading and local mock work. Prompt counts can include repeated history.
Generation counts come from the server. Missing counters are unknown. Cache state,
other activity, CPU offload and thermals can affect timing.

Review raw replies and tool calls before sharing. Verify SHA256SUMS against the extracted
files. From a matching LLM Bench source checkout, run the following with the extracted runs
directory substituted for RUNS.

    python task_eval.py audit --pack tasks/reasoning96 RUNS

For the original 48 use tasks/reasoning. For agents or programs use tasks/applied and
the matching --groups selection. For synthetic tasks match the selected task IDs and
groups. This replay checks deterministic task packs only. IFEval and model-judge
grades require their respective evaluation methods. The audit replays scores and checks
recorded timing and counter totals. Checksums detect changes relative to a trusted copy.
Neither a checksum nor a replay authenticates the origin of measurements.

## Guided comparisons

The default checks five tasks once per installed Ollama model. Compare only the paired
run. The chosen measure is either full passes, median first output (which can include
thinking and tool calls), or the largest model size observed after a task. Loaded size
excludes other application memory. A tie stays a tie. Errors, clipped answers, mismatched
settings or missing evidence can leave the comparison undecided. Small samples and close
timings warrant another test. The evidence ZIP includes decision.json and SHA256SUMS.

Optional 8K through 256K checks use three retrieval positions and a two-fact sum.
The requested window is an allocation. Tokenizers differ, so we report prompt counts
and require 65% of the requested size through the window minus 64 reply tokens,
plus the matching loaded context on every attempt. A pass covers only those prompts.
For supported dense layouts the estimate adds FP16 keys and values plus a runtime
allowance of 25% of file size or 1 GiB, whichever is greater. Other layouts can be unknown.
After extracting the evidence ZIP, replay a 64K check from the source directory with
`python task_eval.py audit --pack context-64k path/to/runs`. Use the name in profile.txt.

Local guide summaries match hardware, model digest and pack. A completed single-pass
context check updates that length separately. A failed run leaves previous checks available.
The dated publisher examples are static. The optional OpenEvals update checks eight exact
DeepSWE configurations, once daily while open or manually. It checks revision, file size,
Git blob identity and scoring fields before saving. It sends no local benchmark data.
Public scores are never added to local grades.
