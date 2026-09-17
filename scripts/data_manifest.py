"""data_manifest.py — checksum manifest for the gitignored corpus (Guide §4.4).

    make data-manifest   regenerate data/manifests/data.json
    make data-check      fail if the corpus on this machine does not match it

`data/` is gitignored: the corpora are large and BioRED carries its own licence,
so the bytes never enter the repo. §4.4 calls for them to be "DVC or
manifest-tracked" instead, and until now neither existed — which meant a run
could cite a split that nobody else could reconstruct or verify.

This is the low-tech half of that: a committed checksum of every corpus file,
plus the split sizes, so a teammate can prove their `data/` is the one the
committed `results.json` were produced from. It does not distribute the data.

The check skips cleanly when `data/` is absent, so it is safe in CI, where the
corpus is not downloaded.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT_DIR / "data"
MANIFEST_DIR = DATA_DIR / "manifests"
MANIFEST_FILE = MANIFEST_DIR / "data.json"

#: Corpus roots to manifest, relative to data/. Order is stable so the JSON is.
DATASETS: tuple[str, ...] = ("biored", "raw/biored")

#: Files we never hash: caches, the manifest itself, OS litter.
SKIP_NAMES: frozenset[str] = frozenset({".gitkeep", "Thumbs.db", ".DS_Store"})


def sha256_of(path: Path) -> str:
    """Streaming digest — the raw BioRED dumps do not fit comfortably in memory."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while chunk := handle.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def count_lines(path: Path) -> int:
    """Row count for JSONL, so a truncated ingest is visible without rehashing."""
    total = 0
    with open(path, "rb") as handle:
        while chunk := handle.read(1 << 20):
            total += chunk.count(b"\n")
    return total


def describe_file(path: Path, relative_to: Path) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "path": path.relative_to(relative_to).as_posix(),
        "bytes": path.stat().st_size,
        "sha256": sha256_of(path),
    }
    if path.suffix == ".jsonl":
        entry["lines"] = count_lines(path)
    return entry


def describe_splits(dataset_dir: Path) -> dict[str, int]:
    """Split name -> passage count, for the splits.json in this dataset, if any."""
    splits_file = dataset_dir / "splits.json"
    if not splits_file.exists():
        return {}
    with open(splits_file, encoding="utf-8") as handle:
        raw: dict[str, Any] = json.load(handle)
    return {k: len(v) for k, v in raw.items() if isinstance(v, list)}


def build_manifest() -> dict[str, Any]:
    datasets: dict[str, Any] = {}
    for name in DATASETS:
        dataset_dir = DATA_DIR / name
        if not dataset_dir.is_dir():
            continue
        files = sorted(
            (p for p in dataset_dir.rglob("*") if p.is_file() and p.name not in SKIP_NAMES),
            key=lambda p: p.relative_to(dataset_dir).as_posix(),
        )
        entry: dict[str, Any] = {"files": [describe_file(p, dataset_dir) for p in files]}
        splits = describe_splits(dataset_dir)
        if splits:
            entry["splits"] = splits
        datasets[name] = entry
    return {
        "generated_by": "scripts/data_manifest.py",
        "note": "Checksums only. The corpora themselves are gitignored (Guide §4.4).",
        "datasets": datasets,
    }


def main(check_only: bool = False) -> int:
    if not DATA_DIR.is_dir() or not any((DATA_DIR / name).is_dir() for name in DATASETS):
        print("no corpus on this machine; nothing to manifest")
        return 0

    current = build_manifest()

    if check_only:
        if not MANIFEST_FILE.exists():
            print(f"{MANIFEST_FILE.relative_to(ROOT_DIR)} is missing; run: make data-manifest")
            return 1
        with open(MANIFEST_FILE, encoding="utf-8") as handle:
            committed: dict[str, Any] = json.load(handle)
        if committed == current:
            n = sum(len(d["files"]) for d in current["datasets"].values())
            print(f"corpus matches the manifest ({n} files)")
            return 0
        print("corpus does NOT match data/manifests/data.json:")
        for name, entry in current["datasets"].items():
            was = {f["path"]: f["sha256"] for f in committed["datasets"].get(name, {}).get("files", [])}
            now = {f["path"]: f["sha256"] for f in entry["files"]}
            for path in sorted(set(was) | set(now)):
                if was.get(path) != now.get(path):
                    state = "added" if path not in was else "removed" if path not in now else "changed"
                    print(f"  {name}/{path}: {state}")
            if was == now and committed["datasets"].get(name, {}).get("splits") != entry.get("splits"):
                print(f"  {name}: split sizes changed")
        return 1

    MANIFEST_DIR.mkdir(parents=True, exist_ok=True)
    with open(MANIFEST_FILE, "w", encoding="utf-8") as handle:
        json.dump(current, handle, indent=2, sort_keys=False)
        handle.write("\n")
    n = sum(len(d["files"]) for d in current["datasets"].values())
    print(f"wrote {MANIFEST_FILE.relative_to(ROOT_DIR)} ({n} files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(check_only="--check" in sys.argv))
