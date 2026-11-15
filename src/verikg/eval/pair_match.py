"""Entity-pair match — the first evaluation metric (FR-8, ADR-008).

A predicted triple is **correct** when its subject and object match the two
entities of some BioRED relation in the SAME passage, in either order. The pair
matchers below ignore the predicate; each has a stricter ``+rel`` twin
(``exact+rel``, ``contains+rel``) that also requires the predicate to map to the
relation's BioRED type, per :data:`RELATION_TYPES`.

A term matches an entity when its normalised surface equals the normalised form
of any of that entity's mentions in the passage (``contains`` also accepts a
mention inside a longer term). Three matchers are implemented and always
reported side by side (ADR-008):

``exact``
    ``casefold`` -> collapse every whitespace run to one space -> strip leading
    and trailing ASCII punctuation, typographic quotes and spaces.

``relaxed``
    ``exact`` -> delete every whitespace character and every hyphen/dash
    (``-``, U+2010..U+2015, U+2212) -> then, if the result is longer than 3
    characters, ends in ``s`` and does NOT end in ``ss``, drop that one final
    ``s``. So ``"HNF-6" == "HNF 6" == "hnf6"`` and ``"tumors" == "tumor"``, but
    ``"illness"`` and short symbols like ``"cas"`` are left alone. Both sides
    (triple surface and mention) go through the same function.

``contains``
    ``exact`` normalisation on both sides; a term ALSO hits an entity when one of
    that entity's mentions (at least 3 characters after normalisation) occurs
    inside the term as a whole-word phrase. So ``"phenylephrine-induced
    hypertension"`` hits ``hypertension`` and ``"new allele at the arylsulfatase A
    (ARSA) locus"`` hits ``ARSA``. Lenient by design — ``"residual ARSA activity"``
    hits the gene — so it is an upper bound next to ``exact``, never a
    replacement. Added after the first real B0 run, where 34% of entity names
    wrapped a BioRED mention in a longer phrase.

An embedding matcher is out of scope for now and is reported as such.

Rules that are easy to get wrong, stated once:

* A candidate matches relation ``{a, b}`` iff its normalised subject and object
  differ AND (subject hits ``a`` and object hits ``b``, or the reverse).
* ``n_same_entity``: an UNMATCHED candidate whose normalised subject equals its
  normalised object, or whose subject and object hit a common entity. Never a
  pair match; counted separately so the reason is visible.
* BioRED self-relations (the same concept ID on both sides) cannot be a pair
  match under this rule, so they are left out of the recall denominator and
  counted in ``n_self_relations_excluded``.
* A run is scored on its OUTPUT (``scored_set``). Without judges that is every
  row. With judges it is the attempt-0 passes plus each chain's accepted retry;
  a rejected attempt is not output even when it happens to be right. Scoring
  every row credited retry arms with triples their own judges rejected.
* Bootstrap CIs resample PASSAGES with replacement (triples inside one abstract
  are correlated, Master Guide §7.4), percentile method. The same resampled
  passage sets are used for every matcher, so the matchers stay paired.

Ground truth is read here and only here (ADR-007): ``verikg.eval`` may read
``reference_relations.jsonl``; no pipeline component may.
"""

from __future__ import annotations

import math
import os
import random
import re
import string
from collections import Counter, defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any

import orjson

from verikg.common.jsonl import read_rows
from verikg.common.schemas import Candidate
from verikg.ingest.biored import REFERENCE_FILE, SPLITS_FILE, ReferenceRelation

__all__ = [
    "BIORED_RELATION_TYPES",
    "METRIC_VERSION",
    "OUTPUT_FILENAME",
    "RELATION_MATCHERS",
    "RELATION_TYPES",
    "PassageScore",
    "bootstrap_cis",
    "bootstrap_indices",
    "format_summary",
    "metrics",
    "normalize_exact",
    "normalize_predicate",
    "normalize_relaxed",
    "percentile",
    "score_passage",
    "score_run",
    "write_report",
]

