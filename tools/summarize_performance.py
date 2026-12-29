"""Compare paired dashboard timing files from one runner."""

import json
import logging
from math import ceil
from pathlib import Path
from statistics import median
import sys


def summarize(folder: Path) -> str:
    """Report medians and nearest-rank p95 in milliseconds with two frame callbacks."""
    runs = [json.loads((folder / f"{key}.json").read_text(encoding="utf8"))
            for key in ("base1", "base2", "new1", "new2")]
    first = runs[0]
    for run in runs:
        for key in ("fixture", "platform", "machine", "browser"):
            if run[key] != first[key]:
                raise ValueError(f"Unmatched {key}")
        if run["samples"].keys() != first["samples"].keys():
            raise ValueError("Unmatched actions")
    lines = [f'### {first["platform"]} {first["machine"]}, browser {first["browser"]}',
             "", "Synthetic dashboard interactions including two animation frames (ms).",
             "", "|Action|N each|Beta 12 median|Preview median|Speedup|Beta 12 p95|Preview p95|",
             "|---|---:|---:|---:|---:|---:|---:|"]
    for action in first["samples"]:
        n = 20 if action == "overview" else 40
        groups = [sorted(row["elapsed"] for run in group for row in run["samples"][action])
                  for group in (runs[:2], runs[2:])]
        if any(len(group) != n or group[0] <= 0 for group in groups):
            raise ValueError(f"Incomplete timing for {action}")
        a, b = map(median, groups)
        left, right = (group[ceil(.95 * n) - 1] for group in groups)
        lines.append(f"|{action}|{n}|{a:.2f}|{b:.2f}|{a/b:.2f}x|{left:.2f}|{right:.2f}|")
    return "\n".join(lines)


if __name__ == "__main__":
    logging.basicConfig(stream=sys.stdout, format="%(message)s", level=logging.INFO)
    logging.info(summarize(Path(sys.argv[1])))
