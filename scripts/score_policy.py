"""score_policy.py — which rule for accepting a repair gives the best graph?

Post-hoc, dev-only analysis (revision as a policy). It makes no LLM call: the
agreement samples are read back from the response cache, as in
``score_agreement.py``.

**Policies.** Each turns one judged run into the graph it would output.

* ``no_retry``: first-try passes only. Every repair is discarded; this is the
  graph the run had before its retry loop.
* ``accept_all``: first-try passes plus each chain's accepted retry. This is
  the run's real output (``pair_match._kept``), checked against
  ``results.json``.
* ``accept_on_agreement``: first-try passes plus only those accepted retries
  whose entity pair occurs in at least one random-arm sample of the passage
  (``score_agreement.agrees``). A retry on a passage with no other sample is
  discarded. The rule never reads gold.

**Scores.** Exact pair precision, recall and F1 (``verikg.eval.pair_match``) of
each graph, and each policy's F1 minus ``accept_all`` F1 with a percentile
passage bootstrap over shared draws.

usage: uv run python scripts/score_policy.py --label oss20b_dev \\
           runs/<targeted> runs/<random> [runs/<placebo>] [--data data/biored] [--force]
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import orjson

from score_agreement import CACHE_ROOT, Pair, _load_run, agrees, random_samples, recovered
from score_relmap import _scores
from verikg.common.schemas import Candidate
from verikg.eval.pair_match import (
    CONFIDENCE,
    DEFAULT_RESAMPLES,
    PassageScore,
    _kept,
    bootstrap_indices,
    metrics,
    percentile,
)
from verikg.ingest.biored import REFERENCE_FILE, SPLITS_FILE, ReferenceRelation

POLICIES = ("no_retry", "accept_all", "accept_on_agreement")


def first_try_passes(cands: Sequence[Candidate], chains: Sequence[dict[str, Any]]) -> list[Candidate]:
    """First tries that never became a chain's root (same rule as ``pair_match._kept``)."""
    roots = {ch["root_cand_id"] for ch in chains if ch.get("root_cand_id")}
    return [c for c in cands if c.retry_of is None and c.cand_id not in roots]


def policy_graphs(
    cands: Sequence[Candidate],
    chains: Sequence[dict[str, Any]],
    samples: Mapping[str, dict[str, set[Pair]]],
) -> tuple[dict[str, list[Candidate]], Counter[str]]:
    """The graph each policy outputs, and how the accepted retries were sorted."""
    base = first_try_passes(cands, chains)
    repairs = recovered(cands, chains)
    sorted_: Counter[str] = Counter(recovered=len(repairs))
    kept: list[Candidate] = []
    for c in repairs:
        a = agrees(c, samples.get(c.passage_id, {}))
        key = "no_sample" if a is None else ("agree" if a else "disagree")
        sorted_[key] += 1
        if a:
            kept.append(c)
    graphs = {
        "no_retry": base,
        "accept_all": [*base, *repairs],
        "accept_on_agreement": [*base, *kept],
    }
    return graphs, sorted_


def compare(
    scores: Mapping[str, Sequence[PassageScore]], ref: str, draws: Sequence[Sequence[int]]
) -> dict[str, Any]:
    """Point metrics per policy, and F1 minus the reference policy's F1 with a shared-draw CI."""
    alpha = (1 - CONFIDENCE) / 2
    point = {name: metrics(s) for name, s in scores.items()}
    out: dict[str, Any] = {}
    for name, s in scores.items():
        block: dict[str, Any] = dict(point[name])
        if name != ref:
            diffs: list[float] = []
            for draw in draws:
                fa = metrics([s[i] for i in draw])["f1"]
                fr = metrics([scores[ref][i] for i in draw])["f1"]
                if fa is not None and fr is not None:
                    diffs.append(fa - fr)
            diffs.sort()
            f, fr0 = point[name]["f1"], point[ref]["f1"]
            block["f1_diff_vs_" + ref] = {
                "value": None if f is None or fr0 is None else f - fr0,
                "ci_low": percentile(diffs, alpha) if diffs else None,
                "ci_high": percentile(diffs, 1 - alpha) if diffs else None,
            }
        out[name] = block
    return out


