"""tune_nli_threshold.py — choose detect.threshold on dev, from a finished judged run.

No API calls and no model: every attempt-0 candidate's P(entailment) is already in
the run's verdicts.jsonl. For each threshold t it rebuilds the attempt-0 output of
verify-and-discard (detector score >= t AND verifier pass, no retries), scores it
against BioRED, and reports the t with the best exact+rel F1. The detector judges
the whole triple, relation included, so the relation-aware matcher is the label
that fits it. The pair-only exact F1 is printed next to it.

Tune on dev ONLY (configs/base.yaml). Gold is read through verikg.eval, never by
the pipeline (ADR-007): this script picks a config value; the run never sees gold.

Writes the whole grid to runs/<run>/nli_sweep.json for the paper table.

usage: uv run python scripts/tune_nli_threshold.py runs/<dev run with detect + verify>
"""

from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from pathlib import Path

import orjson

from verikg.common.jsonl import read_rows
from verikg.common.schemas import Candidate, Verdict
from verikg.eval.pair_match import MATCHERS, RELATION_TYPES, metrics, score_passage
from verikg.ingest.biored import REFERENCE_FILE, SPLITS_FILE, ReferenceRelation

GRID = (0.0, 0.001, 0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 0.99)
DETECT_PREFIX = "detect."


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--data", type=Path, default=Path("data/biored"))
    args = parser.parse_args()
    run, data = args.run_dir, args.data

    record = orjson.loads((run / "config.json").read_bytes())
    cfg = record["config"]
    split, used = cfg["run"]["split"], float(cfg["detect"]["threshold"])
    if split != "dev":
        sys.exit(f"{run}: split is {split!r}; tune on dev only")
    if not (cfg["detect"]["enabled"] and cfg["verify"]["enabled"]):
        sys.exit(f"{run}: needs both detect and verify enabled")

    cands = [c for c in read_rows(run / "candidates.jsonl", table="candidates") if isinstance(c, Candidate)]
    first = {c.cand_id: c for c in cands if c.attempt_index == 0}
    nli_score: dict[str, float] = {}
    hard_fail: set[str] = set()  # detector fails the threshold cannot move (e.g. SPAN_UNRESOLVABLE)
    verify_fail: set[str] = set()
    for v in read_rows(run / "verdicts.jsonl", table="verdicts"):
        assert isinstance(v, Verdict)
        if v.cand_id not in first:
            continue
        if v.verifier_id.startswith(DETECT_PREFIX):
            if v.reason_code is not None and v.reason_code.value != "NO_SPAN_SUPPORT":
                hard_fail.add(v.cand_id)
            elif v.score is not None:
                nli_score[v.cand_id] = v.score
        elif v.decision == "fail":
            verify_fail.add(v.cand_id)

    split_ids: list[str] = orjson.loads((data / SPLITS_FILE).read_bytes())[split]
    passage_ids = sorted(split_ids)
    relations: dict[str, list[ReferenceRelation]] = defaultdict(list)
    with (data / REFERENCE_FILE).open("r", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                rel = ReferenceRelation.model_validate(orjson.loads(line))
                relations[rel.passage_id].append(rel)

    def kept_at(t: float) -> list[Candidate]:
        return [
            c
            for cid, c in first.items()
            if cid not in hard_fail and cid not in verify_fail and nli_score.get(cid, 1.0) >= t
        ]

    expected = orjson.loads((run / "results.json").read_bytes())["n_accepted_attempt0"]
    if len(kept_at(used)) != expected:
        sys.exit(f"rebuilt {len(kept_at(used))} attempt-0 passes at t={used}, results.json says {expected}")

    def rates(
        kept: list[Candidate], relation_types: dict[str, frozenset[str]] | None
    ) -> dict[str, float | None]:
        pairs: dict[str, list[tuple[str, str]]] = defaultdict(list)
        preds: dict[str, list[str]] = defaultdict(list)
        for c in kept:
            pairs[c.passage_id].append((c.subject.surface, c.object.surface))
            preds[c.passage_id].append(c.predicate.surface)
        normalize, contains, _ = MATCHERS["exact"]
        scores = [
            score_passage(
                pairs[p],
                relations[p],
                normalize,
                contains=contains,
                predicates=preds[p] if relation_types else None,
                relation_types=relation_types,
            )
            for p in passage_ids
        ]
        return metrics(scores)

    print(
        f"{run.name}: {len(first)} attempt-0 candidates, {len(verify_fail)} verifier fails; ran at t={used}"
    )
    print(f"{'t':>6} {'kept':>5}   exact+rel P / R / F1       exact P / R / F1")
    best: tuple[float, float] | None = None
    grid_rows: list[dict[str, object]] = []
    for t in GRID:
        kept = kept_at(t)
        rel_m, pair_m = rates(kept, RELATION_TYPES), rates(kept, None)
        grid_rows.append({"t": t, "kept": len(kept), "exact+rel": rel_m, "exact": pair_m})
        row = "  ".join(
            " / ".join(f"{(m[k] or 0) * 100:5.1f}" for k in ("pair_precision", "relation_recall", "f1"))
            for m in (rel_m, pair_m)
        )
        print(f"{t:>6} {len(kept):>5}   {row}")
        score = rel_m["f1"] or 0.0
        if best is None or score > best[1]:  # ties keep the lowest t: reject no more than needed
            best = (t, score)
    assert best is not None
    print(f"\nbest exact+rel F1 on dev: t={best[0]} (F1 {best[1] * 100:.1f})")

    # The paper's sweep table (scripts/make_tables.py) is built from this file.
    report = {
        "metric": "nli_threshold_sweep.v1",
        "derived_from": run.name,
        "split": split,
        "threshold_used": used,
        "n_attempt0": len(first),
        "n_verifier_fail": len(verify_fail),
        "grid": grid_rows,
        "best_threshold": best[0],
    }
    out_path = run / "nli_sweep.json"
    out_path.write_bytes(orjson.dumps(report, option=orjson.OPT_INDENT_2))
    print(f"wrote {out_path}")


if __name__ == "__main__":
    main()
