"""score_paired.py — paired statistics for retry-arm comparisons over shared root failures.

Two arms that ran on the same split, with the same cached attempt-0 extraction
and the same judges, retried the same rejected triples. So each comparison can
be paired root by root instead of comparing two totals.

**Matching.** ``cand_id`` hashes the run_id (``extract.agent.make_cand_id``), so
the same rejected triple has a different ``root_cand_id`` in every run. Roots
are matched by content instead, with the key ``score_router.py`` uses (passage,
subject / predicate / object surface, entity types, span offsets). A child chain
(``parent_chain_id`` set) is only ever spawned by a passage chain, when attempt 0
of the whole passage was malformed. It is folded into that passage chain, and
the family is matched by passage id. It has no attempt-0 triple, so it is left
out of the per-root change and gold analysis.

**Per pair** (difference = A minus B, A the first run of the pair):

* Calls are retry steps in ``trajectories.jsonl``, cached or not: the same count
  as results.json ``extra_calls``. Tokens are input + output of every step,
  cached or not (``extra_input_tokens + extra_output_tokens``).
* Exact two-sided sign test on the per-root call differences, ties dropped.
* Paired percentile bootstrap of the total-call and total-token differences. It
  resamples PASSAGES with replacement (every passage of the split, plus any
  passage with a chain) using ``bootstrap_indices`` with the run seed and
  ``eval.bootstrap_resamples``. These are the same draws the runs' vsh.json and
  eval_pair_match.json use. Both differences share one set of draws.
* Recovery: a 2x2 table of recovered / not per root, and an exact McNemar test
  (two-sided binomial on the discordant counts b and c).

**Per arm**, over the recovered chains: does the accepted triple's subject or
object differ from the root's under the exact matcher's normalisation
(``normalize_exact``)? Does the predicate differ under ``normalize_predicate``?
Did an entity type change, get blanked, or get filled in? A pure subject/object
swap is not an entity change; its types are compared crosswise. Gold match uses
the exact pair matcher, for the roots of recovered chains, their accepted
triples, and every rejected root.

Totals are cross-checked against results.json, regressions.json and vsh.json
where present. A mismatch is written to the output and printed; it is not forced.

Gold is read through ``verikg.eval`` / ``verikg.ingest`` only (ADR-007).

usage: uv run python scripts/score_paired.py [--pair RUN_A RUN_B]... [--data data/biored]
       [--out runs/paired.json] [--force]
"""

from __future__ import annotations

import argparse
import math
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import orjson

from score_regressions import _matches_gold
from score_router import KEY_FIELDS, SHARED_CONFIG, _cfg, _load_chains, _root_key
from verikg.common.jsonl import read_rows
from verikg.common.schemas import Candidate, Term
from verikg.eval.pair_match import (
    CONFIDENCE,
    DEFAULT_RESAMPLES,
    MATCHERS,
    bootstrap_indices,
    normalize_exact,
    normalize_predicate,
    percentile,
)
from verikg.ingest.biored import REFERENCE_FILE, SPLITS_FILE, ReferenceRelation

_RUNS = Path("runs")

#: (A, B) per comparison. The suffix is the detector threshold (config.detect.threshold).
DEFAULT_PAIRS: tuple[tuple[Path, Path], ...] = (
    (_RUNS / "run_2026_09_21_46af21", _RUNS / "run_2026_09_23_8ef2d8"),  # targeted vs random @0.0
    (_RUNS / "run_2026_09_21_46af21", _RUNS / "run_2026_09_23_3ba913"),  # targeted vs placebo @0.0
    (_RUNS / "run_2026_09_21_ce3aba", _RUNS / "run_2026_09_21_842e0b"),  # targeted vs random @0.5
)

#: Bootstrap settings the two runs of a pair must agree on.
BOOTSTRAP_CONFIG = (("run", "seed"), ("eval", "bootstrap_resamples"))

FamilyKey = tuple[Any, ...]
Gold = Mapping[str, list[ReferenceRelation]]


