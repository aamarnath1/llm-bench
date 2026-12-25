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