def _fmt(block: dict[str, Any]) -> str:
    d = block.get("f1_diff_vs_accept_all")
    diff = ""
    if d and d["value"] is not None:
        diff = f" ({d['value'] * 100:+.1f} [{d['ci_low'] * 100:+.1f}, {d['ci_high'] * 100:+.1f}])"
    return (
        f"P {block['pair_precision'] * 100:5.1f}  R {block['relation_recall'] * 100:5.1f}  "
        f"F1 {block['f1'] * 100:5.1f}{diff}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("runs", type=Path, nargs="+", help="Runs of one extractor; exactly one random arm.")
    parser.add_argument("--label", required=True)
    parser.add_argument("--data", type=Path, default=Path("data/biored"))
    parser.add_argument("--cache", type=Path, default=CACHE_ROOT)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    out_path = Path("runs") / f"policy_{args.label}.json"
    if out_path.exists() and not args.force:
        sys.exit(f"{out_path} exists; pass --force to overwrite")

    loaded = {run: _load_run(run) for run in args.runs}
    arms = {run: cfg.get("retry", {}).get("arm") for run, (cfg, _, _) in loaded.items()}
    random_runs = [r for r, a in arms.items() if a == "random"]
    if len(random_runs) != 1:
        sys.exit(f"ERROR: need exactly one random-arm run, got {arms}")
    splits = {cfg["run"]["split"] for cfg, _, _ in loaded.values()}
    if splits != {"dev"}:
        sys.exit(f"ERROR: dev runs only (test touches are used), got {splits}")
    seed = int(loaded[args.runs[0]][0]["run"]["seed"])
    samples = random_samples(loaded[random_runs[0]][2], args.cache)

    split_ids = orjson.loads((args.data / SPLITS_FILE).read_bytes())["dev"]
    gold: dict[str, list[ReferenceRelation]] = defaultdict(list)
    with (args.data / REFERENCE_FILE).open("r", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                rel = ReferenceRelation.model_validate(orjson.loads(line))
                gold[rel.passage_id].append(rel)
    passages = sorted(set(split_ids) | {c.passage_id for _, cands, _ in loaded.values() for c in cands})
    draws = bootstrap_indices(len(passages), DEFAULT_RESAMPLES, seed)

    report: dict[str, Any] = {
        "metric": "policy.v1",
        "label": args.label,
        "derived_from": [r.name for r in args.runs],
        "arms": {r.name: a for r, a in arms.items()},
        "split": "dev",
        "post_hoc": True,
        "note": (
            "Graphs: no_retry = first-try passes; accept_all = run output (first-try passes + each "
            "chain's accepted retry); accept_on_agreement = first-try passes + accepted retries whose "
            "exact entity pair occurs in a random-arm sample of the passage (own response excluded). "
            "Exact pair matcher. CIs: passage bootstrap, shared draws. See module docstring."
        ),
        "runs": {},
    }
    print(f"{args.label}: {sum(len(v) for v in samples.values())} random samples on {len(samples)} passages")
    for run, (_, cands, chains) in loaded.items():
        graphs, sorted_ = policy_graphs(cands, chains, samples)
        kept, _ = _kept(run, list(cands))  # cross-checks n_final_accepted in results.json
        if {c.cand_id for c in kept} != {c.cand_id for c in graphs["accept_all"]}:
            sys.exit(f"ERROR: {run.name}: accept_all graph differs from the run's kept set")
        scores = {name: _scores(graphs[name], passages, gold, relation_aware=False) for name in POLICIES}
        block = {
            "arm": arms[run],
            "repairs": dict(sorted_),
            "n_triples": {name: len(graphs[name]) for name in POLICIES},
            "policies": compare(scores, "accept_all", draws),
        }
        report["runs"][run.name] = block
        print(f"  {arms[run]:<9} repairs {dict(sorted_)}")
        for name in POLICIES:
            print(f"    {name:<20} n={len(graphs[name]):<4} {_fmt(block['policies'][name])}")
    out_path.write_bytes(orjson.dumps(report, option=orjson.OPT_INDENT_2))
    print(f"wrote {out_path}")


if __name__ == "__main__":
    main()
