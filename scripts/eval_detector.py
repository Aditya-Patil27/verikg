"""eval_detector.py — does the fine-tuned detector rank dev candidates better than zero-shot?

Joins the Kaggle scores (``scripts/kaggle/detector/train_detector.py``) with dev
gold, which only ever lives on this machine (ADR-007). For each model column it
reports AUROC against gold-correctness with a passage-bootstrap 95% CI, and the
paired AUROC gain over the zero-shot fallback on the same resamples.

Populations (all dev):

* ``b0_attempt0`` — every first-try candidate of B0 (run_2026_09_21_dc7bbb):
  everything a detector would see.
* ``kept_targeted`` — the targeted run's kept triples that carry an NLI verdict
  score (run_2026_09_21_46af21). This is the set behind the reported
  AUROC = 0.49, so it doubles as a cross-check: the pipeline's own verdict
  scores and Kaggle's zero-shot scores must agree on it.
* ``recovered`` — every accepted retry across the five retry runs. These are
  the verifier-satisfying recoveries (N1, 15% gold-match); the question is how
  many of the wrong ones the detector would have rejected.

The operating threshold is chosen on ``val_llm`` (smoke = train passages, held
out of training) by Youden's J, never on dev.

usage: uv run python scripts/eval_detector.py [--scores data/detector_out] [--force]
"""

from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import orjson

from build_detector_data import DEV_RUNS
from verikg.common.jsonl import read_rows
from verikg.common.schemas import Candidate, Verdict
from verikg.eval.pair_match import (
    DEFAULT_RESAMPLES,
    MATCHERS,
    RELATION_TYPES,
    _kept,
    bootstrap_indices,
    percentile,
    score_passage,
)
from verikg.ingest.biored import REFERENCE_FILE, SPLITS_FILE, ReferenceRelation

B0_RUN = "run_2026_09_21_dc7bbb"
TARGETED_RUN = "run_2026_09_21_46af21"
SEED = 13
_ROW = "{:<15} {:<9} {:<16} {:>4} {:>4} {:>22} {:>24}"


# --------------------------------------------------------------------------- #
# Pure helpers
# --------------------------------------------------------------------------- #
def auroc(scores: Sequence[float], labels: Sequence[bool]) -> float | None:
    """Mann-Whitney AUROC, ties counted half. None when one class is empty."""
    ranked = sorted(zip(scores, labels, strict=True), key=lambda pair: pair[0])
    n_pos = sum(labels)
    n_neg = len(labels) - n_pos
    if n_pos == 0 or n_neg == 0:
        return None
    rank_sum, i = 0.0, 0
    while i < len(ranked):
        j = i
        while j + 1 < len(ranked) and ranked[j + 1][0] == ranked[i][0]:
            j += 1
        rank_sum += sum(1 for k in range(i, j + 1) if ranked[k][1]) * ((i + j) / 2.0 + 1.0)
        i = j + 1
    return (rank_sum - n_pos * (n_pos + 1) / 2.0) / (n_pos * n_neg)


def youden_threshold(scores: Sequence[float], labels: Sequence[bool]) -> float:
    """The lowest threshold (``score >= t`` passes) that maximises TPR - FPR."""
    n_pos = sum(labels)
    n_neg = len(labels) - n_pos
    if n_pos == 0 or n_neg == 0:
        raise ValueError("Youden's J needs both classes")
    best_j, best_t = -2.0, 0.0
    for t in sorted(set(scores)):
        tp = sum(1 for s, y in zip(scores, labels, strict=True) if y and s >= t)
        fp = sum(1 for s, y in zip(scores, labels, strict=True) if not y and s >= t)
        j = tp / n_pos - fp / n_neg
        if j > best_j:
            best_j, best_t = j, t
    return best_t


def bootstrap_auroc(
    items: Sequence[tuple[str, float, float, bool]],
    draws: Sequence[Sequence[int]],
    passages: Sequence[str],
) -> dict[str, Any]:
    """AUROC of ``score`` and its paired gain over ``base``, resampling passages.

    ``items`` are ``(passage_id, score, base_score, label)``. ``draws`` index into
    ``passages``. Resamples with one class missing are skipped and counted.
    """
    by_passage: dict[str, list[tuple[float, float, bool]]] = defaultdict(list)
    for pid, s, b, y in items:
        by_passage[pid].append((s, b, y))
    values: list[float] = []
    gains: list[float] = []
    for draw in draws:
        rows = [row for i in draw for row in by_passage.get(passages[i], [])]
        labels = [y for _, _, y in rows]
        a = auroc([s for s, _, _ in rows], labels)
        a_base = auroc([base for _, base, _ in rows], labels)
        if a is not None and a_base is not None:
            values.append(a)
            gains.append(a - a_base)
    values.sort()
    gains.sort()
    labels = [y for *_, y in items]
    point = auroc([s for _, s, _, _ in items], labels)
    base = auroc([b for _, _, b, _ in items], labels)
    return {
        "n": len(items),
        "n_gold": sum(labels),
        "auroc": point,
        "ci": [percentile(values, 0.025), percentile(values, 0.975)] if values else None,
        "gain_over_zeroshot": None if point is None or base is None else point - base,
        "gain_ci": [percentile(gains, 0.025), percentile(gains, 0.975)] if gains else None,
        "valid_resamples": len(values),
    }