METRIC_VERSION = "entity_pair_match.v3"
OUTPUT_FILENAME = "eval_pair_match.json"
#: Written by ``verikg.retry.runner`` (TRAJECTORIES_FILENAME) for every judged run.
#: Named here rather than imported so scoring does not pull in the retry loop.
_TRAJECTORIES_FILENAME = "trajectories.jsonl"
DEFAULT_RESAMPLES = 1000
CONFIDENCE = 0.95
#: Shortest normalised mention the ``contains`` matcher looks for inside a term.
#: Two-letter symbols ("NO", "II") would hit almost any phrase.
_MIN_CONTAINED_MENTION = 3

_WHITESPACE = re.compile(r"\s+")
#: ASCII punctuation plus the typographic quotes/primes an LLM likes to emit.
_EDGE_CHARS = string.punctuation + "\u2018\u2019\u201a\u201b\u201c\u201d\u201e\u00ab\u00bb\u2032\u2033 "
_JOINERS = re.compile(r"[\s\-\u2010-\u2015\u2212]+")


# --------------------------------------------------------------------------- #
# Normalisation
# --------------------------------------------------------------------------- #
def normalize_exact(surface: str) -> str:
    """Casefold, collapse whitespace, strip edge punctuation/quotes. See module docstring."""
    return _WHITESPACE.sub(" ", surface.casefold()).strip(_EDGE_CHARS)


def normalize_relaxed(surface: str) -> str:
    """``exact``, then drop spaces and hyphens, then drop one plural ``s``. See module docstring."""
    text = _JOINERS.sub("", normalize_exact(surface))
    if len(text) > 3 and text.endswith("s") and not text.endswith("ss"):
        text = text[:-1]
    return text


def normalize_predicate(surface: str) -> str:
    """Casefold, strip edge punctuation, join words with ``_``: "Associated with" -> "associated_with"."""
    return _JOINERS.sub("_", surface.casefold().strip(_EDGE_CHARS))


Normalizer = Callable[[str], str]

#: Matcher name -> (normaliser, also match mentions contained inside a term?,
#: one-line definition embedded in the report).
MATCHERS: dict[str, tuple[Normalizer, bool, str]] = {
    "exact": (
        normalize_exact,
        False,
        "casefold; collapse whitespace; strip leading/trailing punctuation and quotes",
    ),
    "relaxed": (
        normalize_relaxed,
        False,
        "exact, then delete all whitespace and hyphens/dashes, then drop one trailing 's' "
        "if the result is longer than 3 chars and does not end in 'ss'",
    ),
    "contains": (
        normalize_exact,
        True,
        "exact, and a term also hits an entity when one of its mentions (>= 3 chars) occurs "
        "inside the term as a whole-word phrase; a lenient upper bound",
    ),
}


#: BioRED's eight relation types. prompts/extract.v3.md uses them as predicates
#: directly (ADR-027), so under ``+rel`` each one matches itself.
BIORED_RELATION_TYPES: tuple[str, ...] = (
    "Association",
    "Positive_Correlation",
    "Negative_Correlation",
    "Bind",
    "Cotreatment",
    "Comparison",
    "Drug_Interaction",
    "Conversion",
)

#: Our relation vocabulary (prompts/extract.v2.md rule 4) -> the BioRED relation types
#: it can match under a ``+rel`` matcher. Fixed from BioRED's type definitions, not
#: fitted to any split: a positive correlation raises the other entity, a negative
#: one lowers it, an association commits to no direction, and Bind/Drug_Interaction
#: are interactions. No v2 verb maps to Cotreatment, Comparison or Conversion, so +rel
#: can never recall those for a v2 run. The v3 labels are added below, each mapping
#: to itself; no v2 run ever emitted one of them, so v2 scores do not move.
RELATION_TYPES: dict[str, frozenset[str]] = {
    "increases": frozenset({"Positive_Correlation"}),
    "activates": frozenset({"Positive_Correlation"}),
    "causes": frozenset({"Positive_Correlation"}),
    "decreases": frozenset({"Negative_Correlation"}),
    "inhibits": frozenset({"Negative_Correlation"}),
    "prevents": frozenset({"Negative_Correlation"}),
    "treats": frozenset({"Negative_Correlation"}),
    "associated_with": frozenset({"Association"}),
    "biomarker_of": frozenset({"Association"}),
    "interacts_with": frozenset({"Bind", "Drug_Interaction"}),
    **{name.casefold(): frozenset({name}) for name in BIORED_RELATION_TYPES},
}


