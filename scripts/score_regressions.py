"""score_regressions.py — per-arm, per-reason regression analysis.

For each retry arm and each reason code, measure:

* ``n_rejected_attempt0``: candidates rejected at attempt 0 for this reason.
* ``n_rejected_matching_gold``: of those, how many match a gold relation
  (false rejections by the judges).
* ``n_recovered``: chains that produced an accepted retry.
* ``n_recovered_matching_gold``: of recovered, how many match gold.
* ``n_not_recovered_matching_gold``: false rejections that were NOT recovered
  (gold triples lost to judge error).
* ``net_gain``: ``n_recovered_matching_gold - n_not_recovered_matching_gold``.
  Positive = the retry loop gained more gold triples than it lost.
* ``n_entity_type_repairs``: chains rooted in ``ENTITY_TYPE_INVALID`` where the
  retry changed a blank/null entity type to a non-blank one (a common structural
  fix distinct from content recovery).

A net gain < 0 for a reason code means the judges reject more true triples than
the retry loop can recover — that reason's retry budget should be zero, and the
finding should be reported.

Gold is read through ``verikg.eval`` / ``verikg.ingest`` only (ADR-007).

usage: uv run python scripts/score_regressions.py runs/<run_id> [--data data/biored]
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
from verikg.eval.pair_match import MATCHERS, score_passage
from verikg.ingest.biored import REFERENCE_FILE, ReferenceRelation


def _matches_gold(
    cand: Candidate,
    relations: list[ReferenceRelation],
) -> bool:
    """Check if a candidate's entity pair matches any gold relation (exact matcher)."""
    if not relations:
        return False
    result = score_passage(
        [(cand.subject.surface, cand.object.surface)],
        relations,
        MATCHERS["exact"][0],
        contains=MATCHERS["exact"][1],
    )
    return result.n_candidates_matched > 0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--data", type=Path, default=Path("data/biored"))
    parser.add_argument("--force", action="store_true", help="Overwrite an existing regressions.json.")
    args = parser.parse_args()
    run, data = args.run_dir, args.data

    record = orjson.loads((run / "config.json").read_bytes())
    cfg = record["config"]
    split = cfg["run"]["split"]
    arm = cfg.get("retry", {}).get("arm", "unknown")

    out_path = run / "regressions.json"
    if out_path.exists() and not args.force:
        sys.exit(f"{out_path} exists; pass --force to overwrite")

    traj_path = run / "trajectories.jsonl"
    if not traj_path.is_file():
        sys.exit(f"{run}: no trajectories.jsonl — regression analysis requires a retry run")

    # Load candidates
    cands_by_id: dict[str, Candidate] = {}
    for c in read_rows(run / "candidates.jsonl", table="candidates"):
        assert isinstance(c, Candidate)
        cands_by_id[c.cand_id] = c

    # Load trajectories
    chains: list[dict[str, Any]] = []
    with traj_path.open("r", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                chains.append(orjson.loads(line))

    # Gold
    gold: dict[str, list[ReferenceRelation]] = defaultdict(list)
    with (data / REFERENCE_FILE).open("r", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                rel = ReferenceRelation.model_validate(orjson.loads(line))
                gold[rel.passage_id].append(rel)

    # Per-reason analysis
    reason_stats: dict[str, dict[str, int]] = defaultdict(
        lambda: {
            "n_rejected_attempt0": 0,
            "n_rejected_matching_gold": 0,
            "n_recovered": 0,
            "n_recovered_matching_gold": 0,
            "n_not_recovered_matching_gold": 0,
            "net_gain": 0,
            "n_entity_type_repairs": 0,
        }
    )

    totals = {
        "n_rejected_attempt0": 0,
        "n_rejected_matching_gold": 0,
        "n_recovered": 0,
        "n_recovered_matching_gold": 0,
        "n_not_recovered_matching_gold": 0,
        "net_gain": 0,
        "n_entity_type_repairs": 0,
    }

    for chain in chains:
        root_reason = chain.get("root_reason")
        if root_reason is None:
            continue
        root_cand_id = chain.get("root_cand_id")
        if root_cand_id is None:
            continue  # passage chain

        root_cand = cands_by_id.get(root_cand_id)
        if root_cand is None:
            continue

        passage_gold = gold.get(root_cand.passage_id, [])
        root_matches_gold = _matches_gold(root_cand, passage_gold)

        accepted_cand_id = chain.get("accepted_cand_id")
        is_recovered = accepted_cand_id is not None

        accepted_matches_gold = False
        is_entity_type_repair = False
        if is_recovered and accepted_cand_id in cands_by_id:
            accepted_cand = cands_by_id[accepted_cand_id]
            accepted_matches_gold = _matches_gold(accepted_cand, passage_gold)

            # Check for entity type repair
            if root_reason == "ENTITY_TYPE_INVALID":
                root_subj_type = root_cand.subject.type or ""
                root_obj_type = root_cand.object.type or ""
                acc_subj_type = accepted_cand.subject.type or ""
                acc_obj_type = accepted_cand.object.type or ""
                if (not root_subj_type and acc_subj_type) or (not root_obj_type and acc_obj_type):
                    is_entity_type_repair = True

        stats = reason_stats[root_reason]
        stats["n_rejected_attempt0"] += 1
        totals["n_rejected_attempt0"] += 1

        if root_matches_gold:
            stats["n_rejected_matching_gold"] += 1
            totals["n_rejected_matching_gold"] += 1

        if is_recovered:
            stats["n_recovered"] += 1
            totals["n_recovered"] += 1
            if accepted_matches_gold:
                stats["n_recovered_matching_gold"] += 1
                totals["n_recovered_matching_gold"] += 1
            if is_entity_type_repair:
                stats["n_entity_type_repairs"] += 1
                totals["n_entity_type_repairs"] += 1

        if root_matches_gold and not (is_recovered and accepted_matches_gold):
            stats["n_not_recovered_matching_gold"] += 1
            totals["n_not_recovered_matching_gold"] += 1

    # Compute net gain
    for stats in [*reason_stats.values(), totals]:
        stats["net_gain"] = stats["n_recovered_matching_gold"] - stats["n_not_recovered_matching_gold"]

    report: dict[str, Any] = {
        "metric": "regressions.v1",
        "derived_from": run.name,
        "split": split,
        "arm": arm,
        "note": "Per-reason regression analysis. Gold is read through verikg.eval only (ADR-007).",
        "per_reason": dict(reason_stats),
        "total": totals,
    }

    # Print summary
    print(f"{run.name} ({arm}): regression analysis")
    print(
        f"{'reason':<24} {'rejected':>8} {'gold':>5} {'recov':>5} {'recov+gold':>10} "
        f"{'lost':>5} {'net':>5} {'etype':>5}"
    )
    for reason, stats in sorted(reason_stats.items()):
        if stats["n_rejected_attempt0"] == 0:
            continue
        print(
            f"{reason:<24} {stats['n_rejected_attempt0']:>8} "
            f"{stats['n_rejected_matching_gold']:>5} "
            f"{stats['n_recovered']:>5} "
            f"{stats['n_recovered_matching_gold']:>10} "
            f"{stats['n_not_recovered_matching_gold']:>5} "
            f"{stats['net_gain']:>5} "
            f"{stats['n_entity_type_repairs']:>5}"
        )
    print(
        f"{'TOTAL':<24} {totals['n_rejected_attempt0']:>8} "
        f"{totals['n_rejected_matching_gold']:>5} "
        f"{totals['n_recovered']:>5} "
        f"{totals['n_recovered_matching_gold']:>10} "
        f"{totals['n_not_recovered_matching_gold']:>5} "
        f"{totals['net_gain']:>5} "
        f"{totals['n_entity_type_repairs']:>5}"
    )

    out_path.write_bytes(orjson.dumps(report, option=orjson.OPT_INDENT_2))
    print(f"\nwrote {out_path}")


if __name__ == "__main__":
    main()
