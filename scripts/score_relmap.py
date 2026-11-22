"""score_relmap.py — what would a fixed relation-name map recover before any retry?

Post-hoc, dev-only analysis (Future Work item "fix the form first"). It makes no
LLM call and no NLI call.

**Map.** ``canonical_predicate`` folds a free-text predicate onto the schema's
ten relation names: casefold, collapse whitespace, drop a leading auxiliary
("is", "was", ...), then look the phrase up in ``SYNONYMS``. The table is fixed
from verb meaning, not fitted to gold. It maps only verbs whose direction is
unambiguous; "improves", "reverses", "regulates", "affects" and negations are
deliberately left unmapped. It was written after seeing the dev predicates, so
the result is exploratory.

**Graph.** First-try triples (``retry_of is None``) that pass both checks form the
*checked* graph (not the paper's B0, which outputs every first try unchecked). A
first-try triple rejected by SHACL with ``RELATION_UNKNOWN``, whose NLI verdict
passed, gets its predicate mapped. If the map knows it and the same
SHACL constraint file then passes it, it joins the mapped graph. Retries are not
used: this is the graph a run with the map and no retry would output.

**Scores.** Exact pair precision, recall and F1 (``verikg.eval.pair_match``) and
``exact+rel`` F1 for checked and checked+map, and the F1 difference with a percentile
passage bootstrap over shared draws.

usage: uv run python scripts/score_relmap.py --label oss20b_dev runs/<run> [--data data/biored] [--force]
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import orjson

from score_vsh import _load_trajectories
from verikg.common.jsonl import read_rows
from verikg.common.reasons import ReasonCode
from verikg.common.schemas import Candidate, Verdict
from verikg.eval.pair_match import (
    CONFIDENCE,
    DEFAULT_RESAMPLES,
    MATCHERS,
    RELATION_TYPES,
    PassageScore,
    bootstrap_indices,
    metrics,
    percentile,
    score_passage,
)
from verikg.ingest.biored import REFERENCE_FILE, SPLITS_FILE, ReferenceRelation
from verikg.verify.shacl import ShaclVerifier

#: Phrase -> schema relation. Verb meaning only; see the module docstring.
SYNONYMS: dict[str, str] = {
    **dict.fromkeys(
        [
            "increase",
            "increased",
            "induces",
            "induce",
            "induced",
            "upregulates",
            "upregulate",
            "upregulated",
            "up-regulates",
            "up-regulated",
            "enhances",
            "enhance",
            "enhanced",
            "elevates",
            "elevated",
            "raises",
            "stimulates",
            "stimulated",
            "promotes",
            "promoted",
            "potentiates",
        ],
        "increases",
    ),
    **dict.fromkeys(
        [
            "decrease",
            "decreased",
            "reduces",
            "reduce",
            "reduced",
            "downregulates",
            "downregulate",
            "downregulated",
            "down-regulates",
            "down-regulated",
            "lowers",
            "lowered",
            "diminishes",
            "diminished",
            "attenuates",
            "attenuate",
            "attenuated",
        ],
        "decreases",
    ),
    **dict.fromkeys(
        [
            "inhibit",
            "inhibited",
            "suppresses",
            "suppress",
            "suppressed",
            "blocks",
            "block",
            "blocked",
            "antagonizes",
            "antagonises",
            "represses",
            "repressed",
        ],
        "inhibits",
    ),
    **dict.fromkeys(["activate", "activated"], "activates"),
    **dict.fromkeys(
        ["cause", "caused", "leads to", "led to", "results in", "resulted in", "triggers", "triggered"],
        "causes",
    ),
    **dict.fromkeys(["prevent", "prevented", "protects against", "protected against"], "prevents"),
    **dict.fromkeys(["treat", "treated", "ameliorates", "alleviates", "relieves"], "treats"),
    **dict.fromkeys(
        [
            "associated with",
            "linked to",
            "correlated with",
            "correlates with",
            "related to",
            "involved in",
            "involved_in",
        ],
        "associated_with",
    ),
    **dict.fromkeys(["interacts with", "interact with", "binds", "binds to"], "interacts_with"),
    **dict.fromkeys(["biomarker of", "marker of", "a biomarker of", "a marker of"], "biomarker_of"),
}

AUXILIARIES = ("is ", "are ", "was ", "were ", "has been ", "have been ", "be ")


def canonical_predicate(surface: str, known: Iterable[str]) -> str | None:
    """The schema relation a predicate maps to, or ``None`` if the map does not know it."""
    known = set(known)
    s = " ".join(surface.casefold().split())
    for aux in AUXILIARIES:
        if s.startswith(aux):
            s = s.removeprefix(aux)
            break
    for form in (s, s.replace(" ", "_")):
        if form in known:
            return form
    mapped = SYNONYMS.get(s)
    return mapped if mapped in known else None


def _verdicts(run: Path) -> dict[str, dict[str, Verdict]]:
    out: dict[str, dict[str, Verdict]] = defaultdict(dict)
    for v in read_rows(run / "verdicts.jsonl", table="verdicts"):
        assert isinstance(v, Verdict)
        out[v.cand_id][v.verifier_id.split(":")[0]] = v
    return out


def _passed(verdicts: Mapping[str, Verdict], prefix: str) -> bool:
    return any(k.startswith(prefix) and v.decision == "pass" for k, v in verdicts.items())


def _shacl_reason(verdicts: Mapping[str, Verdict]) -> str | None:
    for k, v in verdicts.items():
        if k.startswith("verify.shacl") and v.decision == "fail":
            return v.reason_code
    return None


def mapped_graph(
    first_try: Sequence[Candidate],
    roots: set[str],
    verdicts: Mapping[str, Mapping[str, Verdict]],
    verifier: ShaclVerifier,
) -> tuple[list[Candidate], list[Candidate], Counter[str], Counter[str]]:
    """(checked graph, triples the map adds, outcome tally of RELATION_UNKNOWN roots, unmapped predicates)."""
    base = [c for c in first_try if c.cand_id not in roots]
    added: list[Candidate] = []
    tally: Counter[str] = Counter()
    unmapped: Counter[str] = Counter()
    now = datetime.now(UTC)
    for c in first_try:
        vs = verdicts.get(c.cand_id, {})
        if c.cand_id not in roots or _shacl_reason(vs) != ReasonCode.RELATION_UNKNOWN:
            continue
        tally["relation_unknown"] += 1
        if not _passed(vs, "detect."):
            tally["nli_failed"] += 1
            continue
        rel = canonical_predicate(c.predicate.surface, verifier.known_paths)
        if rel is None:
            tally["not_in_map"] += 1
            unmapped[c.predicate.surface] += 1
            continue
        tally["mapped"] += 1
        new = c.model_copy(update={"predicate": c.predicate.model_copy(update={"surface": rel})})
        # judge() reads only the candidate; the passage argument is unused.
        verdict = verifier.judge(new, None, now=now)[0]  # type: ignore[arg-type]
        if verdict.decision == "pass":
            tally["mapped_pass"] += 1
            added.append(new)
        else:
            tally[f"mapped_fail_{verdict.reason_code}"] += 1
    return base, added, tally, unmapped


def _scores(
    graph: Sequence[Candidate],
    passages: Sequence[str],
    gold: Mapping[str, list[ReferenceRelation]],
    relation_aware: bool,
) -> list[PassageScore]:
    by_p: dict[str, list[Candidate]] = defaultdict(list)
    for c in graph:
        by_p[c.passage_id].append(c)
    normalize, contains, _ = MATCHERS["exact"]
    return [
        score_passage(
            [(c.subject.surface, c.object.surface) for c in by_p[p]],
            gold.get(p, []),
            normalize,
            contains=contains,
            predicates=[c.predicate.surface for c in by_p[p]] if relation_aware else None,
            relation_types=RELATION_TYPES if relation_aware else None,
        )
        for p in passages
    ]


def compare(
    base: Sequence[PassageScore], mapped: Sequence[PassageScore], draws: Sequence[Sequence[int]]
) -> dict[str, Any]:
    """Point metrics of both graphs, and the F1 difference with a shared-draw percentile CI."""
    b, m = metrics(base), metrics(mapped)
    diffs: list[float] = []
    for draw in draws:
        fb, fm = metrics([base[i] for i in draw])["f1"], metrics([mapped[i] for i in draw])["f1"]
        if fb is not None and fm is not None:
            diffs.append(fm - fb)
    diffs.sort()
    alpha = (1 - CONFIDENCE) / 2
    delta = None if b["f1"] is None or m["f1"] is None else m["f1"] - b["f1"]
    return {
        "checked": b,
        "checked_map": m,
        "f1_diff": {
            "value": delta,
            "ci_low": percentile(diffs, alpha) if diffs else None,
            "ci_high": percentile(diffs, 1 - alpha) if diffs else None,
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("run", type=Path, help="A dev retry run; only its first-try triples are used.")
    parser.add_argument("--label", required=True)
    parser.add_argument("--data", type=Path, default=Path("data/biored"))
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    out_path = Path("runs") / f"relmap_{args.label}.json"
    if out_path.exists() and not args.force:
        sys.exit(f"{out_path} exists; pass --force to overwrite")

    cfg = orjson.loads((args.run / "config.json").read_bytes())["config"]
    if cfg["run"]["split"] != "dev":
        sys.exit(f"ERROR: dev runs only (test touches are used), got {cfg['run']['split']}")
    constraints = cfg["verify"]["constraints"]
    verifier = ShaclVerifier(constraints_path=constraints)

    cands = [
        c for c in read_rows(args.run / "candidates.jsonl", table="candidates") if isinstance(c, Candidate)
    ]
    first_try = [c for c in cands if c.retry_of is None]
    roots = {ch["root_cand_id"] for ch in _load_trajectories(args.run) if ch.get("root_cand_id")}
    base, added, tally, unmapped = mapped_graph(first_try, roots, _verdicts(args.run), verifier)

    split_ids = orjson.loads((args.data / SPLITS_FILE).read_bytes())["dev"]
    gold: dict[str, list[ReferenceRelation]] = defaultdict(list)
    with (args.data / REFERENCE_FILE).open("r", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                rel = ReferenceRelation.model_validate(orjson.loads(line))
                gold[rel.passage_id].append(rel)
    passages = sorted(set(split_ids) | {c.passage_id for c in cands})
    draws = bootstrap_indices(len(passages), DEFAULT_RESAMPLES, int(cfg["run"]["seed"]))

    report: dict[str, Any] = {
        "metric": "relmap.v1",
        "label": args.label,
        "derived_from": args.run.name,
        "constraints": constraints,
        "split": "dev",
        "post_hoc": True,
        "n_first_try": len(first_try),
        "n_checked": len(base),
        "relation_unknown": dict(tally),
        "unmapped_predicates": unmapped.most_common(15),
        "n_added": len(added),
        "matchers": {},
    }
    for name, rel_aware in (("exact", False), ("exact+rel", True)):
        report["matchers"][name] = compare(
            _scores(base, passages, gold, rel_aware),
            _scores([*base, *added], passages, gold, rel_aware),
            draws,
        )
    added_hits = sum(
        score_passage(
            [(c.subject.surface, c.object.surface)], gold.get(c.passage_id, []), MATCHERS["exact"][0]
        ).n_candidates_matched
        for c in added
    )
    report["n_added_matching_gold"] = added_hits

    ex = report["matchers"]["exact"]
    d = ex["f1_diff"]
    print(
        f"{args.label}: unknown {tally['relation_unknown']}, mapped {tally['mapped']}, "
        f"pass {tally['mapped_pass']} ({added_hits} gold); "
        f"F1 {ex['checked']['f1'] * 100:.1f} -> {ex['checked_map']['f1'] * 100:.1f} "
        f"(diff {d['value'] * 100:+.1f} [{d['ci_low'] * 100:+.1f}, {d['ci_high'] * 100:+.1f}]); "
        f"P {ex['checked']['pair_precision'] * 100:.1f} -> {ex['checked_map']['pair_precision'] * 100:.1f}; "
        f"R {ex['checked']['relation_recall'] * 100:.1f} -> {ex['checked_map']['relation_recall'] * 100:.1f}"
    )
    out_path.write_bytes(orjson.dumps(report, option=orjson.OPT_INDENT_2))
    print(f"wrote {out_path}")


if __name__ == "__main__":
    main()