#: ``+rel`` matcher name -> (the pair matcher it extends, one-line definition).
RELATION_MATCHERS: dict[str, tuple[str, str]] = {
    "exact+rel": ("exact", "exact, and the predicate must map to the matched relation's BioRED type"),
    "contains+rel": (
        "contains",
        "contains, and the predicate must map to the matched relation's BioRED type",
    ),
}


def _contains_phrase(term: str, mention: str) -> bool:
    """``mention`` occurs in ``term`` with no word character directly before or after it."""
    return re.search(rf"(?<!\w){re.escape(mention)}(?!\w)", term) is not None


# --------------------------------------------------------------------------- #
# Per-passage scoring
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class PassageScore:
    """Counts for one passage under one matcher. Every rate is built from these."""

    n_candidates: int = 0
    n_candidates_matched: int = 0
    n_pairs: int = 0
    n_pairs_matched: int = 0
    n_relations: int = 0
    n_relations_matched: int = 0
    n_same_entity: int = 0
    n_self_relations_excluded: int = 0


EntityKey = tuple[str, ...]


def score_passage(
    candidates: Sequence[tuple[str, str]],
    relations: Sequence[ReferenceRelation],
    normalize: Normalizer,
    *,
    contains: bool = False,
    predicates: Sequence[str] | None = None,
    relation_types: Mapping[str, frozenset[str]] | None = None,
) -> PassageScore:
    """Score one passage. ``candidates`` are raw ``(subject_surface, object_surface)`` pairs.

    ``contains=True`` is the ``contains`` matcher: a term also hits every entity
    whose mention occurs inside it as a whole-word phrase.

    ``relation_types`` makes it a ``+rel`` matcher: ``predicates[i]`` is candidate
    ``i``'s predicate, and a pair match counts only when that predicate maps to the
    BioRED type of the matched relation. A predicted unit is then (pair, predicate).
    """
    if relation_types is not None and (predicates is None or len(predicates) != len(candidates)):
        raise ValueError("a +rel matcher needs one predicates entry per candidate")
    by_surface: dict[str, set[EntityKey]] = defaultdict(set)
    pairs: list[frozenset[EntityKey]] = []
    types_of: dict[frozenset[EntityKey], set[str]] = defaultdict(set)
    self_excluded = 0
    for rel in relations:
        k1, k2 = tuple(sorted(rel.entity1.ids)), tuple(sorted(rel.entity2.ids))
        if k1 == k2:
            self_excluded += 1
            continue
        for key, entity in ((k1, rel.entity1), (k2, rel.entity2)):
            for mention in entity.mentions:
                norm = normalize(mention)
                if norm:
                    by_surface[norm].add(key)
        pairs.append(frozenset((k1, k2)))
        types_of[frozenset((k1, k2))].add(rel.relation_type)
    distinct_pairs = set(pairs)
    empty: frozenset[EntityKey] = frozenset()

    def allowed_types(predicate: str | None) -> frozenset[str] | None:
        """BioRED types ``predicate`` may match; ``None`` for a pair-only matcher."""
        if relation_types is None or predicate is None:
            return None
        return relation_types.get(predicate, frozenset())

    def hits(term: str) -> set[EntityKey]:
        """Entities a normalised term hits under this matcher."""
        if not term:
            return set()
        found = set(by_surface.get(term, empty))
        if contains:
            for mention, keys in by_surface.items():
                if (
                    len(mention) >= _MIN_CONTAINED_MENTION
                    and mention != term
                    and _contains_phrase(term, mention)
                ):
                    found |= keys
        return found

    def match(ns: str, no: str, allowed: frozenset[str] | None) -> tuple[set[frozenset[EntityKey]], bool]:
        """Relations this normalised (subject, object) matches, and whether it is same-entity."""
        hits_s = hits(ns)
        hits_o = hits(no)
        found: set[frozenset[EntityKey]] = set()
        if ns != no:
            for pair in distinct_pairs:
                a, b = tuple(pair)
                if ((a in hits_s and b in hits_o) or (b in hits_s and a in hits_o)) and (
                    allowed is None or types_of[pair] & allowed
                ):
                    found.add(pair)
        same = not found and bool(ns) and (ns == no or bool(set(hits_s) & set(hits_o)))
        return found, same

    matched_relations: set[frozenset[EntityKey]] = set()
    n_matched = n_same = 0
    predicted: set[tuple[frozenset[str], str | None]] = set()
    for i, (subject, obj) in enumerate(candidates):
        ns, no = normalize(subject), normalize(obj)
        predicate = normalize_predicate(predicates[i]) if relation_types is not None and predicates else None
        predicted.add((frozenset((ns, no)), predicate))
        found, same = match(ns, no, allowed_types(predicate))
        matched_relations |= found
        n_matched += bool(found)
        n_same += same

    n_pairs_matched = 0
    for pair_key, predicate in predicted:
        items = sorted(pair_key)
        ns, no = (items[0], items[-1])
        n_pairs_matched += bool(match(ns, no, allowed_types(predicate))[0])

    return PassageScore(
        n_candidates=len(candidates),
        n_candidates_matched=n_matched,
        n_pairs=len(predicted),
        n_pairs_matched=n_pairs_matched,
        n_relations=len(pairs),
        n_relations_matched=sum(p in matched_relations for p in pairs),
        n_same_entity=n_same,
        n_self_relations_excluded=self_excluded,
    )