# --------------------------------------------------------------------------- #
# Chains -> root families
# --------------------------------------------------------------------------- #
@dataclass
class Family:
    """A top-level retry chain plus any child chains folded into it."""

    key: FamilyKey
    passage_id: str
    root_reason: str | None
    root: Candidate | None  # None for a passage chain
    chains: list[dict[str, Any]] = field(default_factory=list)
    accepted: list[Candidate] = field(default_factory=list)

    @property
    def steps(self) -> list[dict[str, Any]]:
        return [s for ch in self.chains for s in ch.get("steps", [])]

    @property
    def calls(self) -> int:
        return len(self.steps)

    @property
    def api_calls(self) -> int:
        return sum(1 for s in self.steps if not s.get("cached", False))

    @property
    def input_tokens(self) -> int:
        return sum(int(s.get("input_tokens", 0)) for s in self.steps)

    @property
    def output_tokens(self) -> int:
        return sum(int(s.get("output_tokens", 0)) for s in self.steps)

    @property
    def tokens(self) -> int:
        return self.input_tokens + self.output_tokens

    @property
    def recovered(self) -> bool:
        return bool(self.accepted)

    @property
    def termination(self) -> str | None:
        term = self.chains[0].get("termination")
        return None if term is None else str(term)


def _family_key(chain: Mapping[str, Any], by_id: Mapping[str, Candidate]) -> FamilyKey:
    """Content key of a top-level chain: its root candidate's, or the passage for a passage chain."""
    root_id = chain.get("root_cand_id")
    if root_id is None:
        return ("passage", chain["passage_id"])
    if root_id not in by_id:
        raise ValueError(f"root {root_id} is not in candidates.jsonl")
    return ("candidate", *_root_key(by_id[root_id]))


def build_families(
    cands: Sequence[Candidate], chains: Sequence[dict[str, Any]]
) -> tuple[dict[FamilyKey, Family], int]:
    """Group chains into root families by content key. Returns (families, n child chains folded).

    Raises ValueError on a missing root or accepted candidate, a dangling parent,
    or two top-level chains with the same content key.
    """
    by_id = {c.cand_id: c for c in cands}
    by_chain = {str(ch["chain_id"]): ch for ch in chains if ch.get("chain_id")}
    families: dict[FamilyKey, Family] = {}
    key_of_chain: dict[str, FamilyKey] = {}

    for ch in chains:
        if ch.get("parent_chain_id"):
            continue
        key = _family_key(ch, by_id)
        if key in families:
            raise ValueError(f"two chains have the same root content {key}")
        root_id = ch.get("root_cand_id")
        families[key] = Family(
            key=key,
            passage_id=str(ch["passage_id"]),
            root_reason=ch.get("root_reason"),
            root=by_id[root_id] if root_id is not None else None,
        )
        families[key].chains.append(ch)
        if ch.get("chain_id"):
            key_of_chain[str(ch["chain_id"])] = key

    n_children = 0
    for ch in chains:
        if not ch.get("parent_chain_id"):
            continue
        head, seen = ch, set()
        while head.get("parent_chain_id"):
            parent = str(head["parent_chain_id"])
            if parent in seen or parent not in by_chain:
                raise ValueError(f"chain {ch.get('chain_id')}: parent {parent} is missing or cyclic")
            seen.add(parent)
            head = by_chain[parent]
        families[key_of_chain[str(head["chain_id"])]].chains.append(ch)
        n_children += 1

    for fam in families.values():
        for ch in fam.chains:
            acc_id = ch.get("accepted_cand_id")
            if acc_id is None:
                continue
            if acc_id not in by_id:
                raise ValueError(f"accepted {acc_id} is not in candidates.jsonl")
            fam.accepted.append(by_id[acc_id])
    return families, n_children


def _sort_key(key: FamilyKey) -> tuple[str, ...]:
    return tuple(str(x) for x in key)


def match_families(
    a: Mapping[FamilyKey, Family], b: Mapping[FamilyKey, Family]
) -> tuple[list[tuple[Family, Family]], list[Family], list[Family]]:
    """(matched pairs, A only, B only), each in content-key order."""
    matched = [(a[k], b[k]) for k in sorted(set(a) & set(b), key=_sort_key)]
    only_a = [a[k] for k in sorted(set(a) - set(b), key=_sort_key)]
    only_b = [b[k] for k in sorted(set(b) - set(a), key=_sort_key)]
    return matched, only_a, only_b


