"""score_vsh.py — Verifier-Satisfying Hallucination (VSH) for one retry run.

One run is one arm. The sets compared:

* **First-try accepted**: an attempt-0 candidate that is not the root of any
  chain in ``trajectories.jsonl``, i.e. both judges passed it on the first try.
* **Recovered**: a chain's ``accepted_cand_id``, a retry candidate
  (attempt_index >= 1) that the retry controller accepted.
* **Passes both judges**: in ``verdicts.jsonl`` the candidate has a ``detect.*``
  verdict and a ``verify.*`` verdict, and every verdict on it is ``pass``.

**VSH** is a recovered triple that passes both judges but does NOT match gold.
VSH rate = n_vsh / n_recovered. Gold match uses the ``exact`` pair matcher of
``verikg.eval.pair_match`` (subject and object hit the two entities of a BioRED
relation in the same passage, either order). ``exact+rel`` also requires the
predicate to map to that relation's BioRED type, so it gives a stricter VSH.

**Blank-type recovery**: a recovered triple whose subject or object type is null
or empty. SHACL skips the type checks for a null side (``verify/shacl.py``), so
a blank type is a way past ENTITY_TYPE_INVALID, DOMAIN_VIOLATION and
RANGE_VIOLATION. Counted separately, with how many of them blanked a side whose
type the chain's root had (``n_type_dropped``) and how many still match gold.
The same blank-type rate is given for first-try accepted triples as a baseline.

The gold-match rate of recoveries is compared with that of first-try accepted
triples under both matchers; ``gap`` = first-try minus recovered.

CIs: percentile bootstrap over PASSAGES (triples in one abstract are correlated;
the same unit as ``pair_match``), from ``bootstrap_indices`` with the run seed and
``eval.bootstrap_resamples``. One set of draws is shared by every rate, so the
gap is paired. A resample with a zero denominator is skipped.

Gold is read through ``verikg.eval`` / ``verikg.ingest`` only (ADR-007).

usage: uv run python scripts/score_vsh.py runs/<run_id> [--data data/biored] [--force]
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import orjson

from verikg.common.jsonl import read_rows
from verikg.common.schemas import Candidate, Term, Verdict
from verikg.eval.pair_match import (
    CONFIDENCE,
    DEFAULT_RESAMPLES,
    MATCHERS,
    RELATION_TYPES,
    bootstrap_indices,
    percentile,
    score_passage,
)
from verikg.ingest.biored import REFERENCE_FILE, SPLITS_FILE, ReferenceRelation

#: Verifier-id prefixes that must each pass for "passes both judges".
JUDGES = frozenset({"detect", "verify"})

Stat = Callable[[Counter[str]], float | None]


def _matches_gold(cand: Candidate, relations: list[ReferenceRelation], relation_aware: bool = False) -> bool:
    """Exact pair match against any gold relation; ``relation_aware`` is ``exact+rel``."""
    if not relations:
        return False
    normalize, contains, _ = MATCHERS["exact"]
    result = score_passage(
        [(cand.subject.surface, cand.object.surface)],
        relations,
        normalize,
        contains=contains,
        predicates=[cand.predicate.surface] if relation_aware else None,
        relation_types=RELATION_TYPES if relation_aware else None,
    )
    return result.n_candidates_matched > 0


def _is_blank(term: Term) -> bool:
    return not (term.type or "").strip()


def _blank_type(cand: Candidate) -> bool:
    """Subject or object type is null or empty."""
    return _is_blank(cand.subject) or _is_blank(cand.object)


def _type_dropped(cand: Candidate, root: Candidate | None) -> bool:
    """The recovery has a blank type on a side where the chain's root had one."""
    if root is None:
        return False
    return (_is_blank(cand.subject) and not _is_blank(root.subject)) or (
        _is_blank(cand.object) and not _is_blank(root.object)
    )


def _passes_both(verdicts: Sequence[Verdict]) -> bool:
    """Both judges gave a verdict and every verdict is ``pass``."""
    judges = {v.verifier_id.split(".", 1)[0] for v in verdicts}
    return judges >= JUDGES and all(v.decision == "pass" for v in verdicts)


def _load_trajectories(run_dir: Path) -> list[dict[str, Any]]:
    path = run_dir / "trajectories.jsonl"
    with path.open("r", encoding="utf-8") as fh:
        return [orjson.loads(line) for line in fh if line.strip()]


