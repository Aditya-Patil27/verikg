"""score_recall_ceiling.py — why gold relations are missed: linking or extraction.

For every gold relation in the split that the run's kept triples miss, look at
the entities the run DID extract in that passage and put the miss in one bin:

* ``both_extracted``: both entities appear in the passage's kept triples, just
  never together in one triple. A retry that re-links entities the run already
  has (a verification or coverage retry) could recover these.
* ``one_extracted``: only one of the two entities appears.
* ``neither_extracted``: neither entity appears.

Only the first bin is within reach of a retry; the other two need better
extraction. So each matcher splits recall three ways
(``current + headroom_retry + headroom_extraction = 1``):

* ``current``: the run's relation recall. Cross-checked against
  ``eval_pair_match.json`` when present.
* ``addressable`` = current + ``headroom_retry``: recall if every
  ``both_extracted`` miss were recovered. The most a retry could reach.
* ``headroom_extraction``: the share in ``one_extracted`` + ``neither_extracted``,
  reachable only by fixing extraction.

What "kept" means. It is the set the eval scores (``scored_set`` in
``eval_pair_match.json``). A run without judges (B0) outputs every row, which is
every attempt-0 candidate. A judged run outputs its attempt-0 passes plus each
chain's accepted retry, the same set as ``score_k_sweep.py`` at k=3. That one
set decides both which relations are missed and which entities were extracted,
so ``current`` is the recall the run reports and the bins describe the graph the
run actually outputs. Scoring all attempt-0 rows instead would count entities
from the few triples the judges rejected and would no longer match the run's
recall.

Entity matching is the eval's own (ADR-008). A term hits an entity when its
normalised surface equals a normalised mention of that entity; under
``contains`` it also hits when it holds a mention (>= 3 chars) as a whole-word
phrase. Every matcher in ``MATCHERS`` is reported: ``exact`` is the headline,
``contains`` the upper bound. Self-relations are left out, as in the eval.

Gold is read through ``verikg.eval`` / ``verikg.ingest`` only (ADR-007).

usage: uv run python scripts/score_recall_ceiling.py runs/<run_id> [--data data/biored]
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import orjson

from verikg.common.jsonl import read_rows
from verikg.common.schemas import Candidate
from verikg.eval.pair_match import _MIN_CONTAINED_MENTION, MATCHERS, _contains_phrase, score_passage
from verikg.ingest.biored import REFERENCE_FILE, SPLITS_FILE, ReferenceRelation

BINS = ("both_extracted", "one_extracted", "neither_extracted")


def _kept(run_dir: Path, cands: list[Candidate]) -> tuple[list[Candidate], str]:
    """The triples the run output, and which set that is (``"all"`` or ``"kept"``)."""
    traj_path = run_dir / "trajectories.jsonl"
    if not traj_path.is_file():
        return cands, "all"  # no judges: every row is output
    roots: set[str] = set()
    accepted: set[str] = set()
    with traj_path.open("r", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                chain = orjson.loads(line)
                if chain.get("root_cand_id"):
                    roots.add(chain["root_cand_id"])
                if chain.get("accepted_cand_id"):
                    accepted.add(chain["accepted_cand_id"])
    # Kept = first-try non-roots (attempt 0, or a re-asked malformed passage) + accepted retries
    kept = [c for c in cands if (c.retry_of is None and c.cand_id not in roots) or c.cand_id in accepted]
    return kept, "kept"


def _hits(term: str, mentions: set[str], contains: bool) -> bool:
    """Whether a normalised term hits an entity with these normalised mentions.

    Same rule as ``hits`` inside ``pair_match.score_passage``. Its contains helper
    and minimum length are imported, not copied, so the two cannot drift.
    """
    if not term:
        return False
    if term in mentions:
        return True
    return contains and any(len(m) >= _MIN_CONTAINED_MENTION and _contains_phrase(term, m) for m in mentions)


def _funnel(
    pairs: list[tuple[str, str]],
    relations: list[ReferenceRelation],
    matcher: str,
) -> Counter[str]:
    """Bin one passage's gold relations: matched, one of BINS, or self_relation."""
    normalize, contains, _ = MATCHERS[matcher]
    # Every entity surface the passage's kept triples mention, subject or object
    terms = {normalize(s) for pair in pairs for s in pair}
    out: Counter[str] = Counter()
    for rel in relations:
        if sorted(rel.entity1.ids) == sorted(rel.entity2.ids):
            out["self_relation"] += 1  # can never be a pair match; not in the eval's denominator
            continue
        if score_passage(pairs, [rel], normalize, contains=contains).n_relations_matched:
            out["matched"] += 1
            continue
        n_found = 0
        for entity in (rel.entity1, rel.entity2):
            mentions = {normalize(m) for m in entity.mentions} - {""}
            n_found += any(_hits(t, mentions, contains) for t in terms)
        out[BINS[2 - n_found]] += 1
    return out