# --------------------------------------------------------------------------- #
# Tests and intervals
# --------------------------------------------------------------------------- #
def binom_two_sided(k: int, n: int) -> float:
    """Exact two-sided p of ``k`` successes in ``n`` fair trials: twice the smaller tail, capped at 1."""
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, i) for i in range(min(k, n - k) + 1))
    return min(1.0, 2 * tail / (1 << n))


def sign_test(diffs: Iterable[int]) -> dict[str, Any]:
    """Exact two-sided sign test; ties (zero differences) dropped."""
    values = list(diffs)
    n_plus = sum(1 for d in values if d > 0)
    n_minus = sum(1 for d in values if d < 0)
    return {
        "n_plus": n_plus,
        "n_minus": n_minus,
        "n_ties": len(values) - n_plus - n_minus,
        "n_untied": n_plus + n_minus,
        "p_two_sided": binom_two_sided(n_plus, n_plus + n_minus),
    }


def mcnemar(outcomes: Iterable[tuple[bool, bool]]) -> dict[str, Any]:
    """2x2 recovered table over paired roots and the exact McNemar test on its discordant cells."""
    cells = Counter(outcomes)
    b, c = cells[(True, False)], cells[(False, True)]
    return {
        "both": cells[(True, True)],
        "a_only": b,
        "b_only": c,
        "neither": cells[(False, False)],
        "b": b,
        "c": c,
        "p_exact": binom_two_sided(b, b + c),
    }


def paired_bootstrap(per_passage: Sequence[float], draws: Sequence[Sequence[int]]) -> dict[str, Any]:
    """Total of ``per_passage`` and its percentile CI over the passage draws."""
    samples = sorted(sum(per_passage[i] for i in draw) for draw in draws)
    alpha = (1 - CONFIDENCE) / 2
    return {
        "value": sum(per_passage),
        "ci_low": percentile(samples, alpha) if samples else None,
        "ci_high": percentile(samples, 1 - alpha) if samples else None,
        "valid_resamples": len(samples),
    }


# --------------------------------------------------------------------------- #
# What a recovery changed
# --------------------------------------------------------------------------- #
def _type(term: Term) -> str:
    return (term.type or "").strip()


def changes(root: Candidate, accepted: Candidate) -> dict[str, bool]:
    """How the accepted triple differs from its chain's root.

    Surfaces compare under the exact matcher's normalisation, predicates under
    ``normalize_predicate``. ``entity_changed`` compares the unordered pair, so a
    pure subject/object swap is ``swapped`` only, and its types are compared
    crosswise.
    """
    rs, ro = normalize_exact(root.subject.surface), normalize_exact(root.object.surface)
    acs, aco = normalize_exact(accepted.subject.surface), normalize_exact(accepted.object.surface)
    swapped = rs != ro and (acs, aco) == (ro, rs)
    sides = (
        ((accepted.subject, root.object), (accepted.object, root.subject))
        if swapped
        else ((accepted.subject, root.subject), (accepted.object, root.object))
    )
    types = [(_type(new), _type(old)) for new, old in sides]
    return {
        "subject_changed": acs != rs,
        "object_changed": aco != ro,
        "entity_changed": sorted((acs, aco)) != sorted((rs, ro)),
        "swapped": swapped,
        "predicate_changed": (
            normalize_predicate(accepted.predicate.surface) != normalize_predicate(root.predicate.surface)
        ),
        "predicate_surface_changed": accepted.predicate.surface != root.predicate.surface,
        "type_changed": any(new != old for new, old in types),
        "type_blanked": any(old and not new for new, old in types),
        "type_filled": any(new and not old for new, old in types),
        "type_replaced": any(new and old and new != old for new, old in types),
    }


#: The flags ``changes`` returns, in report order.
CHANGE_FLAGS = (
    "subject_changed",
    "object_changed",
    "entity_changed",
    "swapped",
    "predicate_changed",
    "predicate_surface_changed",
    "type_changed",
    "type_blanked",
    "type_filled",
    "type_replaced",
)