def _format_repair_accepted(cands: list[Candidate], chains: list[dict[str, Any]]) -> int:
    """Accepted triples that came from a format repair, not from a retry.

    When the first answer is malformed, a ``passage`` chain re-asks for the whole
    passage; its triples carry ``attempt_index`` 1 but no step names them. They
    were never rejected, so they are not recoveries. ``results.json`` counts
    them in ``n_recovered`` (every accepted triple with ``attempt_index > 0``),
    so the cross-check needs this number to explain the difference.
    """
    repaired = {ch["passage_id"] for ch in chains if ch.get("kind") == "passage"}
    roots = {ch["root_cand_id"] for ch in chains if ch.get("root_cand_id")}
    stepped = {s["cand_id"] for ch in chains for s in ch.get("steps", []) if s.get("cand_id")}
    return sum(
        c.passage_id in repaired and c.attempt_index == 1 and c.cand_id not in roots | stepped for c in cands
    )


def _tally(
    cands: list[Candidate],
    chains: list[dict[str, Any]],
    verdicts: dict[str, list[Verdict]],
    gold: dict[str, list[ReferenceRelation]],
) -> tuple[dict[str, Counter[str]], list[dict[str, Any]]]:
    """Per-passage counts, and one row per recovered triple."""
    by_id = {c.cand_id: c for c in cands}
    roots = {ch["root_cand_id"] for ch in chains if ch.get("root_cand_id")}
    counts: dict[str, Counter[str]] = defaultdict(Counter)

    # First-try accepted: attempt-0 rows that never needed a chain
    for c in cands:
        if c.attempt_index != 0 or c.cand_id in roots:
            continue
        rels = gold.get(c.passage_id, [])
        n = counts[c.passage_id]
        n["first_try"] += 1
        n["first_try_gold_exact"] += _matches_gold(c, rels)
        n["first_try_gold_rel"] += _matches_gold(c, rels, relation_aware=True)
        n["first_try_blank"] += _blank_type(c)

    # Recovered: each chain's accepted retry, once
    recoveries: list[dict[str, Any]] = []
    seen: set[str] = set()
    for ch in chains:
        acc_id = ch.get("accepted_cand_id")
        if not acc_id or acc_id in seen or acc_id not in by_id:
            continue
        seen.add(acc_id)
        c = by_id[acc_id]
        root = by_id.get(ch.get("root_cand_id") or "")
        rels = gold.get(c.passage_id, [])
        exact = _matches_gold(c, rels)
        rel = _matches_gold(c, rels, relation_aware=True)
        both = _passes_both(verdicts.get(acc_id, []))
        blank = _blank_type(c)
        dropped = blank and _type_dropped(c, root)

        n = counts[c.passage_id]
        n["recovered"] += 1
        n["recovered_both_pass"] += both
        n["recovered_gold_exact"] += exact
        n["recovered_gold_rel"] += rel
        n["vsh_exact"] += both and not exact
        n["vsh_rel"] += both and not rel
        n["blank"] += blank
        n["blank_gold_exact"] += blank and exact
        n["blank_gold_rel"] += blank and rel
        n["blank_type_dropped"] += dropped
        recoveries.append(
            {
                "cand_id": acc_id,
                "passage_id": c.passage_id,
                "root_reason": ch.get("root_reason"),
                "attempt_index": c.attempt_index,
                "subject": {"surface": c.subject.surface, "type": c.subject.type},
                "predicate": c.predicate.surface,
                "object": {"surface": c.object.surface, "type": c.object.type},
                "passes_both_judges": both,
                "gold_exact": exact,
                "gold_exact_rel": rel,
                "blank_type": blank,
                "type_dropped": dropped,
            }
        )
    return counts, recoveries


def _ratio(num: str, den: str) -> Stat:
    return lambda c: c[num] / c[den] if c[den] else None


def _gap(first: Stat, recovered: Stat) -> Stat:
    """First-try rate minus recovered rate; None if either is undefined."""

    def stat(c: Counter[str]) -> float | None:
        a, b = first(c), recovered(c)
        return None if a is None or b is None else a - b

    return stat


