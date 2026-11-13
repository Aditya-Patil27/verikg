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
from verikg.extract.agent import ExtractionAgent, pair_key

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
    n_empty = n_cached = n_refused = 0
    gleans = agent.glean_prompt_id is not None
    n_glean_calls = n_glean_refused = n_glean_malformed = n_glean_new = n_glean_repeats = 0
    scores: list[float] = []

    for passage in passages:
        result = agent.extract(passage, run_id=run.run_id, config_hash=cfg_hash, now=now())
        n_passages += 1
        n_cached += int(result.response.cached)
        if result.refused:
            n_refused += 1
            continue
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

        if not gleans:
            continue
        # Second pass (ADR-027): what did the first pass miss? A refused or broken
        # second answer costs nothing but the call: the first pass's rows stand.
        second = agent.glean(passage, result.candidates, run_id=run.run_id, config_hash=cfg_hash, now=now())
        n_glean_calls += 1
        n_cached += int(second.response.cached)
        if second.refused:
            n_glean_refused += 1
            continue
        if second.malformed:
            n_glean_malformed += 1
            continue
        n_proposed += second.n_proposed
        n_invalid += second.n_invalid
        n_duplicate += second.n_duplicate
        n_unresolved += len(second.unresolved_spans)
        known = {pair_key(c) for c in result.candidates}
        for cand in second.candidates:
            if pair_key(cand) in known:  # the pair is already in the graph; one row per pair
                n_glean_repeats += 1
                continue
            known.add(pair_key(cand))
            n_glean_new += 1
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
        "n_refused": n_refused,
        "refused_rate": _rate(n_refused, n_passages),
        "malformed_rate": _rate(n_malformed, n_passages),
        "invalid_triple_rate": _rate(n_invalid, n_proposed),
        "duplicate_triple_rate": _rate(n_duplicate, n_proposed),
        "unresolved_span_rate": _rate(n_unresolved, n_proposed),
        "mean_span_match_score": round(mean(scores), 4) if scores else None,
        "exact_span_share": _rate(sum(s == 1.0 for s in scores), len(scores)),
    }
    if gleans:
        summary["glean"] = {
            "prompt_id": agent.glean_prompt_id,
            "n_calls": n_glean_calls,
            "n_refused": n_glean_refused,
            "n_malformed": n_glean_malformed,
            "n_candidates_added": n_glean_new,
            "n_repeated_pairs_dropped": n_glean_repeats,
        }
    results = {**summary, COST_KEY: meter.snapshot() if meter is not None else None}
    run.write_results(results)
    return results


def _rate(part: int, whole: int) -> float | None:
    """``None`` rather than 0.0 for an empty denominator: "no data" is not "never"."""
    return round(part / whole, 4) if whole else None
