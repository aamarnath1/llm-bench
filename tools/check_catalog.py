"""Check the download catalog against public metadata without fetching model weights."""

from hashlib import sha256
import json
import logging
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen

from bench_catalog import MODELS
from bench_references import References


def main() -> None:
    """Fail on changed downloads and flag leaderboard families for editorial review."""
    logging.basicConfig(level=logging.INFO)
    changed = []
    for tag, (_, _, size, digest, _) in MODELS.items():
        name, variant = tag.split(":")
        url = f"https://registry.ollama.ai/v2/library/{name}/manifests/{variant}"
        with urlopen(url, timeout=15) as response:
            raw = response.read(1_000_000)
        manifest = json.loads(raw)
        total = manifest["config"]["size"] + sum(row["size"] for row in manifest["layers"])
        if total != size or not sha256(raw).hexdigest().startswith(digest):
            changed.append(tag)
    logging.info(f"Checked {len(MODELS)} Ollama packages. Changed tags {changed}")
    with TemporaryDirectory() as folder:
        root = Path(folder)
        snapshot = References(root).refresh("manual")
        saved = json.loads((root / "current.json").read_text(encoding="utf8"))
        rows = json.loads(bytes.fromhex(saved["payload"]))["rows"]
        included = {row[0] for row in snapshot["rows"]}
        families = sorted({row["base_model"] for row in rows} - included)
        logging.info(f"Validated OpenEvals revision {snapshot['revision']}")
        logging.info(f"Other leaderboard models to review {families}")
    if changed:
        raise SystemExit("Review changed packages before updating the catalog.")


if __name__ == "__main__":
    main()