#: Ratio stats -> (numerator, denominator) count keys, so the report shows "3/20".
FRACTIONS: dict[str, tuple[str, str]] = {
    "vsh_exact": ("vsh_exact", "recovered"),
    "vsh_rel": ("vsh_rel", "recovered"),
    "recovered_gold_exact": ("recovered_gold_exact", "recovered"),
    "recovered_gold_rel": ("recovered_gold_rel", "recovered"),
    "first_try_gold_exact": ("first_try_gold_exact", "first_try"),
    "first_try_gold_rel": ("first_try_gold_rel", "first_try"),
    "blank_recovered": ("blank", "recovered"),
    "blank_first_try": ("first_try_blank", "first_try"),
}

#: Every reported rate: name -> statistic over summed counts.
STATS: dict[str, Stat] = {name: _ratio(*keys) for name, keys in FRACTIONS.items()}
STATS["gap_exact"] = _gap(STATS["first_try_gold_exact"], STATS["recovered_gold_exact"])
STATS["gap_rel"] = _gap(STATS["first_try_gold_rel"], STATS["recovered_gold_rel"])


def _bootstrap(rows: Sequence[Counter[str]], draws: Sequence[Sequence[int]]) -> dict[str, dict[str, Any]]:
    """Point value and percentile CI for every stat in STATS, over shared passage draws."""
    total: Counter[str] = Counter()
    for r in rows:
        total.update(r)
    samples: dict[str, list[float]] = {name: [] for name in STATS}
    for draw in draws:
        drawn: Counter[str] = Counter()
        for i in draw:
            drawn.update(rows[i])
        for name, stat in STATS.items():
            value = stat(drawn)
            if value is not None:
                samples[name].append(value)

    alpha = (1 - CONFIDENCE) / 2
    out: dict[str, dict[str, Any]] = {}
    for name, stat in STATS.items():
        values = sorted(samples[name])
        block: dict[str, Any] = {
            "value": stat(total),
            "ci_low": percentile(values, alpha) if values else None,
            "ci_high": percentile(values, 1 - alpha) if values else None,
            "valid_resamples": len(values),
        }
        if name in FRACTIONS:
            num, den = FRACTIONS[name]
            block["matched"], block["total"] = total[num], total[den]
        out[name] = block
    return out