# --------------------------------------------------------------------------- #
# Aggregation and bootstrap
# --------------------------------------------------------------------------- #
RATES = ("triple_precision", "pair_precision", "relation_recall", "f1")


def _sum(scores: Sequence[PassageScore]) -> PassageScore:
    return PassageScore(**{f.name: sum(getattr(s, f.name) for s in scores) for f in fields(PassageScore)})


def _ratio(num: int, den: int) -> float | None:
    return num / den if den else None


def metrics(scores: Sequence[PassageScore]) -> dict[str, float | None]:
    """Micro-averaged rates over passages. ``None`` where the denominator is zero."""
    t = _sum(scores)
    precision = _ratio(t.n_pairs_matched, t.n_pairs)
    recall = _ratio(t.n_relations_matched, t.n_relations)
    f1: float | None = None
    if precision is not None and recall is not None:
        f1 = 0.0 if precision + recall == 0 else 2 * precision * recall / (precision + recall)
    return {
        "triple_precision": _ratio(t.n_candidates_matched, t.n_candidates),
        "pair_precision": precision,
        "relation_recall": recall,
        "f1": f1,
    }


def bootstrap_indices(n_passages: int, resamples: int, seed: int) -> list[list[int]]:
    """Resampled passage index lists. Deterministic in ``seed``; shared across matchers."""
    if n_passages == 0:
        return []
    rng = random.Random(seed)
    return [[rng.randrange(n_passages) for _ in range(n_passages)] for _ in range(resamples)]


def percentile(sorted_values: Sequence[float], q: float) -> float:
    """Linear-interpolation percentile (numpy's default) of an already-sorted sequence."""
    if not sorted_values:
        raise ValueError("percentile of an empty sequence")
    pos = q * (len(sorted_values) - 1)
    lo, hi = math.floor(pos), math.ceil(pos)
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (pos - lo)


