"""score_combined.py — how far do the offline fixes go when stacked on one run?

Post-hoc, dev-only analysis. It makes no LLM call and no NLI call: every step
re-reads a finished run (candidates, verdicts, trajectories) and the response
cache, like ``score_policy.py`` and ``score_relmap.py``.

**Ladder.** Each step adds one rule to the one before. The order is fixed here,
not searched.

0. ``no_retry``: first-try passes only (``score_policy.first_try_passes``).
1. ``accept_all``: the run's real output, first-try passes plus each chain's
   accepted retry.
2. ``-generic``: drop an accepted retry whose predicate was changed to
   ``associated_with``, the one relation the constraint file allows between all
   entity types. A retry whose root already said ``associated_with`` stays.
3. ``-type_drop``: drop an accepted retry that blanks an entity type its root
   had (the offline twin of ``retry.forbid_type_drop``; a no-op on guarded runs).
4. ``+agreement``: keep a remaining retry only if its entity pair occurs in a
   random-arm sample of the passage (``score_agreement.agrees``); a retry on a
   passage with no other sample is dropped.
5. ``+relmap``: a first-try root rejected as ``RELATION_UNKNOWN`` whose predicate
   the fixed map (``score_relmap.mapped_graph``) turns into a passing triple
   joins the graph in mapped form. The map runs before the retry, so a chain
   whose root it rescues gives no retry.

Steps 2 and 3 judge a retry against its chain's root, so they apply only to
candidate chains; a passage chain (format repair) has no root triple and keeps
its retry. No rule reads gold.

**Scores.** Exact pair precision, recall and F1 per step, and the F1 of the
last step minus ``accept_all`` and minus ``no_retry``, each with a percentile
passage bootstrap over shared draws.

usage: uv run python scripts/score_combined.py --label oss20b_dev \\
           runs/<targeted> runs/<random> [--data data/biored] [--force]
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import orjson

from score_agreement import CACHE_ROOT, Pair, _load_run, agrees, random_samples
from score_edits import edit_kinds
from score_policy import compare, first_try_passes
from score_relmap import _scores, _verdicts, mapped_graph
from verikg.common.schemas import Candidate, Verdict
from verikg.eval.pair_match import DEFAULT_RESAMPLES, _kept, bootstrap_indices
from verikg.ingest.biored import REFERENCE_FILE, SPLITS_FILE, ReferenceRelation
from verikg.verify.shacl import ShaclVerifier

STEPS = ("no_retry", "accept_all", "-generic", "-type_drop", "+agreement", "+relmap")


def repairs_with_roots(
    cands: Sequence[Candidate], chains: Sequence[dict[str, Any]]
) -> list[tuple[Candidate, Candidate | None]]:
    """Each chain's accepted retry once, with the chain's root (None for passage chains)."""
    by_id = {c.cand_id: c for c in cands}
    out: list[tuple[Candidate, Candidate | None]] = []
    seen: set[str] = set()
    for ch in chains:
        acc = ch.get("accepted_cand_id")
        if not acc or acc in seen or acc not in by_id:
            continue
        seen.add(acc)
        root = by_id.get(ch.get("root_cand_id") or "") if ch.get("kind", "candidate") == "candidate" else None
        out.append((by_id[acc], root))
    return out


def ladder(
    cands: Sequence[Candidate],
    chains: Sequence[dict[str, Any]],
    samples: Mapping[str, dict[str, set[Pair]]],
    rescued: Mapping[str, Candidate],
) -> tuple[dict[str, list[Candidate]], Counter[str]]:
    """The graph after each step, and how many retries each step removed.

    ``rescued`` maps a root cand_id to its mapped, passing form (step 5).
    """
    base = first_try_passes(cands, chains)
    repairs = repairs_with_roots(cands, chains)
    removed: Counter[str] = Counter(accepted=len(repairs))

    def keep(rule: str, pairs: list[tuple[Candidate, Candidate | None]]) -> list[tuple[Candidate, Any]]:
        kept = []
        for rep, root in pairs:
            kinds = edit_kinds(rep, root) if root is not None else None
            if rule == "-generic":
                drop = bool(kinds and kinds["to_generic"])
            elif rule == "-type_drop":
                drop = bool(kinds and kinds["type_dropped"])
            elif rule == "+agreement":
                drop = not agrees(rep, samples.get(rep.passage_id, {}))
            else:  # +relmap
                drop = root is not None and root.cand_id in rescued
            if drop:
                removed[rule] += 1
            else:
                kept.append((rep, root))
        return kept

    graphs: dict[str, list[Candidate]] = {
        "no_retry": base,
        "accept_all": [*base, *(r for r, _ in repairs)],
    }
    current = repairs
    for rule in STEPS[2:]:
        current = keep(rule, current)
        extra = list(rescued.values()) if rule == "+relmap" else []
        graphs[rule] = [*base, *extra, *(r for r, _ in current)]
    removed["rescued_by_map"] = len(rescued)
    return graphs, removed


def _rescued(
    run: Path, cfg: Mapping[str, Any], cands: Sequence[Candidate], roots: set[str]
) -> dict[str, Any]:
    """Root cand_id -> mapped passing triple, via score_relmap's map and SHACL re-judge."""
    verifier = ShaclVerifier(constraints_path=cfg["verify"]["constraints"])
    first = [c for c in cands if c.retry_of is None]
    verdicts: dict[str, dict[str, Verdict]] = _verdicts(run)
    _, added, _, _ = mapped_graph(first, roots, verdicts, verifier)
    return {c.cand_id: c for c in added}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("targeted", type=Path)
    parser.add_argument("random", type=Path, help="Random-arm run of the same extractor (agreement samples).")
    parser.add_argument("--label", required=True)
    parser.add_argument("--data", type=Path, default=Path("data/biored"))
    parser.add_argument("--cache", type=Path, default=CACHE_ROOT)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    out_path = Path("runs") / f"combined_{args.label}.json"
    if out_path.exists() and not args.force:
        sys.exit(f"{out_path} exists; pass --force to overwrite")

    cfg, cands, chains = _load_run(args.targeted)
    rcfg, _, rchains = _load_run(args.random)
    arms = (cfg.get("retry", {}).get("arm"), rcfg.get("retry", {}).get("arm"))
    if arms != ("targeted", "random"):
        sys.exit(f"ERROR: need a targeted run then a random run, got {arms}")
    if {cfg["run"]["split"], rcfg["run"]["split"]} != {"dev"}:
        sys.exit("ERROR: dev runs only (test touches are used)")

    samples = random_samples(rchains, args.cache)
    roots = {ch["root_cand_id"] for ch in chains if ch.get("root_cand_id")}
    graphs, removed = ladder(cands, chains, samples, _rescued(args.targeted, cfg, cands, roots))
    kept, _ = _kept(args.targeted, list(cands))
    if {c.cand_id for c in kept} != {c.cand_id for c in graphs["accept_all"]}:
        sys.exit("ERROR: accept_all graph differs from the run's kept set")

    split_ids = orjson.loads((args.data / SPLITS_FILE).read_bytes())["dev"]
    gold: dict[str, list[ReferenceRelation]] = defaultdict(list)
    with (args.data / REFERENCE_FILE).open("r", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                rel = ReferenceRelation.model_validate(orjson.loads(line))
                gold[rel.passage_id].append(rel)
    passages = sorted(set(split_ids) | {c.passage_id for c in cands})
    draws = bootstrap_indices(len(passages), DEFAULT_RESAMPLES, int(cfg["run"]["seed"]))
    scores = {s: _scores(graphs[s], passages, gold, relation_aware=False) for s in STEPS}
    vs_all = compare(scores, "accept_all", draws)
    vs_none = compare({"no_retry": scores["no_retry"], "+relmap": scores["+relmap"]}, "no_retry", draws)

    report: dict[str, Any] = {
        "metric": "combined.v1",
        "label": args.label,
        "derived_from": [args.targeted.name, args.random.name],
        "forbid_type_drop": bool(cfg.get("retry", {}).get("forbid_type_drop", False)),
        "split": "dev",
        "post_hoc": True,
        "note": "Cumulative ladder, order fixed in the module docstring. Exact pair matcher.",
        "removed": dict(removed),
        "n_triples": {s: len(graphs[s]) for s in STEPS},
        "steps": vs_all,
        "full_vs_no_retry": vs_none["+relmap"]["f1_diff_vs_no_retry"],
    }
    print(f"{args.label}: removed {dict(removed)}")
    for s in STEPS:
        b = vs_all[s]
        d = b.get("f1_diff_vs_accept_all")
        diff = (
            f"  vs all {d['value'] * 100:+.1f} [{d['ci_low'] * 100:+.1f}, {d['ci_high'] * 100:+.1f}]"
            if d
            else ""
        )
        print(
            f"  {s:<11} n={len(graphs[s]):<4} P {b['pair_precision'] * 100:5.1f} "
            f"R {b['relation_recall'] * 100:5.1f} F1 {b['f1'] * 100:5.1f}{diff}"
        )
    d = report["full_vs_no_retry"]
    print(f"  full vs no_retry {d['value'] * 100:+.1f} [{d['ci_low'] * 100:+.1f}, {d['ci_high'] * 100:+.1f}]")
    out_path.write_bytes(orjson.dumps(report, option=orjson.OPT_INDENT_2))
    print(f"wrote {out_path}")


if __name__ == "__main__":
    main()
