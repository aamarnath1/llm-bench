"""Shared errors and file handling for local benchmarks."""

from pathlib import Path
import time


class BenchError(Exception):
    """A benchmark failure that can be included in a shareable report."""


def replace_checkpoint(pending: Path, target: Path) -> None:
    """Allow a short-lived Windows reader to release the old checkpoint."""
    for delay in (0.025, 0.05, 0.1, 0.2, 0.4):
        try:
            pending.replace(target)
            return
        except PermissionError:
            time.sleep(delay)
    pending.replace(target)