def _triple(c: Candidate) -> dict[str, Any]:
    return {
        "subject": {"surface": c.subject.surface, "type": c.subject.type},
        "predicate": c.predicate.surface,
        "object": {"surface": c.object.surface, "type": c.object.type},
    }


def arm_summary(families: Mapping[FamilyKey, Family], gold: Gold) -> dict[str, Any]:
    """Change counts over recovered chains and gold match of roots, for one run."""
    counts: Counter[str] = Counter()
    rows: list[dict[str, Any]] = []
    for fam in sorted(families.values(), key=lambda f: _sort_key(f.key)):
        if fam.root is None:
            counts["n_passage_families_skipped"] += 1
            continue
        rels = gold.get(fam.root.passage_id, [])
        root_gold = _matches_gold(fam.root, rels)
        counts["n_rejected_roots"] += 1
        counts["n_rejected_roots_gold_exact"] += root_gold
        if not fam.recovered:
            continue
        acc = fam.accepted[0]
        acc_gold = _matches_gold(acc, rels)
        flags = changes(fam.root, acc)
        counts["n_recovered"] += 1
        counts["n_recovered_roots_gold_exact"] += root_gold
        counts["n_recovered_accepted_gold_exact"] += acc_gold
        for name in CHANGE_FLAGS:
            counts[f"n_{name}"] += flags[name]
        counts["n_same_entities_and_predicate"] += not (flags["entity_changed"] or flags["predicate_changed"])
        transition = {
            (True, True): "kept",
            (True, False): "lost",
            (False, True): "gained",
            (False, False): "neither",
        }
        counts[f"gold_{transition[(root_gold, acc_gold)]}"] += 1
        rows.append(
            {
                "passage_id": fam.passage_id,
                "root_reason": fam.root_reason,
                "attempt_index": acc.attempt_index,
                "root": _triple(fam.root),
                "accepted": _triple(acc),
                **flags,
                "root_gold_exact": root_gold,
                "accepted_gold_exact": acc_gold,
            }
        )
    return {
        "n_rejected_roots": counts["n_rejected_roots"],
        "n_recovered": counts["n_recovered"],
        "n_passage_families_skipped": counts["n_passage_families_skipped"],
        "gold_exact": {
            "n_rejected_roots_matching": counts["n_rejected_roots_gold_exact"],
            "n_recovered_roots_matching": counts["n_recovered_roots_gold_exact"],
            "n_recovered_accepted_matching": counts["n_recovered_accepted_gold_exact"],
            "recovered_root_to_accepted": {
                k: counts[f"gold_{k}"] for k in ("kept", "lost", "gained", "neither")
            },
        },
        "changes": {
            **{f"n_{name}": counts[f"n_{name}"] for name in CHANGE_FLAGS},
            "n_same_entities_and_predicate": counts["n_same_entities_and_predicate"],
        },
        "recoveries": rows,
    }


# --------------------------------------------------------------------------- #
# Per pair
# --------------------------------------------------------------------------- #
def totals(families: Iterable[Family]) -> dict[str, int]:
    fams = list(families)
    return {
        "n_roots": len(fams),
        "n_recovered_roots": sum(f.recovered for f in fams),
        "n_accepted_chains": sum(len(f.accepted) for f in fams),
        "calls": sum(f.calls for f in fams),
        "api_calls": sum(f.api_calls for f in fams),
        "input_tokens": sum(f.input_tokens for f in fams),
        "output_tokens": sum(f.output_tokens for f in fams),
        "tokens": sum(f.tokens for f in fams),
    }


def _describe(fam: Family) -> dict[str, Any]:
    if fam.root is None:
        return {"passage_id": fam.passage_id, "kind": "passage", "root_reason": fam.root_reason}
    return {
        "passage_id": fam.passage_id,
        "kind": "candidate",
        "root_reason": fam.root_reason,
        "subject": fam.root.subject.surface,
        "predicate": fam.root.predicate.surface,
        "object": fam.root.object.surface,
    }


def _side(fam: Family) -> dict[str, Any]:
    return {
        "calls": fam.calls,
        "api_calls": fam.api_calls,
        "input_tokens": fam.input_tokens,
        "output_tokens": fam.output_tokens,
        "tokens": fam.tokens,
        "recovered": fam.recovered,
        "termination": fam.termination,
    }