def bootstrap_cis(
    scores: Sequence[PassageScore], indices: Sequence[Sequence[int]], confidence: float = CONFIDENCE
) -> dict[str, tuple[float | None, float | None, int]]:
    """Percentile CI per rate: ``(low, high, n_valid_resamples)``.

    A resample whose denominator is zero (e.g. every drawn passage had no
    candidates) has no defined rate and is skipped, not counted as 0.
    """
    samples: dict[str, list[float]] = {name: [] for name in RATES}
    for draw in indices:
        for name, value in metrics([scores[i] for i in draw]).items():
            if value is not None:
                samples[name].append(value)
    alpha = (1 - confidence) / 2
    out: dict[str, tuple[float | None, float | None, int]] = {}
    for name, values in samples.items():
        if not values:
            out[name] = (None, None, 0)
            continue
        values.sort()
        out[name] = (percentile(values, alpha), percentile(values, 1 - alpha), len(values))
    return out


# --------------------------------------------------------------------------- #
# Run-level entrypoint
# --------------------------------------------------------------------------- #
NOTES = [
    "Pair matchers (exact, relaxed, contains) ignore the predicate: a triple counts if its subject "
    "and object match the two entities of any BioRED relation in the same abstract, in either order.",
    "+rel matchers also require the predicate to map to that relation's BioRED type (relation_types). "
    "No extract.v2 verb maps to Cotreatment, Comparison or Conversion, so +rel never recalls those "
    "for a v2 run; extract.v3 uses the BioRED type names themselves.",
    "BioRED misses some true relations, so precision is a lower bound.",
    "BioRED relations are document-level; the two entities can sit in different sentences.",
    "Mention matching is surface-only, against the entity's mention strings in that abstract; "
    "no ontology IDs or linking are used.",
    "The contains matcher is lenient (a phrase like 'residual ARSA activity' hits the gene ARSA): "
    "read it as an upper bound next to exact, not as the headline number.",
    "Embedding matcher not implemented yet (out of scope for this version).",
    "scored_set 'kept': a run with judges is scored on its output only, attempt-0 passes plus accepted "
    "retries; rejected attempts are not output. scored_set 'all': no judges ran, every row is output.",
]


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 6)