def _share(num: int, den: int) -> float | None:
    return num / den if den else None


def _summarise(counts: Counter[str]) -> dict[str, Any]:
    """Turn one matcher's bin counts into the funnel and the three recall numbers."""
    matched = counts["matched"]
    missed = sum(counts[b] for b in BINS)
    n = matched + missed
    both = counts["both_extracted"]
    need_extraction = counts["one_extracted"] + counts["neither_extracted"]
    return {
        "n_relations": n,
        "n_self_relations_excluded": counts["self_relation"],
        "n_matched": matched,
        "n_missed": missed,
        "funnel": {b: {"n": counts[b], "share_of_missed": _share(counts[b], missed)} for b in BINS},
        "recall": {
            "current": _share(matched, n),
            "addressable": _share(matched + both, n),
            "headroom_retry": _share(both, n),
            "headroom_extraction": _share(need_extraction, n),
        },
        "extraction_to_retry_headroom": _share(need_extraction, both),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--data", type=Path, default=Path("data/biored"))
    parser.add_argument("--force", action="store_true", help="Overwrite an existing recall_ceiling.json.")
    args = parser.parse_args()
    run, data = args.run_dir, args.data

    record = orjson.loads((run / "config.json").read_bytes())
    cfg = record["config"]
    split = cfg["run"]["split"]
    retry = cfg.get("retry") or {}
    arm = retry.get("arm", "unknown") if retry.get("enabled") else "none"

    out_path = run / "recall_ceiling.json"
    if out_path.exists() and not args.force:
        sys.exit(f"{out_path} exists; pass --force to overwrite")

    # Kept candidates, as (subject, object) surfaces per passage
    cands = [c for c in read_rows(run / "candidates.jsonl", table="candidates") if isinstance(c, Candidate)]
    kept, scored_set = _kept(run, cands)
    pairs: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for c in kept:
        pairs[c.passage_id].append((c.subject.surface, c.object.surface))

    # Gold
    passage_ids = sorted(orjson.loads((data / SPLITS_FILE).read_bytes())[split])
    gold: dict[str, list[ReferenceRelation]] = defaultdict(list)
    with (data / REFERENCE_FILE).open("r", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                rel = ReferenceRelation.model_validate(orjson.loads(line))
                gold[rel.passage_id].append(rel)

    per_matcher: dict[str, Any] = {}
    for name in MATCHERS:
        counts: Counter[str] = Counter()
        for p in passage_ids:
            counts.update(_funnel(pairs[p], gold[p], name))
        per_matcher[name] = _summarise(counts)

    report: dict[str, Any] = {
        "metric": "recall_ceiling.v1",
        "derived_from": run.name,
        "split": split,
        "arm": arm,
        "scored_set": scored_set,
        "n_passages": len(passage_ids),
        "n_candidate_rows": len(cands),
        "n_kept": len(kept),
        "note": "Missed gold relations binned by how many of their two entities the kept triples "
        "mention. See module docstring. Gold is read through verikg.eval only (ADR-007).",
        "matchers": per_matcher,
    }

    # Print summary
    print(f"{run.name} ({arm}): recall ceiling, {len(kept)} {scored_set} triples of {len(cands)} rows")
    print(
        f"{'matcher':<9} {'gold':>5} {'matched':>7} {'missed':>6} {'both':>5} {'one':>5} {'neither':>7} "
        f"{'recall':>7} {'address':>7} {'extr/retry':>10}"
    )
    for name, block in per_matcher.items():
        f, r = block["funnel"], block["recall"]
        ratio = block["extraction_to_retry_headroom"]
        print(
            f"{name:<9} {block['n_relations']:>5} {block['n_matched']:>7} {block['n_missed']:>6} "
            f"{f['both_extracted']['n']:>5} {f['one_extracted']['n']:>5} {f['neither_extracted']['n']:>7} "
            f"{r['current'] * 100:6.1f}% {r['addressable'] * 100:6.1f}% "
            + (f"{ratio:9.1f}x" if ratio is not None else f"{'---':>10}")
        )

    # Cross-check matched/total against the run's own eval report
    eval_path = run / "eval_pair_match.json"
    if eval_path.is_file():
        reported = orjson.loads(eval_path.read_bytes()).get("matchers", {})
        for name, block in per_matcher.items():
            rr = reported.get(name, {}).get("relation_recall", {})
            got, want = (block["n_matched"], block["n_relations"]), (rr.get("matched"), rr.get("total"))
            if got != want:
                print(f"\nERROR: {name} matched/total {got} != eval_pair_match.json {want}", file=sys.stderr)
                sys.exit(1)
        print("\nCross-check: matched/total match eval_pair_match.json for every matcher")

    out_path.write_bytes(orjson.dumps(report, option=orjson.OPT_INDENT_2))
    print(f"\nwrote {out_path}")


if __name__ == "__main__":
    main()