def pair_report(
    fam_a: Mapping[FamilyKey, Family],
    fam_b: Mapping[FamilyKey, Family],
    passage_ids: Sequence[str],
    draws: Sequence[Sequence[int]],
) -> dict[str, Any]:
    """Paired calls, tokens and recovery over the roots both runs share."""
    matched, only_a, only_b = match_families(fam_a, fam_b)
    position = {p: i for i, p in enumerate(passage_ids)}
    call_diff = [0.0] * len(passage_ids)
    token_diff = [0.0] * len(passage_ids)
    for fa, fb in matched:
        if fa.passage_id not in position:
            raise ValueError(f"passage {fa.passage_id} is not in the bootstrap passage set")
        call_diff[position[fa.passage_id]] += fa.calls - fb.calls
        token_diff[position[fa.passage_id]] += fa.tokens - fb.tokens

    recovery = mcnemar((fa.recovered, fb.recovered) for fa, fb in matched)
    cell_name = {(True, True): "both", (True, False): "a_only", (False, True): "b_only"}
    by_cell: dict[str, Counter[str]] = {name: Counter() for name in ("both", "a_only", "b_only", "neither")}
    for fa, fb in matched:
        cell = by_cell[cell_name.get((fa.recovered, fb.recovered), "neither")]
        cell["n"] += 1
        cell["calls_a"] += fa.calls
        cell["calls_b"] += fb.calls
        cell["tokens_a"] += fa.tokens
        cell["tokens_b"] += fb.tokens
    recovery["by_cell"] = {
        name: {k: c.get(k, 0) for k in ("n", "calls_a", "calls_b", "tokens_a", "tokens_b")}
        for name, c in by_cell.items()
    }

    a_fams = [fa for fa, _ in matched]
    b_fams = [fb for _, fb in matched]
    per_root_calls = [fa.calls - fb.calls for fa, fb in matched]
    return {
        "matching": {
            "n_roots": {"a": len(fam_a), "b": len(fam_b)},
            "n_matched": len(matched),
            "n_unmatched": {"a": len(only_a), "b": len(only_b)},
            "unmatched": {"a": [_describe(f) for f in only_a], "b": [_describe(f) for f in only_b]},
            "n_same_root_reason": sum(fa.root_reason == fb.root_reason for fa, fb in matched),
            "n_same_root_cand_id": sum(
                fa.root is not None and fb.root is not None and fa.root.cand_id == fb.root.cand_id
                for fa, fb in matched
            ),
        },
        "totals": {"a": totals(fam_a.values()), "b": totals(fam_b.values())},
        "matched_totals": {"a": totals(a_fams), "b": totals(b_fams)},
        "calls": {
            "difference": paired_bootstrap(call_diff, draws),
            "sign_test": sign_test(per_root_calls),
            "per_root_difference_counts": {str(d): n for d, n in sorted(Counter(per_root_calls).items())},
        },
        "tokens": {"difference": paired_bootstrap(token_diff, draws)},
        "recovery": recovery,
        "roots": [
            {
                **_describe(fa),
                "a": _side(fa),
                "b": _side(fb),
                "call_difference": fa.calls - fb.calls,
                "token_difference": fa.tokens - fb.tokens,
            }
            for fa, fb in matched
        ],
    }


# --------------------------------------------------------------------------- #
# Runs and cross-checks
# --------------------------------------------------------------------------- #
@dataclass
class Run:
    path: Path
    config: dict[str, Any]
    cands: list[Candidate]
    chains: list[dict[str, Any]]
    families: dict[FamilyKey, Family]
    n_children: int

    @property
    def name(self) -> str:
        return self.path.name

    @property
    def arm(self) -> str:
        return str(_cfg(self.config, ("retry", "arm")))

    @property
    def threshold(self) -> Any:
        return _cfg(self.config, ("detect", "threshold"))

    def json(self, filename: str) -> dict[str, Any] | None:
        path = self.path / filename
        if not path.is_file():
            return None
        data: dict[str, Any] = orjson.loads(path.read_bytes())
        return data


