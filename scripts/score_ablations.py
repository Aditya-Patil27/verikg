"""score_ablations.py — derive A0/A1/A2/A3 from one judged run, without API calls.

The ablation ladder below the retry loop costs nothing to measure. A run with both
judges enabled already records, for every attempt-0 candidate, what the detector said
and what the verifier said. Switching each judge on or off in that record reproduces
exactly what the cheaper system would have output:

    A0  neither judge   every attempt-0 candidate          (identical to B0)
    A1  detector only   marginal contribution of detection
    A2  verifier only   marginal contribution of verification
    A3  both, no retry  the combination without the loop

Only A4 and its controls need the model again, because their retries are new calls.

Every arm is scored with the same matchers and the same bootstrap resamples as
``verikg eval``, and all four share one set of passage draws so the differences
between them are paired. Gold is read through ``verikg.eval`` only (ADR-007).

usage: uv run python scripts/score_ablations.py runs/<dev run with detect + verify>
"""

from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

import orjson

from verikg.common.jsonl import read_rows
from verikg.common.schemas import Candidate, Verdict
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

DETECT_PREFIX = "detect."
VERIFY_PREFIX = "verify."

#: (label, applies the detector, applies the verifier). Order is the ladder's order.
ARMS: tuple[tuple[str, bool, bool], ...] = (
    ("A0", False, False),
    ("A1", True, False),
    ("A2", False, True),
    ("A3", True, True),
)
ARM_NOTE = {
    "A0": "extraction only (= B0)",
    "A1": "+ hallucination detection",
    "A2": "+ schema verification",
    "A3": "+ both, no retry",
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--data", type=Path, default=Path("data/biored"))
    parser.add_argument("--force", action="store_true", help="Overwrite an existing ablations.json.")
    args = parser.parse_args()
    run, data = args.run_dir, args.data

    record = orjson.loads((run / "config.json").read_bytes())
    cfg = record["config"]
    split = cfg["run"]["split"]
    if not (cfg["detect"]["enabled"] and cfg["verify"]["enabled"]):
        sys.exit(
            f"{run}: needs a run with BOTH judges enabled; this one has "
            f"detect={cfg['detect']['enabled']} verify={cfg['verify']['enabled']}"
        )

    out_path = run / "ablations.json"
    if out_path.exists() and not args.force:
        sys.exit(f"{out_path} exists; pass --force to overwrite")

    # ---- what each judge said about every first try ----------------------- #
    cands = [c for c in read_rows(run / "candidates.jsonl", table="candidates") if isinstance(c, Candidate)]
    first = {c.cand_id: c for c in cands if c.attempt_index == 0}
    detect_fail: set[str] = set()
    verify_fail: set[str] = set()
    for v in read_rows(run / "verdicts.jsonl", table="verdicts"):
        assert isinstance(v, Verdict)
        if v.cand_id not in first or v.decision == "pass":
            continue
        if v.verifier_id.startswith(DETECT_PREFIX):
            detect_fail.add(v.cand_id)
        elif v.verifier_id.startswith(VERIFY_PREFIX):
            verify_fail.add(v.cand_id)

    # A3 is the run's own attempt-0 output, so results.json is a free cross-check
    # that this reconstruction reproduces what the pipeline actually kept.
    results = orjson.loads((run / "results.json").read_bytes())
    expected = results.get("n_accepted_attempt0")
    rebuilt = len([c for cid, c in first.items() if cid not in detect_fail and cid not in verify_fail])
    if expected is not None and rebuilt != expected:
        sys.exit(f"rebuilt A3 as {rebuilt} kept, results.json says {expected} — reconstruction is wrong")

    # ---- gold ------------------------------------------------------------- #
    passage_ids = sorted(orjson.loads((data / SPLITS_FILE).read_bytes())[split])
    relations: dict[str, list[ReferenceRelation]] = defaultdict(list)
    with (data / REFERENCE_FILE).open("r", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                rel = ReferenceRelation.model_validate(orjson.loads(line))
                relations[rel.passage_id].append(rel)

    seed = int(cfg["run"]["seed"])
    resamples = int((cfg.get("eval") or {}).get("bootstrap_resamples", DEFAULT_RESAMPLES))
    # One set of draws for every arm: the arms differ only by which triples they
    # keep, so paired draws are what makes "A3 minus A1" a meaningful difference.
    draws = bootstrap_indices(len(passage_ids), resamples, seed)

    def score(kept: list[Candidate], relation_aware: bool) -> dict[str, Any]:
        pairs: dict[str, list[tuple[str, str]]] = defaultdict(list)
        preds: dict[str, list[str]] = defaultdict(list)
        for c in kept:
            pairs[c.passage_id].append((c.subject.surface, c.object.surface))
            preds[c.passage_id].append(c.predicate.surface)
        normalize, contains, _ = MATCHERS["exact"]
        types = RELATION_TYPES if relation_aware else None
        scores = [
            score_passage(
                pairs[p],
                relations[p],
                normalize,
                contains=contains,
                predicates=preds[p] if types else None,
                relation_types=types,
            )
            for p in passage_ids
        ]
        point, cis = metrics(scores), bootstrap_cis(scores, draws)
        out: dict[str, Any] = {}
        for name in ("pair_precision", "relation_recall", "f1"):
            lo, hi, n = cis.get(name, (None, None, 0))
            out[name] = {"value": point.get(name), "ci_low": lo, "ci_high": hi, "valid_resamples": n}
        return out

    report: dict[str, Any] = {
        "metric": "entity_pair_match.v3",
        "derived_from": run.name,
        "split": split,
        "n_passages": len(passage_ids),
        "prompt": cfg["extract"]["prompt"],
        "detect_threshold": cfg["detect"]["threshold"],
        "bootstrap": {"resamples": resamples, "seed": seed, "shared_draws": True},
        "note": "Derived offline from one judged run's attempt-0 verdicts; no API calls.",
        "arms": {},
    }

    print(
        f"{run.name}: {len(first)} attempt-0 candidates "
        f"({len(detect_fail)} detector fails, {len(verify_fail)} verifier fails)"
    )
    print(
        f"prompt {cfg['extract']['prompt']}, detector threshold {cfg['detect']['threshold']}, split {split}\n"
    )
    print(f"{'arm':<4} {'kept':>5}   {'exact P':>18} {'exact R':>18} {'exact F1':>18}   {'+rel F1':>18}")

    for label, use_detect, use_verify in ARMS:
        kept = [
            c
            for cid, c in first.items()
            if not (use_detect and cid in detect_fail) and not (use_verify and cid in verify_fail)
        ]
        ex, ex_rel = score(kept, False), score(kept, True)
        report["arms"][label] = {
            "note": ARM_NOTE[label],
            "detector": use_detect,
            "verifier": use_verify,
            "kept": len(kept),
            "exact": ex,
            "exact+rel": ex_rel,
        }

        def show(block: dict[str, Any], key: str) -> str:
            m = block[key]
            if m["value"] is None:
                return f"{'—':>18}"
            return f"{m['value'] * 100:5.1f}% [{m['ci_low'] * 100:4.1f},{m['ci_high'] * 100:5.1f}]"

        print(
            f"{label:<4} {len(kept):>5}   {show(ex, 'pair_precision')} {show(ex, 'relation_recall')} "
            f"{show(ex, 'f1')}   {show(ex_rel, 'f1')}"
        )

    out_path.write_bytes(orjson.dumps(report, option=orjson.OPT_INDENT_2))
    print(f"\nwrote {out_path}")
    print(
        "A0 is the no-judge floor; A3 is this run's own attempt-0 output, cross-checked "
        f"against results.json ({rebuilt} kept)."
    )
    if cfg["detect"]["threshold"] == 0:
        print(
            "NOTE: threshold 0.0 means the detector never fails a triple on NO_SPAN_SUPPORT, "
            "so A1 differs from A0 only by hard span failures, and A3 by the verifier alone."
        )


if __name__ == "__main__":
    main()
