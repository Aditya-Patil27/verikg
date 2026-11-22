"""The retry run: A3 (``k=0``), A4 (``targeted``), placebo and A4-random (FR-6, P4.5).

Like :func:`verikg.extract.runner.run_extraction`, but every passage goes through
:class:`~verikg.retry.controller.RetryController`. Canonical rows go to the
``candidates`` and ``verdicts`` tables; one trajectory record per chain goes to
``trajectories.jsonl`` (not a canonical table, so ``schemas.TABLES`` is untouched).

The matched-budget numbers live in ``results.json``: ``extra_calls`` and
``extra_input_tokens``/``extra_output_tokens`` count every retry request *as
issued*, whether the cache answered or the API did, so two arms are compared on
the budget they consumed rather than on how warm the cache happened to be.
``extra_api_calls`` is the uncached subset. ``n_format_repairs`` counts the
attempts that answered a malformed response with the shared format-repair prompt
(identical in every arm); ``n_content_retries`` counts the rest, where the arms differ.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import datetime
from typing import Any

import orjson

from verikg.common.cost import CostMeter
from verikg.common.reasons import ReasonCode
from verikg.common.run import COST_KEY, RunDir
from verikg.common.schemas import Passage
from verikg.retry.controller import RetryController, Termination

__all__ = ["TRAJECTORIES_FILENAME", "run_retry"]

TRAJECTORIES_FILENAME = "trajectories.jsonl"


def run_retry(
    passages: Iterable[Passage],
    controller: RetryController,
    run: RunDir,
    *,
    now: Callable[[], datetime],
    meter: CostMeter | None = None,
) -> dict[str, Any]:
    """Run the retry loop over ``passages`` into ``run`` and write ``results.json``."""
    if run.is_complete() or run.table_path("candidates").exists():
        raise FileExistsError(f"{run!r} already has candidates; start a new run (resume is plan 02-04)")

    cfg = controller.config
    cfg_hash = run.config_hash
    trajectories = run.path / TRAJECTORIES_FILENAME

    per_reason: dict[str, dict[str, int]] = {
        code.value: {"attempts": 0, "recoveries": 0, "chains": 0, "chains_recovered": 0}
        for code in ReasonCode
    }
    terminations = {t.value: 0 for t in Termination}
    n = dict.fromkeys(
        (
            "n_passages", "n_refused_attempt0", "n_malformed_attempt0",
            "n_candidates_attempt0", "n_failed_attempt0",
            "n_accepted_attempt0", "n_retry_candidates", "n_recovered", "n_final_accepted",
            "n_anchored", "n_escalated", "n_format_repairs", "n_content_retries",
            "extra_calls", "extra_api_calls",
            "extra_input_tokens", "extra_output_tokens",
        ),
        0,
    )  # fmt: skip

    with trajectories.open("ab") as traj:
        for passage in passages:
            out = controller.process(passage, run_id=run.run_id, config_hash=cfg_hash, now=now)
            for cand in out.candidates:
                run.append("candidates", cand)
            for verdict in out.verdicts:
                run.append("verdicts", verdict)

            attempt_of = {c.cand_id: c.attempt_index for c in out.candidates}
            n["n_passages"] += 1
            n["n_refused_attempt0"] += int(out.attempt0.refused)
            n["n_malformed_attempt0"] += int(out.attempt0.malformed)
            n["n_candidates_attempt0"] += out.n_candidates_attempt0
            n["n_failed_attempt0"] += out.n_failed_attempt0
            n["n_retry_candidates"] += sum(c.attempt_index > 0 for c in out.candidates)
            n["n_final_accepted"] += len(out.accepted_cand_ids)
            recovered = sum(attempt_of[cid] > 0 for cid in out.accepted_cand_ids)
            n["n_recovered"] += recovered
            n["n_accepted_attempt0"] += len(out.accepted_cand_ids) - recovered

            for chain in out.chains:
                traj.write(orjson.dumps(chain.to_json()) + b"\n")
                assert chain.termination is not None
                terminations[chain.termination.value] += 1
                n["n_escalated"] += int(chain.disposition == "human_review")
                if chain.root_reason is not None:
                    per_reason[chain.root_reason.value]["chains"] += 1
                    per_reason[chain.root_reason.value]["chains_recovered"] += int(
                        chain.termination is Termination.ACCEPTED
                    )
                for step in chain.steps:
                    bucket = per_reason[step.triggering_reason.value]
                    bucket["attempts"] += 1
                    bucket["recoveries"] += int(step.decision == "pass")
                    n["n_anchored"] += int(step.anchored)
                    n["n_format_repairs"] += int(step.format_repair)
                    n["n_content_retries"] += int(not step.format_repair)
                    n["extra_calls"] += 1
                    n["extra_api_calls"] += int(not step.cached)
                    n["extra_input_tokens"] += step.input_tokens
                    n["extra_output_tokens"] += step.output_tokens

    results: dict[str, Any] = {
        "system": f"retry:{cfg.arm.value}",
        "arm": cfg.arm.value,
        "k": cfg.budget,
        "retry_config": {
            "reason_budget": {code.value: cap for code, cap in cfg.reason_budget.items()},
            "resample_temperature": cfg.resample_temperature,
            "seed_base": cfg.seed_base,
            "no_change": cfg.no_change,
            "oscillation_state": cfg.oscillation_state,
            "abstain_is_fail": cfg.abstain_is_fail,
            "escalate_on_exhaustion": cfg.on_exhaustion,
            "max_retry_calls": cfg.max_retry_calls,
            "prompt_version": cfg.prompt_version,
            "forbid_type_drop": cfg.forbid_type_drop,
        },
        **n,
        "per_reason": per_reason,
        "terminations": terminations,
        COST_KEY: meter.snapshot() if meter is not None else None,
    }
    run.write_results(results)
    return results
