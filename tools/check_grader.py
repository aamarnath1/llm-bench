"""Check the packaged grading entry point used by advanced and intermediate tests."""

import json
from pathlib import Path
import subprocess
import sys

from tests.test_intermediate import PACK, PROGRAMS
from task_pack import load_pack


def check_grader(executable: Path) -> None:
    """Grade all reference programs with the bundled worker and its normal deadline."""
    for task in load_pack(PACK)["tasks"]:
        if task["group"] != "programs":
            continue
        code = "def solve(xs):\n    " + PROGRAMS[task["id"]].replace("\n", "\n    ")
        cases = task["checks"][0]["cases"]
        result = subprocess.check_output(
            [executable, "--program-worker"], input=json.dumps([code, cases]).encode(), timeout=10
        )
        if result != str(len(cases)).encode():
            raise ValueError(f"Packaged grader failed {task['id']}")


if __name__ == "__main__":
    check_grader(Path(sys.argv[1]).resolve())
