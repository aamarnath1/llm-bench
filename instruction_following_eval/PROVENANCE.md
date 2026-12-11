# IFEval source

Google Research IFEval, revision `e6890f85757dd84e27ca6df2dd30651dafad28e0`.
The Python scoring modules and `data/input_data.jsonl` were sourced from
[the upstream directory](https://github.com/google-research/google-research/tree/e6890f85757dd84e27ca6df2dd30651dafad28e0/instruction_following_eval).
The upstream Apache 2.0 license is included.

Reference: Zhou et al., [Instruction-Following Evaluation for Large Language Models](https://arxiv.org/abs/2311.07911).
LLM Bench invokes the original strict and loose scoring functions and defines
the Ollama generation settings and the 20-example pilot selection. The grader
preserves explicit punctuation targets and seeds language detection as
described in [upstream issue #3427](https://github.com/google-research/google-research/issues/3427).
The patch is marked in `instructions.py`. Reports identify the resulting
scoring protocol as `llm-bench-ifeval-v1`.
The English NLTK Punkt tables are retrieved separately by checksum from a pinned
[NLTK data revision](https://github.com/nltk/nltk_data/tree/4f15a3d89eefe9748ec1c05be495d91289197155).