def load_run(path: Path) -> Run:
    if not (path / "trajectories.jsonl").is_file():
        raise ValueError(f"{path}: no trajectories.jsonl — paired analysis requires retry runs")
    config = orjson.loads((path / "config.json").read_bytes())["config"]
    cands = [c for c in read_rows(path / "candidates.jsonl", table="candidates") if isinstance(c, Candidate)]
    chains = _load_chains(path)
    families, n_children = build_families(cands, chains)
    return Run(path, config, cands, chains, families, n_children)


def _check(source: str, name: str, ours: Any, theirs: Any) -> dict[str, Any]:
    return {"source": source, "field": name, "ours": ours, "theirs": theirs, "ok": ours == theirs}


def cross_checks(run: Run, summary: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Our rebuilt totals against the run's own results.json, regressions.json and vsh.json."""
    t = totals(run.families.values())
    gold = summary["gold_exact"]
    checks: list[dict[str, Any]] = []
    results = run.json("results.json")
    if results is not None:
        n_failed = sum(1 for f in run.families.values() if f.root is not None and f.root.attempt_index == 0)
        for name, ours in (
            ("extra_calls", t["calls"]),
            ("extra_api_calls", t["api_calls"]),
            ("extra_input_tokens", t["input_tokens"]),
            ("extra_output_tokens", t["output_tokens"]),
            ("n_recovered", t["n_accepted_chains"]),
            ("n_failed_attempt0", n_failed),
        ):
            checks.append(_check("results.json", name, ours, results.get(name)))
    regressions = run.json("regressions.json")
    if regressions is not None:
        total = regressions.get("total", {})
        for name, ours in (
            ("total.n_rejected_attempt0", summary["n_rejected_roots"]),
            ("total.n_rejected_matching_gold", gold["n_rejected_roots_matching"]),
            ("total.n_recovered", summary["n_recovered"]),
            ("total.n_recovered_matching_gold", gold["n_recovered_accepted_matching"]),
        ):
            checks.append(_check("regressions.json", name, ours, total.get(name.split(".", 1)[1])))
    vsh = run.json("vsh.json")
    if vsh is not None:
        exact = (((vsh.get("gold_match") or {}).get("exact") or {}).get("recovered") or {}).get("matched")
        for name, ours, theirs in (
            ("n_recovered", summary["n_recovered"], vsh.get("n_recovered")),
            ("gold_match.exact.recovered.matched", gold["n_recovered_accepted_matching"], exact),
            (
                "blank_type.n_type_dropped",
                summary["changes"]["n_type_blanked"],
                (vsh.get("blank_type") or {}).get("n_type_dropped"),
            ),
        ):
            checks.append(_check("vsh.json", name, ours, theirs))
    return checks


def load_gold(data: Path, passage_ids: set[str]) -> dict[str, list[ReferenceRelation]]:
    gold: dict[str, list[ReferenceRelation]] = defaultdict(list)
    with (data / REFERENCE_FILE).open("r", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                rel = ReferenceRelation.model_validate(orjson.loads(line))
                if rel.passage_id in passage_ids:
                    gold[rel.passage_id].append(rel)
    return gold


def _pair_label(a: Run, b: Run) -> str:
    return f"{a.arm}_vs_{b.arm}@{a.threshold}"


def _fmt_ci(block: Mapping[str, Any]) -> str:
    if block["ci_low"] is None:
        return f"{block['value']:+.0f} [no CI]"
    return f"{block['value']:+.0f} [{block['ci_low']:+.0f}, {block['ci_high']:+.0f}]"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--pair",
        nargs=2,
        action="append",
        type=Path,
        metavar=("RUN_A", "RUN_B"),
        help="Two run dirs to compare (A minus B). Repeatable. Default: the three dev comparisons.",
    )
    parser.add_argument("--data", type=Path, default=Path("data/biored"))
    parser.add_argument("--out", type=Path, default=_RUNS / "paired.json")
    parser.add_argument("--force", action="store_true", help="Overwrite an existing output file.")
    args = parser.parse_args()
    pairs: list[tuple[Path, Path]] = [(a, b) for a, b in args.pair] if args.pair else list(DEFAULT_PAIRS)

    out_path: Path = args.out
    if out_path.exists() and not args.force:
        sys.exit(f"{out_path} exists; pass --force to overwrite")

    runs: dict[Path, Run] = {}
    for path in dict.fromkeys(p for pair in pairs for p in pair):
        try:
            runs[path] = load_run(path)
        except ValueError as exc:
            sys.exit(f"{path}: {exc}")

    splits_all: dict[str, Any] = orjson.loads((args.data / SPLITS_FILE).read_bytes())
    split_names = {str(_cfg(r.config, ("run", "split"))) for r in runs.values()}
    if len(split_names) != 1:
        sys.exit(f"runs are on different splits: {sorted(split_names)}")
    split = split_names.pop()
    split_ids = splits_all.get(split)
    if not isinstance(split_ids, list):
        sys.exit(f"split {split!r} not found in {args.data / SPLITS_FILE}")
    all_passages = set(split_ids) | {c.passage_id for r in runs.values() for c in r.cands}
    gold = load_gold(args.data, all_passages)

    pair_blocks: dict[str, Any] = {}
    bootstrap_cfg: dict[str, Any] = {}
    for path_a, path_b in pairs:
        a, b = runs[path_a], runs[path_b]
        if path_a == path_b:
            sys.exit(f"pair compares {path_a} with itself")
        for cfg_path in (*SHARED_CONFIG, *BOOTSTRAP_CONFIG):
            va, vb = _cfg(a.config, cfg_path), _cfg(b.config, cfg_path)
            if va != vb:
                sys.exit(f"{a.name} and {b.name} disagree on {'.'.join(cfg_path)}: {va!r} vs {vb!r}")
        seed = int(_cfg(a.config, ("run", "seed")))
        resamples = int(_cfg(a.config, ("eval", "bootstrap_resamples")) or DEFAULT_RESAMPLES)
        if bootstrap_cfg and bootstrap_cfg != {"seed": seed, "resamples": resamples}:
            sys.exit(f"pairs use different bootstrap settings: {bootstrap_cfg} vs {seed=}, {resamples=}")
        bootstrap_cfg = {"seed": seed, "resamples": resamples}

        label = _pair_label(a, b)
        if label in pair_blocks:
            label = f"{a.name}_vs_{b.name}"
        passage_ids = sorted(set(split_ids) | {f.passage_id for r in (a, b) for f in r.families.values()})
        draws = bootstrap_indices(len(passage_ids), resamples, seed)
        try:
            block = pair_report(a.families, b.families, passage_ids, draws)
        except ValueError as exc:
            sys.exit(f"{label}: {exc}")
        attempt0 = {r.name: Counter(_root_key(c) for c in r.cands if c.attempt_index == 0) for r in (a, b)}
        block["matching"].update(
            {
                "method": "content key over the root candidate (score_router.KEY_FIELDS); "
                "root_cand_id hashes the run_id, so it differs between runs",
                "key": list(KEY_FIELDS),
                "n_child_chains_folded": {"a": a.n_children, "b": b.n_children},
                "attempt0_identical": attempt0[a.name] == attempt0[b.name],
            }
        )
        pair_blocks[label] = {
            "a": {"run": a.name, "arm": a.arm},
            "b": {"run": b.name, "arm": b.arm},
            "detect_threshold": a.threshold,
            "n_passages": len(passage_ids),
            **block,
        }

    arm_blocks: dict[str, Any] = {}
    for run in runs.values():
        summary = arm_summary(run.families, gold)
        checks = cross_checks(run, summary)
        temps = Counter(str(s.get("temperature")) for f in run.families.values() for s in f.steps)
        arm_blocks[run.name] = {
            "arm": run.arm,
            "detect_threshold": run.threshold,
            "retry_step_temperatures": dict(sorted(temps.items())),
            "totals": totals(run.families.values()),
            "n_child_chains_folded": run.n_children,
            "cross_checks": checks,
            "cross_checks_ok": all(c["ok"] for c in checks),
            **summary,
        }

    report: dict[str, Any] = {
        "metric": "paired.v1",
        "derived_from": [r.name for r in runs.values()],
        "split": split,
        "note": (
            "Paired comparison of retry arms over the root failures two runs share. Each pair key is "
            "'<A arm>_vs_<B arm>@<detector threshold>' (config.detect.threshold; attempt-0 LLM temperature "
            "is 0.0 in every run, see retry_step_temperatures per arm). Differences are A minus B. Roots "
            "are matched by content, not root_cand_id (it hashes the run_id). Child chains (parent_chain_id "
            "set) only come from passage chains; they are folded into that passage chain, matched by "
            "passage id, and left out of the per-arm change and gold analysis (no attempt-0 triple); there "
            "are none in these runs. Calls = retry steps, cached or not (results.json extra_calls); tokens "
            "= input + output of every step, cached or not. Sign test: exact two-sided binomial on per-root "
            "call differences, ties dropped. McNemar: exact two-sided binomial on the discordant roots. "
            "Bootstrap CIs resample passages (whole split), percentile. Entity change: normalize_exact "
            "surfaces differ as an unordered pair; predicate change: normalize_predicate differs. Gold match "
            "is the exact pair matcher of verikg.eval.pair_match; gold is read through verikg.eval only "
            "(ADR-007). Cross-check mismatches are reported, not forced. See module docstring."
        ),
        "matcher": {"name": "exact", "definition": MATCHERS["exact"][2]},
        "bootstrap": {
            "unit": "passage",
            "method": "percentile",
            "confidence": CONFIDENCE,
            "resamples": bootstrap_cfg.get("resamples"),
            "seed": bootstrap_cfg.get("seed"),
            "shared_draws": True,
            "passages": "every passage of the split, plus any passage with a chain",
        },
        "pairs": pair_blocks,
        "arms": arm_blocks,
    }

    # Summary
    for label, p in pair_blocks.items():
        m, ta, tb = p["matching"], p["totals"]["a"], p["totals"]["b"]
        st, rec = p["calls"]["sign_test"], p["recovery"]
        print(f"{label}: {p['a']['run']} vs {p['b']['run']}")
        print(
            f"  matched {m['n_matched']} roots (unmatched a={m['n_unmatched']['a']}, "
            f"b={m['n_unmatched']['b']}; same reason {m['n_same_root_reason']}; "
            f"attempt-0 identical {m['attempt0_identical']})"
        )
        print(
            f"  calls a={ta['calls']} b={tb['calls']}  tokens a={ta['tokens']} b={tb['tokens']}  "
            f"recovered a={ta['n_recovered_roots']} b={tb['n_recovered_roots']}"
        )
        print(
            f"  call diff {_fmt_ci(p['calls']['difference'])}  "
            f"token diff {_fmt_ci(p['tokens']['difference'])}"
        )
        print(
            f"  sign test n+={st['n_plus']} n-={st['n_minus']} ties={st['n_ties']} "
            f"p={st['p_two_sided']:.4g}  McNemar both={rec['both']} b={rec['b']} c={rec['c']} "
            f"neither={rec['neither']} p={rec['p_exact']:.4g}"
        )
    print(
        f"\n{'run':<22} {'arm':<9} {'thr':>4} {'rec':>4} {'ent':>4} {'pred':>4} {'type':>4} "
        f"{'blank':>5} {'rootG':>5} {'rejG':>7}"
    )
    for name, arm in arm_blocks.items():
        ch, g = arm["changes"], arm["gold_exact"]
        print(
            f"{name:<22} {arm['arm']:<9} {arm['detect_threshold']!s:>4} {arm['n_recovered']:>4} "
            f"{ch['n_entity_changed']:>4} {ch['n_predicate_changed']:>4} {ch['n_type_changed']:>4} "
            f"{ch['n_type_blanked']:>5} {g['n_recovered_roots_matching']:>5} "
            f"{g['n_rejected_roots_matching']:>3}/{arm['n_rejected_roots']:<3}"
        )
        for c in arm["cross_checks"]:
            if not c["ok"]:
                print(
                    f"WARNING: {name} {c['source']} {c['field']}: ours {c['ours']} != {c['theirs']}",
                    file=sys.stderr,
                )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(orjson.dumps(report, option=orjson.OPT_INDENT_2))
    print(f"\nwrote {out_path}")


if __name__ == "__main__":
    main()