def _require_int(value: object, where: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{where} must be an integer, got {value!r}")
    return value


def _load_run(run_dir: Path) -> tuple[str, str, str, int, int]:
    config_path = run_dir / "config.json"
    if not config_path.is_file():
        raise FileNotFoundError(f"{run_dir} is not a run directory (missing config.json)")
    record: dict[str, Any] = orjson.loads(config_path.read_bytes())
    cfg = record.get("config", {})
    run_cfg = cfg.get("run", {})
    split = run_cfg.get("split")
    if not isinstance(split, str):
        raise ValueError(f"{config_path}: config.run.split is missing")
    seed = _require_int(run_cfg.get("seed"), f"{config_path}: config.run.seed")
    resamples = _require_int(
        (cfg.get("eval") or {}).get("bootstrap_resamples", DEFAULT_RESAMPLES),
        f"{config_path}: config.eval.bootstrap_resamples",
    )
    if resamples < 1:
        raise ValueError(f"{config_path}: config.eval.bootstrap_resamples must be >= 1")
    return str(record.get("run_id", "")), str(record.get("config_hash", "")), split, seed, resamples


def _kept(run_dir: Path, rows: list[Candidate]) -> tuple[list[Candidate], str]:
    """The triples a run output, and which set that is (``"kept"`` or ``"all"``).

    A run without judges outputs every row. A judged run (it has
    ``trajectories.jsonl``) outputs its first-try passes plus each chain's accepted
    retry; a rejected attempt is not output, even when it happens to be right.
    Cross-checked against ``results.json``'s ``n_final_accepted`` when present.
    """
    trajectories = run_dir / _TRAJECTORIES_FILENAME
    if not trajectories.is_file():
        return rows, "all"
    roots: set[str] = set()
    accepted: set[str] = set()
    with trajectories.open("r", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                chain = orjson.loads(line)
                if chain.get("root_cand_id"):
                    roots.add(chain["root_cand_id"])
                if chain.get("accepted_cand_id"):
                    accepted.add(chain["accepted_cand_id"])
    # A first try is either an attempt-0 row or, after a malformed passage was
    # re-asked, an attempt-1 row with no ``retry_of``. It is kept unless it failed
    # and became a chain's root; a retry of a candidate is kept only if accepted.
    kept = [c for c in rows if (c.retry_of is None and c.cand_id not in roots) or c.cand_id in accepted]
    results_path = run_dir / "results.json"
    if results_path.is_file():
        expected = orjson.loads(results_path.read_bytes()).get("n_final_accepted")
        if isinstance(expected, int) and expected != len(kept):
            raise ValueError(
                f"{run_dir}: rebuilt {len(kept)} kept triples from {_TRAJECTORIES_FILENAME}, "
                f"but results.json says n_final_accepted={expected}"
            )
    return kept, "kept"


def score_run(run_dir: Path, data_root: Path) -> dict[str, Any]:
    """Read a run's kept candidates + config and BioRED's reference relations; return the report."""
    run_dir, data_root = Path(run_dir), Path(data_root)
    run_id, cfg_hash, split, seed, resamples = _load_run(run_dir)

    splits: dict[str, Any] = orjson.loads((data_root / SPLITS_FILE).read_bytes())
    split_ids = splits.get(split)
    if not isinstance(split_ids, list):
        raise ValueError(f"split {split!r} not found in {data_root / SPLITS_FILE}")

    candidates_path = run_dir / "candidates.jsonl"
    rows: list[Candidate] = []
    if candidates_path.is_file():
        for row in read_rows(candidates_path, table="candidates"):
            assert isinstance(row, Candidate)
            if run_id and row.run_id != run_id:
                raise ValueError(f"{candidates_path}: row from run {row.run_id}, expected {run_id}")
            rows.append(row)
    candidates, scored_set = _kept(run_dir, rows)

    by_passage: dict[str, list[tuple[str, str]]] = defaultdict(list)
    predicates: dict[str, list[str]] = defaultdict(list)
    for cand in candidates:
        by_passage[cand.passage_id].append((cand.subject.surface, cand.object.surface))
        predicates[cand.passage_id].append(cand.predicate.surface)
    passage_ids = sorted(set(split_ids) | set(by_passage))
    wanted = set(passage_ids)

    relations: dict[str, list[ReferenceRelation]] = defaultdict(list)
    with (data_root / REFERENCE_FILE).open("r", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                rel = ReferenceRelation.model_validate(orjson.loads(line))
                if rel.passage_id in wanted:
                    relations[rel.passage_id].append(rel)

    indices = bootstrap_indices(len(passage_ids), resamples, seed)
    specs: list[tuple[str, Normalizer, bool, str, Mapping[str, frozenset[str]] | None]] = [
        (name, normalize, contains, definition, None)
        for name, (normalize, contains, definition) in MATCHERS.items()
    ]
    for name, (base, definition) in RELATION_MATCHERS.items():
        normalize, contains, _ = MATCHERS[base]
        specs.append((name, normalize, contains, definition, RELATION_TYPES))
    per_matcher: dict[str, Any] = {}
    for name, normalize, contains, definition, relation_types in specs:
        scores = [
            score_passage(
                by_passage[p],
                relations[p],
                normalize,
                contains=contains,
                predicates=predicates[p] if relation_types is not None else None,
                relation_types=relation_types,
            )
            for p in passage_ids
        ]
        total, point, cis = _sum(scores), metrics(scores), bootstrap_cis(scores, indices)
        counts = {
            "triple_precision": (total.n_candidates_matched, total.n_candidates),
            "pair_precision": (total.n_pairs_matched, total.n_pairs),
            "relation_recall": (total.n_relations_matched, total.n_relations),
        }
        entry: dict[str, Any] = {"definition": definition}
        for rate in RATES:
            low, high, valid = cis[rate]
            entry[rate] = {
                "value": _round(point[rate]),
                "ci_low": _round(low),
                "ci_high": _round(high),
                "valid_resamples": valid,
            }
            if rate in counts:
                entry[rate]["matched"], entry[rate]["total"] = counts[rate]
        entry["n_same_entity"] = total.n_same_entity
        per_matcher[name] = entry

    attempts = Counter(c.attempt_index for c in candidates)
    return {
        "metric": METRIC_VERSION,
        "run_id": run_id,
        "config_hash": cfg_hash,
        "split": split,
        "n_passages": len(passage_ids),
        "n_passages_with_no_candidates": sum(1 for p in passage_ids if not by_passage[p]),
        "n_passages_outside_split": len(set(by_passage) - set(split_ids)),
        "n_passages_without_reference_relations": sum(1 for p in passage_ids if not relations[p]),
        "scored_set": scored_set,
        "n_candidate_rows": len(rows),
        "n_candidates": len(candidates),
        "n_candidates_by_attempt": {str(k): attempts[k] for k in sorted(attempts)},
        "candidates_file_present": candidates_path.is_file(),
        "n_reference_relations": sum(len(relations[p]) for p in passage_ids),
        "n_self_relations_excluded": sum(
            1 for p in passage_ids for r in relations[p] if sorted(r.entity1.ids) == sorted(r.entity2.ids)
        ),
        "bootstrap": {
            "unit": "passage",
            "method": "percentile",
            "confidence": CONFIDENCE,
            "resamples": resamples,
            "seed": seed,
        },
        "matchers": per_matcher,
        "relation_types": {predicate: sorted(types) for predicate, types in RELATION_TYPES.items()},
        "matchers_not_implemented": {"embedding": "out of scope for now"},
        "notes": NOTES,
    }


def write_report(run_dir: Path, report: Mapping[str, object], *, force: bool = False) -> Path:
    """Write ``RUN_DIR/eval_pair_match.json`` atomically. Refuses to overwrite unless ``force``."""
    path = Path(run_dir) / OUTPUT_FILENAME
    if path.exists() and not force:
        raise FileExistsError(f"{path} already exists; pass --force to overwrite it")
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("wb") as fh:
        fh.write(orjson.dumps(report, option=orjson.OPT_INDENT_2))
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)
    return path


def _cell(entry: Mapping[str, Any]) -> str:
    if entry["value"] is None:
        return "n/a"
    ci = "" if entry["ci_low"] is None else f" [{entry['ci_low']:.3f}, {entry['ci_high']:.3f}]"
    return f"{entry['value']:.3f}{ci}"


def format_summary(report: Mapping[str, Any]) -> str:
    """A compact plain-text table for stdout."""
    lines = [
        f"{report['metric']}  run={report['run_id']}  split={report['split']}",
        f"passages={report['n_passages']} (no candidates: {report['n_passages_with_no_candidates']})  "
        f"candidates={report['n_candidates']} ({report['scored_set']} of {report['n_candidate_rows']} rows)  "
        f"reference relations={report['n_reference_relations']}",
        f"95% CI: percentile bootstrap over passages, {report['bootstrap']['resamples']} resamples",
        "",
        f"{'matcher':<13}{'triple_P':<24}{'pair_P':<24}{'recall':<24}{'F1':<24}same_entity",
    ]
    for name, entry in report["matchers"].items():
        cells = "".join(f"{_cell(entry[rate]):<24}" for rate in RATES)
        lines.append(f"{name:<13}{cells}{entry['n_same_entity']}")
    return "\n".join(lines)
