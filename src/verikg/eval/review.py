"""Per-triple gold flags for the dashboard's review view (FR-10).

``score_run`` reports one number per matcher. A reviewer also wants to see
*which* triples matched and *which* reference relations were missed. This
module writes that, per run, to ``runs/<run_id>/review_gold.json``.

Two rules:

* **Never for a held-out split.** A test run is refused (ADR-007). Its aggregate
  numbers are already reported; browsing its gold one triple at a time is how
  test leaks into decisions.
* **Eval owns it.** ``verikg.api`` may not import this package (leakage lint).
  It only reads the JSON this writes, the same way it reads
  ``eval_pair_match.json``.

The matcher is ``exact`` and its ``exact+rel`` twin, the headline matchers.
Flags use :func:`score_passage` one triple (or one relation) at a time, so they
agree with ``eval_pair_match.json`` by construction.
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any

import orjson

from verikg.common.jsonl import read_rows
from verikg.common.schemas import Candidate
from verikg.eval.pair_match import MATCHERS, RELATION_TYPES, _kept, _load_run, score_passage
from verikg.ingest.biored import REFERENCE_FILE, SPLITS_FILE, ReferenceRelation

__all__ = ["HELD_OUT_SPLITS", "REVIEW_FILENAME", "REVIEW_VERSION", "review_run", "write_review"]

REVIEW_VERSION = "review_gold.v1"
REVIEW_FILENAME = "review_gold.json"
#: Splits whose gold is never exported for browsing (ADR-007).
HELD_OUT_SPLITS = frozenset({"test"})


def _entity(rel_entity: Any) -> dict[str, Any]:
    return {"type": rel_entity.type, "mentions": list(rel_entity.mentions)}


def review_run(run_dir: Path, data_root: Path) -> dict[str, Any]:
    """Gold flags for every candidate row and every reference relation of a run."""
    run_dir, data_root = Path(run_dir), Path(data_root)
    run_id, _, split, _, _ = _load_run(run_dir)
    if split in HELD_OUT_SPLITS:
        raise ValueError(f"{run_dir}: split {split!r} is held out; its gold is not exported (ADR-007)")

    rows: list[Candidate] = []
    candidates_path = run_dir / "candidates.jsonl"
    if candidates_path.is_file():
        for row in read_rows(candidates_path, table="candidates"):
            assert isinstance(row, Candidate)
            rows.append(row)
    kept, scored_set = _kept(run_dir, rows)

    splits: dict[str, Any] = orjson.loads((data_root / SPLITS_FILE).read_bytes())
    # Same universe as score_run: the split's passages plus any a candidate cites.
    wanted = set(splits.get(split) or []) | {c.passage_id for c in rows}
    relations: dict[str, list[ReferenceRelation]] = defaultdict(list)
    with (data_root / REFERENCE_FILE).open("r", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                rel = ReferenceRelation.model_validate(orjson.loads(line))
                if rel.passage_id in wanted:
                    relations[rel.passage_id].append(rel)

    normalize, contains, _ = MATCHERS["exact"]
    flags: dict[str, dict[str, bool]] = {}
    for c in rows:
        rels = relations[c.passage_id]
        pair = [(c.subject.surface, c.object.surface)]
        flags[c.cand_id] = {
            "exact": score_passage(pair, rels, normalize, contains=contains).n_candidates_matched == 1,
            "exact+rel": score_passage(
                pair,
                rels,
                normalize,
                contains=contains,
                predicates=[c.predicate.surface],
                relation_types=RELATION_TYPES,
            ).n_candidates_matched
            == 1,
        }

    kept_pairs: dict[str, list[tuple[str, str]]] = defaultdict(list)
    all_pairs: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for c in kept:
        kept_pairs[c.passage_id].append((c.subject.surface, c.object.surface))
    for c in rows:
        all_pairs[c.passage_id].append((c.subject.surface, c.object.surface))

    per_passage: dict[str, list[dict[str, Any]]] = {}
    for pid in sorted(relations):
        out = []
        for rel in relations[pid]:
            self_rel = sorted(rel.entity1.ids) == sorted(rel.entity2.ids)
            found_kept = found_any = False
            if not self_rel:
                found_kept = score_passage(kept_pairs[pid], [rel], normalize).n_relations_matched == 1
                found_any = score_passage(all_pairs[pid], [rel], normalize).n_relations_matched == 1
            out.append(
                {
                    "relation_type": rel.relation_type,
                    "novelty": rel.novelty,
                    "entity1": _entity(rel.entity1),
                    "entity2": _entity(rel.entity2),
                    "self_relation": self_rel,
                    "found": found_kept,
                    "found_by_any_attempt": found_any,
                }
            )
        per_passage[pid] = out

    return {
        "metric": REVIEW_VERSION,
        "run_id": run_id,
        "split": split,
        "matcher": "exact",
        "scored_set": scored_set,
        "note": (
            "Per-triple gold flags under the exact pair matcher and its exact+rel twin. "
            "'found' = matched by the run's output; 'found_by_any_attempt' also counts "
            "rejected attempts. Self-relations cannot be matched and are flagged. "
            "BioRED annotators miss true relations: no match is not proof of a hallucination."
        ),
        "candidates": flags,
        "relations": per_passage,
    }


def write_review(run_dir: Path, review: dict[str, Any]) -> Path:
    path = Path(run_dir) / REVIEW_FILENAME
    path.write_bytes(orjson.dumps(review, option=orjson.OPT_INDENT_2 | orjson.OPT_SORT_KEYS))
    return path
