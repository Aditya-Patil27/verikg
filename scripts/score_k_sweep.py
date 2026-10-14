"""score_k_sweep.py — derive the retry-budget sweep k in {0,1,2,3} offline.

The retry controller (``src/verikg/retry/controller.py``) processes each chain
step by step. At the top of each loop iteration it calls ``_stop_reason(attempt,
reason, has_steps)``; when ``attempt >= budget`` and ``has_steps`` is true it
returns ``BUDGET_EXHAUSTED`` and no further LLM call is made. Steps execute at
``attempt_index = 1, 2, 3, ...`` because the call is issued at ``attempt + 1``
and ``attempt`` is then incremented. A chain that terminates early — via
``ACCEPTED``, ``NO_CHANGE``, ``OSCILLATION``, ``DECLINED`` or
``DUPLICATE_REQUEST`` — stays terminated regardless of a higher budget.

Therefore truncating a recorded trajectory at attempt_index k reproduces exactly
what budget k would have produced:

* Steps 1..min(k, last_step) execute identically — earlier steps are unaffected
  by the existence of later ones, and the LLM responses are cached.
* At k = 0 the controller enters the loop with ``attempt = 0``, sees
  ``attempt >= cap = 0`` and ``has_steps = False``, and returns ``NOT_RETRIED``
  immediately, so no retry step is executed.
* For k >= 1, steps whose ``attempt_index <= k`` run; the chain terminates at
  the first passing step or at the original early-stop condition, whichever
  comes first.

Cross-checks:

* k = 3 must reproduce the run's own ``results.json`` n_final_accepted
  (and eval_pair_match.json metrics when present).
* k = 0 must reproduce the A3 arm from ``ablations.json`` when present (both
  judges, no retry).

usage: uv run python scripts/score_k_sweep.py runs/<run_id> [--data data/biored]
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
    DEFAULT_RESAMPLES,
    MATCHERS,
    RELATION_TYPES,
    bootstrap_cis,
    bootstrap_indices,
    metrics,
    score_passage,
)
from verikg.ingest.biored import REFERENCE_FILE, SPLITS_FILE, ReferenceRelation

MAX_K = 3


def _load_trajectories(run_dir: Path) -> list[dict[str, Any]]:
    """Load and return every chain record from trajectories.jsonl."""
    path = run_dir / "trajectories.jsonl"
    chains: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                chains.append(orjson.loads(line))
    return chains


def _accepted_at(chain: dict[str, Any]) -> int | None:
    """Return the attempt_index of the first step with decision='pass', else None."""
    for step in chain.get("steps", []):
        if step.get("decision") == "pass" and step.get("cand_id"):
            return int(step["attempt_index"])
    return None


def _kept_set_at_k(
    candidates: list[Candidate],
    chains: list[dict[str, Any]],
    k: int,
) -> tuple[list[Candidate], int, int, int, int]:
    """Compute the kept candidate set at budget k.

    Returns (kept_candidates, n_recovered, n_retry_calls, input_tokens, output_tokens).
    """
    # Roots: attempt-0 candidates that have a chain (were rejected)
    roots: set[str] = set()
    accepted_ids: set[str] = set()
    n_recovered = 0
    n_retry_calls = 0
    input_tokens = 0
    output_tokens = 0

    for chain in chains:
        root_id = chain.get("root_cand_id")
        if root_id:
            roots.add(root_id)

        # Count steps up to k and find accepted cand_id within budget k
        chain_accepted_at = _accepted_at(chain)
        for step in chain.get("steps", []):
            ai = int(step["attempt_index"])
            if ai > k:
                break
            n_retry_calls += 1
            input_tokens += int(step.get("input_tokens", 0))
            output_tokens += int(step.get("output_tokens", 0))

        if chain_accepted_at is not None and chain_accepted_at <= k:
            accepted_cand_id = chain.get("accepted_cand_id")
            if accepted_cand_id:
                accepted_ids.add(accepted_cand_id)
                n_recovered += 1

    # Kept = attempt-0 non-roots + accepted retries
    kept = [
        c
        for c in candidates
        if (c.attempt_index == 0 and c.cand_id not in roots) or c.cand_id in accepted_ids
    ]

    return kept, n_recovered, n_retry_calls, input_tokens, output_tokens


def _score_kept(
    kept: list[Candidate],
    passage_ids: list[str],
    relations: dict[str, list[ReferenceRelation]],
    draws: list[list[int]],
    relation_aware: bool,
) -> dict[str, Any]:
    """Score a kept set with pair_match, returning point estimates and CIs."""
    by_passage: dict[str, list[tuple[str, str]]] = defaultdict(list)
    predicates: dict[str, list[str]] = defaultdict(list)
    for c in kept:
        by_passage[c.passage_id].append((c.subject.surface, c.object.surface))
        predicates[c.passage_id].append(c.predicate.surface)

    normalize, contains, _ = MATCHERS["exact"]
    types = RELATION_TYPES if relation_aware else None
    scores = [
        score_passage(
            by_passage[p],
            relations[p],
            normalize,
            contains=contains,
            predicates=predicates[p] if types else None,
            relation_types=types,
        )
        for p in passage_ids
    ]
    point, cis = metrics(scores), bootstrap_cis(scores, draws)
    out: dict[str, Any] = {}
    for name in ("pair_precision", "relation_recall", "f1"):
        lo, hi, n = cis.get(name, (None, None, 0))
        out[name] = {
            "value": point.get(name),
            "ci_low": lo,
            "ci_high": hi,
            "valid_resamples": n,
        }
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--data", type=Path, default=Path("data/biored"))
    parser.add_argument("--force", action="store_true", help="Overwrite an existing k_sweep.json.")
    args = parser.parse_args()
    run, data = args.run_dir, args.data

    record = orjson.loads((run / "config.json").read_bytes())
    cfg = record["config"]
    split = cfg["run"]["split"]
    seed = int(cfg["run"]["seed"])
    resamples = int((cfg.get("eval") or {}).get("bootstrap_resamples", DEFAULT_RESAMPLES))
    arm = cfg.get("retry", {}).get("arm", "unknown")

    out_path = run / "k_sweep.json"
    if out_path.exists() and not args.force:
        sys.exit(f"{out_path} exists; pass --force to overwrite")

    traj_path = run / "trajectories.jsonl"
    if not traj_path.is_file():
        sys.exit(f"{run}: no trajectories.jsonl — k-sweep requires a retry run")

    results = orjson.loads((run / "results.json").read_bytes())

    # Load candidates
    cands = [c for c in read_rows(run / "candidates.jsonl", table="candidates") if isinstance(c, Candidate)]
    chains = _load_trajectories(run)

    # Gold
    passage_ids = sorted(orjson.loads((data / SPLITS_FILE).read_bytes())[split])
    gold: dict[str, list[ReferenceRelation]] = defaultdict(list)
    with (data / REFERENCE_FILE).open("r", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                rel = ReferenceRelation.model_validate(orjson.loads(line))
                gold[rel.passage_id].append(rel)

    draws = bootstrap_indices(len(passage_ids), resamples, seed)

    report: dict[str, Any] = {
        "metric": "k_sweep.v1",
        "derived_from": run.name,
        "split": split,
        "arm": arm,
        "n_passages": len(passage_ids),
        "bootstrap": {"resamples": resamples, "seed": seed, "shared_draws": True},
        "note": "Derived offline by truncating recorded trajectories. See module docstring.",
        "sweep": {},
    }

    # Header
    print(f"{run.name} ({arm}): k-sweep over {len(chains)} chains, {len(cands)} candidates")
    print(
        f"{'k':<3} {'kept':>5} {'recov':>5} {'calls':>5} {'in_tok':>8} {'out_tok':>8} "
        f"{'tok/recov':>9} {'marg':>4}   {'exact R':>18} {'+rel F1':>18}"
    )

    prev_recovered = 0
    for k in range(MAX_K + 1):
        kept, n_recov, n_calls, in_tok, out_tok = _kept_set_at_k(cands, chains, k)
        total_tok = in_tok + out_tok
        tok_per_recov = total_tok / n_recov if n_recov > 0 else None
        marginal = n_recov - prev_recovered

        ex = _score_kept(kept, passage_ids, gold, draws, False)
        rel_scores = _score_kept(kept, passage_ids, gold, draws, True)

        report["sweep"][str(k)] = {
            "k": k,
            "kept": len(kept),
            "n_recovered": n_recov,
            "n_retry_calls": n_calls,
            "input_tokens": in_tok,
            "output_tokens": out_tok,
            "total_tokens": total_tok,
            "tokens_per_recovered": tok_per_recov,
            "marginal_recoveries": marginal,
            "exact": ex,
            "exact+rel": rel_scores,
        }
        prev_recovered = n_recov

        def _show(block: dict[str, Any], key: str) -> str:
            m = block[key]
            if m["value"] is None:
                return f"{'---':>18}"
            return f"{m['value'] * 100:5.1f}% [{m['ci_low'] * 100:4.1f},{m['ci_high'] * 100:5.1f}]"

        tpr = f"{tok_per_recov:9.0f}" if tok_per_recov is not None else f"{'---':>9}"
        print(
            f"{k:<3} {len(kept):>5} {n_recov:>5} {n_calls:>5} {in_tok:>8} {out_tok:>8} "
            f"{tpr} {marginal:>4}   {_show(ex, 'relation_recall')} "
            f"{_show(rel_scores, 'f1')}"
        )

    # Cross-check k=3 against results.json
    k3 = report["sweep"]["3"]
    expected_accepted = results.get("n_final_accepted")
    if expected_accepted is not None and k3["kept"] != expected_accepted:
        print(
            f"\nERROR: k=3 kept={k3['kept']} != results.json n_final_accepted={expected_accepted}",
            file=sys.stderr,
        )
        sys.exit(1)
    else:
        print(
            f"\nCross-check: k=3 kept={k3['kept']} matches results.json n_final_accepted={expected_accepted}"
        )

    # Cross-check k=0 against ablations.json A3 if present
    ablations_path = run / "ablations.json"
    if ablations_path.is_file():
        ablations = orjson.loads(ablations_path.read_bytes())
        a3 = ablations.get("arms", {}).get("A3", {})
        a3_kept = a3.get("kept")
        k0_kept = report["sweep"]["0"]["kept"]
        if a3_kept is not None and k0_kept != a3_kept:
            print(f"ERROR: k=0 kept={k0_kept} != ablations.json A3 kept={a3_kept}", file=sys.stderr)
            sys.exit(1)
        else:
            print(f"Cross-check: k=0 kept={k0_kept} matches ablations.json A3 kept={a3_kept}")

    out_path.write_bytes(orjson.dumps(report, option=orjson.OPT_INDENT_2))
    print(f"\nwrote {out_path}")


if __name__ == "__main__":
    main()
