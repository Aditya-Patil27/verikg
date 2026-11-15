"""score_paired_f1.py — paired bootstrap differences in recall, precision and F1 between two runs.

``verikg eval`` gives each run its own interval. Two runs on the same split can
also be compared passage by passage: both are scored on the same passages, and
one set of bootstrap draws (the run seed and resample count, as in
``eval_pair_match.json``) resamples the passages for both. The difference A - B
is significant when its 95% percentile interval excludes 0.

Each run is scored on what it output: every row for a run without judges, the
kept set (first-try passes plus accepted retries) for a judged run, exactly as
``verikg eval`` does (``pair_match._kept``). Gold is read through ``verikg.eval``
/ ``verikg.ingest`` only (ADR-007).

usage: uv run python scripts/score_paired_f1.py --pair RUN_A RUN_B [--pair ...]
       [--matcher exact --matcher contains] [--data data/biored] --out runs/<name>.json [--force]
"""

from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

import orjson

from verikg.common.jsonl import read_rows
from verikg.common.schemas import Candidate
from verikg.eval.pair_match import (
    MATCHERS,
    _kept,
    _load_run,
    bootstrap_indices,
    metrics,
    percentile,
    score_passage,
)
from verikg.ingest.biored import REFERENCE_FILE, SPLITS_FILE, ReferenceRelation

RATES = ("relation_recall", "pair_precision", "f1")


def _load(run_dir: Path) -> tuple[dict[str, list[tuple[str, str]]], str, int, int, str]:
    run_id, _cfg, split, seed, resamples = _load_run(run_dir)
    rows: list[Candidate] = []
    path = run_dir / "candidates.jsonl"
    if path.is_file():
        for row in read_rows(path, table="candidates"):
            assert isinstance(row, Candidate)
            rows.append(row)
    kept, _ = _kept(run_dir, rows)
    by_passage: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for cand in kept:
        by_passage[cand.passage_id].append((cand.subject.surface, cand.object.surface))
    return by_passage, split, seed, resamples, run_id


def compare(run_a: Path, run_b: Path, data: Path, matchers: list[str]) -> dict[str, Any]:
    a, split_a, seed, resamples, id_a = _load(run_a)
    b, split_b, seed_b, resamples_b, id_b = _load(run_b)
    if (split_a, seed, resamples) != (split_b, seed_b, resamples_b):
        raise ValueError(f"{id_a} and {id_b} differ in split, seed or resamples; not paired")
    split_ids = orjson.loads((data / SPLITS_FILE).read_bytes())[split_a]
    passage_ids = sorted(set(split_ids) | set(a) | set(b))
    wanted = set(passage_ids)
    relations: dict[str, list[ReferenceRelation]] = defaultdict(list)
    with (data / REFERENCE_FILE).open("r", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                rel = ReferenceRelation.model_validate(orjson.loads(line))
                if rel.passage_id in wanted:
                    relations[rel.passage_id].append(rel)
    indices = bootstrap_indices(len(passage_ids), resamples, seed)

    out: dict[str, Any] = {"a": id_a, "b": id_b, "split": split_a, "n_passages": len(passage_ids)}
    for name in matchers:
        normalize, contains, _ = MATCHERS[name]
        sa = [score_passage(a[p], relations[p], normalize, contains=contains) for p in passage_ids]
        sb = [score_passage(b[p], relations[p], normalize, contains=contains) for p in passage_ids]
        ma, mb = metrics(sa), metrics(sb)
        entry: dict[str, Any] = {}
        for rate in RATES:
            diffs = []
            for draw in indices:
                ra = metrics([sa[i] for i in draw])[rate]
                rb = metrics([sb[i] for i in draw])[rate]
                if ra is not None and rb is not None:
                    diffs.append(ra - rb)
            diffs.sort()
            low, high = percentile(diffs, 0.025), percentile(diffs, 0.975)
            pa, pb = ma[rate], mb[rate]
            point = None if pa is None or pb is None else pa - pb
            entry[rate] = {
                "a": ma[rate],
                "b": mb[rate],
                "diff": point,
                "ci_low": low,
                "ci_high": high,
                "valid_resamples": len(diffs),
                "significant": low > 0 or high < 0,
            }
        out[name] = entry
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--pair", nargs=2, action="append", required=True, metavar=("RUN_A", "RUN_B"))
    parser.add_argument("--matcher", action="append", choices=sorted(MATCHERS))
    parser.add_argument("--data", type=Path, default=Path("data/biored"))
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    if args.out.exists() and not args.force:
        sys.exit(f"{args.out} exists; pass --force to overwrite")
    matchers = args.matcher or ["exact", "contains"]

    report: dict[str, Any] = {
        "metric": "paired bootstrap difference A - B (pair_match), passages resampled with the run seed",
        "pairs": [],
    }
    for run_a, run_b in args.pair:
        result = compare(Path(run_a), Path(run_b), args.data, matchers)
        report["pairs"].append(result)
        for name in matchers:
            for rate in RATES:
                e = result[name][rate]
                flag = "SIG" if e["significant"] else "ns"
                print(
                    f"{result['a']} - {result['b']}  {name:<8} {rate:<16} "
                    f"{e['diff']:+.3f} [{e['ci_low']:+.3f}, {e['ci_high']:+.3f}] {flag}"
                )
    args.out.write_bytes(orjson.dumps(report, option=orjson.OPT_INDENT_2) + b"\n")
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