def _fmt(value: float | None, ci: list[float] | None, signed: bool = False) -> str:
    if value is None:
        return "n/a"
    body = f"{value:+.3f}" if signed else f"{value:.3f}"
    return f"{body} [{ci[0]:.3f},{ci[1]:.3f}]" if ci else body


def gold_labels(cand: Candidate, relations: list[ReferenceRelation]) -> tuple[bool, bool]:
    """``(exact, exact+rel)`` gold-correctness of one candidate, as the eval scores it."""
    if not relations:
        return False, False
    normalize, contains, _ = MATCHERS["exact"]
    pair = [(cand.subject.surface, cand.object.surface)]
    exact = score_passage(pair, relations, normalize, contains=contains).n_candidates_matched > 0
    rel = (
        score_passage(
            pair,
            relations,
            normalize,
            contains=contains,
            predicates=[cand.predicate.surface],
            relation_types=RELATION_TYPES,
        ).n_candidates_matched
        > 0
    )
    return exact, rel


# --------------------------------------------------------------------------- #
# I/O
# --------------------------------------------------------------------------- #
def _jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8") as fh:
        return [orjson.loads(line) for line in fh if line.strip()]


def _run(run_dir: Path) -> tuple[list[Candidate], list[Candidate]]:
    """(every candidate, the kept ones) of one run, by the eval's own kept rule."""
    cands = [
        c for c in read_rows(run_dir / "candidates.jsonl", table="candidates") if isinstance(c, Candidate)
    ]
    kept, _ = _kept(run_dir, cands)
    return cands, kept


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--scores", type=Path, default=Path("data/detector_out"))
    parser.add_argument("--data", type=Path, default=Path("data/biored"))
    parser.add_argument("--runs", type=Path, default=Path("runs"))
    parser.add_argument("--out", type=Path, default=Path("runs/detector_eval.json"))
    parser.add_argument("--force", action="store_true", help="Overwrite an existing report.")
    args = parser.parse_args()
    if args.out.exists() and not args.force:
        sys.exit(f"{args.out} exists; pass --force to overwrite")

    report_in = orjson.loads((args.scores / "report.json").read_bytes())
    dev_scores = {r["cand_id"]: r for r in _jsonl(args.scores / "dev_pairs_scores.jsonl")}
    val_llm = _jsonl(args.scores / "val_llm_scores.jsonl")
    selected = {f: f"{f}_s{v['seed']}" for f, v in report_in["selected"].items() if v["seed"] >= 0}
    models = {"zeroshot": "zeroshot"} | selected
    seed_columns = sorted(k for k in next(iter(dev_scores.values())) if k not in ("cand_id", "run_id"))

    dev_ids = sorted(orjson.loads((args.data / SPLITS_FILE).read_bytes())["dev"])
    gold: dict[str, list[ReferenceRelation]] = defaultdict(list)
    with (args.data / REFERENCE_FILE).open("r", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                rel = ReferenceRelation.model_validate(orjson.loads(line))
                gold[rel.passage_id].append(rel)

    # Populations: lists of candidates.
    populations: dict[str, list[Candidate]] = {}
    b0, _ = _run(args.runs / B0_RUN)
    populations["b0_attempt0"] = [c for c in b0 if c.attempt_index == 0]

    _, t_kept = _run(args.runs / TARGETED_RUN)
    verdict_score: dict[str, float] = {}
    for v in read_rows(args.runs / TARGETED_RUN / "verdicts.jsonl", table="verdicts"):
        if isinstance(v, Verdict) and "detect.nli" in v.verifier_id and v.score is not None:
            verdict_score[v.cand_id] = v.score
    populations["kept_targeted"] = [c for c in t_kept if c.cand_id in verdict_score]

    # Kept retries = each chain's accepted successor (attempt 0 passes are the rest).
    populations["recovered"] = [
        c
        for run_id in DEV_RUNS
        if run_id != B0_RUN
        for c in _run(args.runs / run_id)[1]
        if c.attempt_index > 0
    ]

    missing = [c.cand_id for pop in populations.values() for c in pop if c.cand_id not in dev_scores]
    if missing:
        sys.exit(f"{len(missing)} candidates have no Kaggle score (first: {missing[0]}) — stale scores?")

    # Cross-check: Kaggle's zero-shot = the pipeline's own NLI verdict score.
    kept = populations["kept_targeted"]
    diffs = [abs(dev_scores[c.cand_id]["zeroshot"] - verdict_score[c.cand_id]) for c in kept]
    labels_exact = [gold_labels(c, gold[c.passage_id])[0] for c in kept]
    verdict_auroc = auroc([verdict_score[c.cand_id] for c in kept], labels_exact)
    cross_check = {
        "n": len(kept),
        "max_abs_diff_zeroshot_vs_verdict": max(diffs) if diffs else None,
        "verdict_auroc_exact": verdict_auroc,
    }

    # Thresholds from val_llm only.
    val_labels = [bool(r["gold"]) for r in val_llm]
    thresholds = {m: youden_threshold([r[col] for r in val_llm], val_labels) for m, col in models.items()}
    val_auroc = {m: auroc([r[col] for r in val_llm], val_labels) for m, col in models.items()}

    draws = bootstrap_indices(len(dev_ids), DEFAULT_RESAMPLES, SEED)
    out: dict[str, Any] = {
        "metric": "detector_eval.v1",
        "split": "dev",
        "scores_from": str(args.scores),
        "kaggle_selected": report_in["selected"],
        "env": report_in.get("env"),
        "bootstrap": {"resamples": DEFAULT_RESAMPLES, "seed": SEED, "unit": "passage", "shared_draws": True},
        "threshold_rule": "Youden's J on val_llm (smoke = train passages held out of training)",
        "thresholds": thresholds,
        "val_llm_auroc": val_auroc,
        "cross_check_kept_targeted": cross_check,
        "populations": {},
        "seed_spread": {},
        "note": "Dev gold is joined here only. Thresholds are never tuned on dev.",
    }

    print(
        f"cross-check on {TARGETED_RUN} kept (n={len(kept)}): verdict AUROC {verdict_auroc:.4f}, "
        f"max |kaggle zero-shot - verdict| {cross_check['max_abs_diff_zeroshot_vs_verdict']:.2e}"
    )
    head = ("population", "match", "model", "n", "gold", "AUROC [95% CI]", "gain [95% CI]")
    print("\n" + _ROW.format(*head))
    for name, pop in populations.items():
        labels = {c.cand_id: gold_labels(c, gold[c.passage_id]) for c in pop}
        block: dict[str, Any] = {}
        for match_name, idx in (("exact", 0), ("exact+rel", 1)):
            per_model: dict[str, Any] = {}
            for model, col in models.items():
                items = [
                    (
                        c.passage_id,
                        float(dev_scores[c.cand_id][col]),
                        float(dev_scores[c.cand_id]["zeroshot"]),
                        labels[c.cand_id][idx],
                    )
                    for c in pop
                ]
                res = bootstrap_auroc(items, draws, dev_ids)
                t = thresholds[model]
                passed = [it for it in items if it[1] >= t]
                res["at_threshold"] = {
                    "threshold": t,
                    "n_pass": len(passed),
                    "n_gold_pass": sum(it[3] for it in passed),
                    "n_nongold_rejected": sum(1 for it in items if it[1] < t and not it[3]),
                    "n_gold_rejected": sum(1 for it in items if it[1] < t and it[3]),
                    "gold_rate_all": (sum(it[3] for it in items) / len(items)) if items else None,
                    "gold_rate_pass": (sum(it[3] for it in passed) / len(passed)) if passed else None,
                }
                per_model[model] = res
                gain = "" if model == "zeroshot" else _fmt(res["gain_over_zeroshot"], res["gain_ci"], True)
                print(
                    _ROW.format(
                        name, match_name, model, res["n"], res["n_gold"], _fmt(res["auroc"], res["ci"]), gain
                    )
                )
            block[match_name] = per_model
        out["populations"][name] = block
        # Every trained seed, not only the selected one, so selection luck is visible.
        out["seed_spread"][name] = {
            col: auroc([dev_scores[c.cand_id][col] for c in pop], [labels[c.cand_id][0] for c in pop])
            for col in seed_columns
        }

    print("\nthresholds (Youden on val_llm):", {m: round(t, 4) for m, t in thresholds.items()})
    for model in models:
        rec = out["populations"]["recovered"]["exact"][model]
        at = rec["at_threshold"]
        print(
            f"recovered, {model}: rejects {at['n_nongold_rejected']} non-gold "
            f"and {at['n_gold_rejected']} gold of {rec['n']}"
        )
    args.out.write_bytes(orjson.dumps(out, option=orjson.OPT_INDENT_2))
    print(f"\nwrote {args.out}")


if __name__ == "__main__":
    main()
