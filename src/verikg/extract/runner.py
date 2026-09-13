"""The ``B0`` loop: extract every passage, write candidates, summarise (FR-2.3, P1.5).

``B0`` is a first-class configuration, not a special case of the retry loop: no
detection, no verification, no retry. This module is that whole configuration.

Resume (NFR-3, plan 02-04) is not implemented here yet. What already holds is
the cheap half: an interrupted run re-launched in a *new* run directory replays
every finished passage from the response cache without spending quota. What does
not hold yet is appending into the *same* run directory, which is why
:func:`run_extraction` refuses a run that already has candidates.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import datetime
from statistics import mean
from typing import Any

from verikg.common.cost import CostMeter
from verikg.common.run import COST_KEY, RunDir
from verikg.common.schemas import Passage
from verikg.extract.agent import ExtractionAgent

__all__ = ["run_extraction"]


def run_extraction(
    passages: Iterable[Passage],
    agent: ExtractionAgent,
    run: RunDir,
    *,
    now: Callable[[], datetime],
    meter: CostMeter | None = None,
) -> dict[str, Any]:
    """Run ``B0`` over ``passages`` into ``run`` and write ``results.json``.

    Returns the same summary that is written. Rates are over *proposed* triples,
    so "how often does the model quote evidence that is not in the passage" reads
    directly off ``unresolved_span_rate``.
    """
    if run.is_complete() or run.table_path("candidates").exists():
        raise FileExistsError(f"{run!r} already has candidates; start a new run (resume is plan 02-04)")

    cfg_hash = run.config_hash
    n_passages = n_malformed = n_proposed = n_invalid = n_duplicate = n_unresolved = 0
    n_empty = n_cached = 0
    scores: list[float] = []

    for passage in passages:
        result = agent.extract(passage, run_id=run.run_id, config_hash=cfg_hash, now=now())
        n_passages += 1
        n_cached += int(result.response.cached)
        if result.malformed:
            n_malformed += 1
            continue
        n_proposed += result.n_proposed
        n_invalid += result.n_invalid
        n_duplicate += result.n_duplicate
        n_unresolved += len(result.unresolved_spans)
        n_empty += int(result.n_proposed == 0)
        for cand in result.candidates:
            run.append("candidates", cand)
            scores.append(cand.span_match_score)

    summary: dict[str, Any] = {
        "system": "B0",
        "prompt_id": agent.prompt_id,
        "n_passages": n_passages,
        "n_candidates": len(scores),
        "n_proposed": n_proposed,
        "n_passages_empty": n_empty,
        "n_cache_hits": n_cached,
        "malformed_rate": _rate(n_malformed, n_passages),
        "invalid_triple_rate": _rate(n_invalid, n_proposed),
        "duplicate_triple_rate": _rate(n_duplicate, n_proposed),
        "unresolved_span_rate": _rate(n_unresolved, n_proposed),
        "mean_span_match_score": round(mean(scores), 4) if scores else None,
        "exact_span_share": _rate(sum(s == 1.0 for s in scores), len(scores)),
    }
    results = {**summary, COST_KEY: meter.snapshot() if meter is not None else None}
    run.write_results(results)
    return results


def _rate(part: int, whole: int) -> float | None:
    """``None`` rather than 0.0 for an empty denominator: "no data" is not "never"."""
    return round(part / whole, 4) if whole else None
