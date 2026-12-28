"""Adapt the published IFEval prompts and scoring protocol to the local runner."""

from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import random
from tempfile import NamedTemporaryFile
from urllib.request import urlopen
from zipfile import BadZipFile, ZipFile

from bench_runtime import BenchError, replace_checkpoint


REVISION = "e6890f85757dd84e27ca6df2dd30651dafad28e0"
SCORING = "llm-bench-ifeval-v1"
DATA = Path(__file__).with_name("instruction_following_eval") / "data" / "input_data.jsonl"
DATA_SHA256 = "67ffeee0fcb87c317c5b08a2de85557b4a7e96ada6178aa645b4954fe4b53d49"
PUNKT_URL = ("https://raw.githubusercontent.com/nltk/nltk_data/"
             "4f15a3d89eefe9748ec1c05be495d91289197155/packages/tokenizers/punkt_tab.zip")
PUNKT_SHA256 = "e57f64187974277726a3417ca6f181ec5403676c717672eef6a748a7b20e0106"
OPTIONS = {"num_ctx": 8192, "num_predict": 4096, "temperature": 0, "seed": 42}
PILOT_SIZE = 20


def punkt_data(cache: Path) -> Path:
    """Provision English tables from the fixed upstream archive on first use."""
    cache.mkdir(parents=True, exist_ok=True)
    archive = cache / "punkt_tab.zip"
    data = archive.read_bytes() if archive.is_file() else b""
    if sha256(data).hexdigest() != PUNKT_SHA256:
        try:
            with urlopen(PUNKT_URL, timeout=30) as response:
                data = response.read(8 * 1024 ** 2)
        except OSError as exc:
            raise BenchError("IFEval needs a one-time download of the English tokenizer data.") from exc
        if sha256(data).hexdigest() != PUNKT_SHA256:
            raise BenchError("IFEval tokenizer download did not match its expected checksum.")
        atomic_write(archive, data)

    english = cache / "tokenizers" / "punkt_tab" / "english"
    english.mkdir(parents=True, exist_ok=True)
    with ZipFile(BytesIO(data)) as source:
        for name in ("abbrev_types.txt", "collocations.tab", "ortho_context.tab", "sent_starters.txt"):
            contents = source.read(f"punkt_tab/english/{name}")
            target = english / name
            if not target.is_file() or target.read_bytes() != contents:
                atomic_write(target, contents)
    return cache


def atomic_write(path: Path, data: bytes) -> None:
    with NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        pending = Path(handle.name)
        handle.write(data)
    try:
        replace_checkpoint(pending, path)
    finally:
        pending.unlink(missing_ok=True)


def load_ifeval(profile: str, cache: Path) -> dict:
    try:
        import nltk
        from langdetect import DetectorFactory
        from instruction_following_eval import evaluation_lib
    except ImportError as exc:
        raise BenchError("Install requirements-ifeval.txt to run IFEval from source.") from exc

    raw = DATA.read_bytes().replace(b"\r\n", b"\n")
    if sha256(raw).hexdigest() != DATA_SHA256:
        raise BenchError("The bundled IFEval inputs do not match the published revision.")
    try:
        tokenizer = str(punkt_data(cache))
    except (OSError, BadZipFile, KeyError) as exc:
        raise BenchError("Could not prepare the IFEval tokenizer cache.") from exc
    if tokenizer not in nltk.data.path:
        nltk.data.path.insert(0, tokenizer)
    DetectorFactory.seed = 0

    examples = [evaluation_lib.InputExample(**json.loads(line)) for line in raw.splitlines()]
    if profile == "pilot":
        # Hash prompt keys rather than selecting on model output or instruction type.
        examples = sorted(examples, key=lambda example: sha256(
            f"llm-bench-ifeval-pilot-v1:{example.key}".encode()).digest())[:PILOT_SIZE]
        examples.sort(key=lambda example: example.key)
    tasks = [{"id": f"ifeval-{example.key}", "group": "ifeval", "prompt": example.prompt,
              "options": OPTIONS, "example": example} for example in examples]
    task_sha = sha256(",".join(task["id"] for task in tasks).encode()).hexdigest()
    return {
        "name": f"IFEval {profile}", "benchmark": "ifeval", "sha256": DATA_SHA256,
        "revision": REVISION, "scoring": SCORING, "selection_sha256": task_sha, "options": OPTIONS,
        "tasks": tasks, "score": score_response,
    }


def score_response(task: dict, text: str) -> dict:
    from instruction_following_eval import evaluation_lib

    example = task["example"]
    responses = {example.prompt: text}
    state = random.getstate()
    try:
        random.seed(example.key)
        strict = evaluation_lib.test_instruction_following_strict(example, responses)
        random.seed(example.key)
        loose = evaluation_lib.test_instruction_following_loose(example, responses)
    finally:
        random.setstate(state)
    return {
        "ifeval": {"strict": strict.follow_instruction_list, "loose": loose.follow_instruction_list},
        "score": float(strict.follow_all_instructions),
        "checks": [{"name": instruction, "gate": True, "score": float(passed),
                    "detail": "Passed strict scoring" if passed else
                    "Passed loose scoring only" if relaxed else "Missed under strict and loose scoring"}
                   for instruction, passed, relaxed in zip(
                       example.instruction_id_list, strict.follow_instruction_list,
                       loose.follow_instruction_list, strict=True)],
    }


def summarize_ifeval(run: dict) -> dict:
    """Compute prompt- and instruction-weighted accuracy using upstream verdicts."""
    rows = [row["ifeval"] for row in run["results"] if "ifeval" in row]
    summary = {"scored": len(rows), "planned": run["pack"]["tasks"] * run["settings"]["reps"]}
    for mode in ("strict", "loose"):
        verdicts = [row[mode] for row in rows]
        total = sum(map(len, verdicts))
        summary[f"prompt_{mode}"] = sum(map(all, verdicts)) / len(rows) if rows else None
        summary[f"instruction_{mode}"] = sum(map(sum, verdicts)) / total if total else None
    return summary