def _show(block: dict[str, Any], frac: bool = True) -> str:
    """'3/20 15.0% [0.0, 33.3]' for a rate; '25.1 [8.9, 41.0]' (points) for a gap."""
    if block["value"] is None:
        return "---"
    ci = f"[{block['ci_low'] * 100:.1f}, {block['ci_high'] * 100:.1f}]" if block["ci_low"] is not None else ""
    if not frac:
        return f"{block['value'] * 100:+.1f} {ci}"
    return f"{block['matched']}/{block['total']} {block['value'] * 100:.1f}% {ci}"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--data", type=Path, default=Path("data/biored"))
    parser.add_argument("--force", action="store_true", help="Overwrite an existing vsh.json.")
    args = parser.parse_args()
    run, data = args.run_dir, args.data

    record = orjson.loads((run / "config.json").read_bytes())
    cfg = record["config"]
    split = cfg["run"]["split"]
    seed = int(cfg["run"]["seed"])
    resamples = int((cfg.get("eval") or {}).get("bootstrap_resamples", DEFAULT_RESAMPLES))
    arm = cfg.get("retry", {}).get("arm", "unknown")
    threshold = (cfg.get("detect") or {}).get("threshold")

    out_path = run / "vsh.json"
    if out_path.exists() and not args.force:
        sys.exit(f"{out_path} exists; pass --force to overwrite")

    if not (run / "trajectories.jsonl").is_file():
        sys.exit(f"{run}: no trajectories.jsonl — VSH analysis requires a retry run")

    cands = [c for c in read_rows(run / "candidates.jsonl", table="candidates") if isinstance(c, Candidate)]
    verdicts: dict[str, list[Verdict]] = defaultdict(list)
    for v in read_rows(run / "verdicts.jsonl", table="verdicts"):
        assert isinstance(v, Verdict)
        verdicts[v.cand_id].append(v)
    chains = _load_trajectories(run)

    # Gold
    split_ids = orjson.loads((data / SPLITS_FILE).read_bytes())[split]
    passage_ids = sorted(set(split_ids) | {c.passage_id for c in cands})
    gold: dict[str, list[ReferenceRelation]] = defaultdict(list)
    with (data / REFERENCE_FILE).open("r", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                rel = ReferenceRelation.model_validate(orjson.loads(line))
                gold[rel.passage_id].append(rel)

    counts, recoveries = _tally(cands, chains, verdicts, gold)
    draws = bootstrap_indices(len(passage_ids), resamples, seed)
    stats = _bootstrap([counts[p] for p in passage_ids], draws)
    total: Counter[str] = Counter()
    for p in passage_ids:
        total.update(counts[p])

    # Cross-check the rebuilt sets against results.json, which also counts
    # format-repair triples as recovered
    n_format_repair = _format_repair_accepted(cands, chains)
    results_path = run / "results.json"
    if results_path.is_file():
        results = orjson.loads(results_path.read_bytes())
        for key, ours in (
            ("n_recovered", total["recovered"] + n_format_repair),
            ("n_accepted_attempt0", total["first_try"]),
        ):
            theirs = results.get(key)
            if theirs is not None and theirs != ours:
                sys.exit(f"ERROR: rebuilt {ours} for {key}, but results.json says {theirs}")

    report: dict[str, Any] = {
        "metric": "vsh.v1",
        "derived_from": run.name,
        "split": split,
        "arm": arm,
        "detect_threshold": threshold,
        "n_passages": len(passage_ids),
        "n_format_repair_accepted": n_format_repair,
        "bootstrap": {
            "unit": "passage",
            "method": "percentile",
            "confidence": CONFIDENCE,
            "resamples": resamples,
            "seed": seed,
            "shared_draws": True,
        },
        "note": (
            "VSH = a recovered (retry-accepted) triple that passes both judges but does not match gold. "
            "Gold match is the exact pair matcher; exact+rel also needs the predicate's BioRED type. "
            "CIs resample passages, not triples. Blank type = subject or object type null/empty. "
            "See module docstring."
        ),
        "n_first_try_accepted": total["first_try"],
        "n_recovered": total["recovered"],
        "n_recovered_both_judges_pass": total["recovered_both_pass"],
        "vsh_rate": {"exact": stats["vsh_exact"], "exact+rel": stats["vsh_rel"]},
        "gold_match": {
            "exact": {
                "recovered": stats["recovered_gold_exact"],
                "first_try": stats["first_try_gold_exact"],
                "gap": stats["gap_exact"],
            },
            "exact+rel": {
                "recovered": stats["recovered_gold_rel"],
                "first_try": stats["first_try_gold_rel"],
                "gap": stats["gap_rel"],
            },
        },
        "blank_type": {
            "n_recovered": total["blank"],
            "recovered_rate": stats["blank_recovered"],
            "first_try_rate": stats["blank_first_try"],
            "n_type_dropped": total["blank_type_dropped"],
            "n_gold_exact": total["blank_gold_exact"],
            "n_gold_exact_rel": total["blank_gold_rel"],
        },
        "recoveries": recoveries,
    }

    # Summary
    print(
        f"{run.name} ({arm}, threshold {threshold}): {total['recovered']} recovered "
        f"({total['recovered_both_pass']} pass both judges), {total['first_try']} first-try accepted, "
        f"{len(passage_ids)} passages"
    )
    print(f"{'matcher':<10} {'recovered gold':<26} {'first-try gold':<28} {'gap (pts)':<22} {'VSH':<26}")
    for name, key in (("exact", "exact"), ("exact+rel", "rel")):
        print(
            f"{name:<10} {_show(stats[f'recovered_gold_{key}']):<26} "
            f"{_show(stats[f'first_try_gold_{key}']):<28} "
            f"{_show(stats[f'gap_{key}'], frac=False):<22} {_show(stats[f'vsh_{key}']):<26}"
        )
    print(
        f"blank-type recoveries: {_show(stats['blank_recovered'])}; "
        f"type dropped vs root {total['blank_type_dropped']}; "
        f"gold exact {total['blank_gold_exact']}, +rel {total['blank_gold_rel']}"
    )
    print(f"blank-type first-try:  {_show(stats['blank_first_try'])}")
    if total["recovered_both_pass"] != total["recovered"]:
        n_short = total["recovered"] - total["recovered_both_pass"]
        print(f"WARNING: {n_short} recovered triples lack a pass from both judges", file=sys.stderr)

    out_path.write_bytes(orjson.dumps(report, option=orjson.OPT_INDENT_2))
    print(f"\nwrote {out_path}")


if __name__ == "__main__":
    main()
