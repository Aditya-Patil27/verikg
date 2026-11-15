"""Build data/kaggle_small/verikg.tar.gz for the ADR-028 small-model kernel.

It holds what ``verikg run`` reads: ``src``, ``configs``, ``prompts``,
``pyproject.toml``, and ``data/biored`` with only the dev split. Passages outside
dev, reference relations and entity files stay on this machine (ADR-007), so the
kernel can neither score itself nor touch the test split by mistake.
"""

from __future__ import annotations

import io
import json
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "data" / "kaggle_small"
SPLIT = "dev"


def main() -> None:
    splits = json.loads((ROOT / "data/biored/splits.json").read_text(encoding="utf-8"))
    keep = set(splits[SPLIT])
    rows = [
        line
        for line in (ROOT / "data/biored/passages.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip() and json.loads(line)["passage_id"] in keep
    ]
    assert len(rows) == len(keep), (len(rows), len(keep))
    OUT.mkdir(parents=True, exist_ok=True)

    def add_bytes(tf: tarfile.TarFile, name: str, data: bytes) -> None:
        info = tarfile.TarInfo(name)
        info.size = len(data)
        tf.addfile(info, io.BytesIO(data))

    def skip(info: tarfile.TarInfo) -> tarfile.TarInfo | None:
        return None if "__pycache__" in info.name or info.name.endswith(".pyc") else info

    with tarfile.open(OUT / "verikg.tar.gz", "w:gz") as tf:
        for part in ("src", "configs", "prompts", "pyproject.toml", "README.md"):
            tf.add(ROOT / part, arcname=part, filter=skip)
        add_bytes(tf, "data/biored/passages.jsonl", ("\n".join(rows) + "\n").encode())
        add_bytes(tf, "data/biored/splits.json", json.dumps({SPLIT: splits[SPLIT]}, indent=1).encode())
    meta = {
        "title": "verikg-smallmodel-code",
        "id": "aditya32211/verikg-smallmodel-code",
        "licenses": [{"name": "other"}],
    }
    (OUT / "dataset-metadata.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    print(f"{OUT / 'verikg.tar.gz'}: {len(rows)} dev passages")


if __name__ == "__main__":
    main()
