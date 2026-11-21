"""Schema-aware triple verifier — (Candidate, T-Box) → Verdict.

FR-5: validate each candidate triple against the target ontology before the
graph layer commits it. Emits a specific, machine-readable ReasonCode on every
failure (FR-5.3). Supports UMLS-derived and Wikidata-derived schemas via one
constraint interface (FR-5.4).

ADR-007 boundary (NON-NEGOTIABLE):
  This module MUST NOT import forbidden evaluation packages or read any
  ground-truth reference paths. Ground truth is never a parameter,
  never a log field, never a default. The only inputs are a Candidate (the
  extraction system's output) and a ConstraintSet (the T-Box schema).

Allowed inputs at verify time:
  - The source passage text (via Candidate.span_text)
  - The ontology schema (ConstraintSet, loaded from the YAML T-Box)
  - The trained detector's output (Verdict from detect/, if forwarded)
Forbidden inputs:
  - Gold triples, evaluation KG instance facts, test split, in any form.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from typing import Final, Literal

from verikg.common.reasons import ReasonCode
from verikg.common.schemas import Candidate, Verdict
from verikg.verify.constraint_loader import ConstraintSet, Shape

# Versioned verifier ID embedded in every Verdict row.
VERIFIER_ID: Final[str] = "verify.shacl.v1"

_Decision = Literal["pass", "fail", "abstain"]


class SchemaVerifier:
    """Verify candidates against a declarative YAML constraint set (ADR-005).

    Stateful within a session for cardinality checking: tracks which
    ``cand_id`` first claimed each ``(subject_uri_or_surface, predicate)``
    slot for a functional relation. Call ``reset_session()`` between
    independent document batches.

    Retry-safe by construction: a candidate's own retry lineage (traced via
    ``Candidate.retry_of``) never trips a cardinality violation against
    itself. ADR-006 defines "no-change" (the retry returns an equivalent
    triple) as a legitimate termination condition — the verifier must not
    treat that resubmission as a second, competing claim on the same slot.
    Only a *different* lineage claiming the same functional slot is a
    genuine violation.

    Thread-safety: one instance per thread / coroutine (not re-entrant).
    """

    def __init__(
        self,
        constraint_set: ConstraintSet,
        verifier_id: str = VERIFIER_ID,
    ) -> None:
        self._cs = constraint_set
        self._verifier_id = verifier_id
        # Cardinality state: (subject_key, predicate) -> cand_id that first
        # claimed the slot, PLUS the full retry lineage (set of cand_ids)
        # that claim traces back through, so a later attempt in the same
        # lineage is recognised as "the same claim", not a new one.
        self._functional_seen: dict[tuple[str, str], str] = {}
        self._lineage: dict[str, set[str]] = {}
        # Pre-index shapes by (target_relation, constraint_type) for O(1) lookup.
        self._domain_shapes: dict[str, list[Shape]] = {}
        self._range_shapes: dict[str, list[Shape]] = {}
        self._cardinality_shapes: dict[str, list[Shape]] = {}
        for shape in self._cs.shapes:
            if shape.constraint == "domain":
                self._domain_shapes.setdefault(shape.target_relation, []).append(shape)
            elif shape.constraint == "range":
                self._range_shapes.setdefault(shape.target_relation, []).append(shape)
            elif shape.constraint == "cardinality":
                self._cardinality_shapes.setdefault(shape.target_relation, []).append(shape)
            # entity_type shapes handled inline in _check_entity_types

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def verify(self, candidate: Candidate) -> Verdict:
        """Validate a single candidate against the constraint set.

        Checks are evaluated in order; the first failure short-circuits and
        returns a Verdict with a specific reason_code and a detail string
        suitable for feeding into a retry prompt.

        Returns Verdict with decision='pass' when all checks succeed.
        """
        # 1. Entity-type validity (FR-5.1)
        if (v := self._check_entity_types(candidate)) is not None:
            return v

        # 2. Relation known in schema (FR-5.1)
        predicate = candidate.predicate.surface
        if predicate not in self._cs.known_relations:
            detail = (
                f"Predicate '{predicate}' is not defined in the constraint set "
                f"(schema_version={self._cs.meta.schema_version}). "
                "This is often a paraphrase of a valid relation — retry with a canonical form."
            )
            return self._make_verdict(candidate, "fail", ReasonCode.RELATION_UNKNOWN, detail)

        # 3. Domain check (FR-5.1)
        if (v := self._check_domain(candidate, predicate)) is not None:
            return v

        # 4. Range check (FR-5.1)
        if (v := self._check_range(candidate, predicate)) is not None:
            return v

        # 5. Cardinality check (FR-5.1)
        if (v := self._check_cardinality(candidate, predicate)) is not None:
            return v

        # All checks passed — record this triple's subject for future cardinality.
        self._record_functional(candidate, predicate)
        return self._make_verdict(candidate, "pass", score=1.0)

    def reset_session(self) -> None:
        """Clear per-session cardinality state. Call between independent runs."""
        self._functional_seen.clear()
        self._lineage.clear()

    # ------------------------------------------------------------------
    # Private check methods — each returns None on pass, Verdict on fail.
    # ------------------------------------------------------------------

    def _check_entity_types(self, candidate: Candidate) -> Verdict | None:
        known = self._cs.class_names
        for role, term in (("subject", candidate.subject), ("object", candidate.object)):
            if term.type is not None and term.type not in known:
                detail = (
                    f"The {role} entity type '{term.type}' "
                    f"(surface='{term.surface}') is not defined in the ontology "
                    f"(schema_version={self._cs.meta.schema_version}). "
                    "Retry using one of the recognised class names."
                )
                return self._make_verdict(candidate, "fail", ReasonCode.ENTITY_TYPE_INVALID, detail)
        return None

    def _check_domain(self, candidate: Candidate, predicate: str) -> Verdict | None:
        shapes = self._domain_shapes.get(predicate, [])
        if not shapes:
            return None  # no domain constraint declared → pass
        subj_type = candidate.subject.type
        for shape in shapes:
            if subj_type in shape.allowed_types:
                return None  # satisfied
        allowed = sorted({t for s in shapes for t in s.allowed_types})
        detail = (
            f"Relation '{predicate}' requires a subject type in {allowed}; "
            f"got '{subj_type}' for entity '{candidate.subject.surface}'. "
            "Check that the subject entity is correctly typed before retrying."
        )
        return self._make_verdict(candidate, "fail", ReasonCode.DOMAIN_VIOLATION, detail)

    def _check_range(self, candidate: Candidate, predicate: str) -> Verdict | None:
        shapes = self._range_shapes.get(predicate, [])
        if not shapes:
            return None  # no range constraint declared → pass
        obj_type = candidate.object.type
        for shape in shapes:
            if obj_type in shape.allowed_types:
                return None  # satisfied
        allowed = sorted({t for s in shapes for t in s.allowed_types})
        detail = (
            f"Relation '{predicate}' requires an object type in {allowed}; "
            f"got '{obj_type}' for entity '{candidate.object.surface}'. "
            "Check that the object entity is correctly typed before retrying."
        )
        return self._make_verdict(candidate, "fail", ReasonCode.RANGE_VIOLATION, detail)

    def _check_cardinality(self, candidate: Candidate, predicate: str) -> Verdict | None:
        shapes = self._cardinality_shapes.get(predicate, [])
        for shape in shapes:
            if shape.max_count == 1:
                subj_key = candidate.subject.uri or candidate.subject.surface
                key = (subj_key, predicate)
                claimant = self._functional_seen.get(key)
                if claimant is None:
                    continue  # slot open
                if self._is_same_lineage(candidate, claimant):
                    continue  # this candidate's own retry chain already holds the slot
                detail = (
                    f"Relation '{predicate}' is declared functional (maxCount=1) "
                    f"for subject '{candidate.subject.surface}', but a triple with "
                    "this subject and predicate was already committed in this session "
                    "by a different extraction attempt. "
                    "Retry by confirming which object value is correct."
                )
                return self._make_verdict(candidate, "fail", ReasonCode.CARDINALITY_VIOLATION, detail)
        return None

    def _is_same_lineage(self, candidate: Candidate, claimant_cand_id: str) -> bool:
        """True if ``candidate`` is a retry of (or is) the candidate that first
        claimed a functional slot.

        Walks the retry lineage recorded for the claimant. A candidate's
        ``retry_of`` points at its immediate parent (FR-2 / schemas.py); the
        lineage set accumulated in ``_record_functional`` holds every cand_id
        in that chain, so a grandchild retry is still recognised correctly.
        """
        if candidate.cand_id == claimant_cand_id:
            return True
        lineage = self._lineage.get(claimant_cand_id, set())
        return candidate.retry_of in lineage or candidate.retry_of == claimant_cand_id

    def _record_functional(self, candidate: Candidate, predicate: str) -> None:
        """Mark this (subject, predicate) pair as seen for functional relations.

        If the slot is already held by this candidate's own lineage (a
        no-change retry that re-passed verification), the claimant and
        lineage are extended rather than treated as a fresh claim.
        """
        shapes = self._cardinality_shapes.get(predicate, [])
        for shape in shapes:
            if shape.max_count == 1:
                subj_key = candidate.subject.uri or candidate.subject.surface
                key = (subj_key, predicate)
                existing_claimant = self._functional_seen.get(key)
                if existing_claimant is not None and self._is_same_lineage(candidate, existing_claimant):
                    # Extend the existing lineage; the original claimant stays
                    # on record so future retries in this chain keep matching.
                    self._lineage.setdefault(existing_claimant, {existing_claimant}).add(candidate.cand_id)
                else:
                    self._functional_seen[key] = candidate.cand_id
                    self._lineage[candidate.cand_id] = {candidate.cand_id}
                    if candidate.retry_of is not None:
                        self._lineage[candidate.cand_id].add(candidate.retry_of)

    # ------------------------------------------------------------------
    # Verdict construction helper
    # ------------------------------------------------------------------

    def _make_verdict(
        self,
        candidate: Candidate,
        decision: _Decision,
        reason_code: ReasonCode | None = None,
        detail: str | None = None,
        score: float | None = None,
    ) -> Verdict:
        ts = datetime.now(tz=UTC)
        # verdict_id: deterministic prefix, then 32 hex chars (fits vdt: pattern)
        raw_id = f"{candidate.cand_id}:{self._verifier_id}:{ts.isoformat()}"
        verdict_id = "vdt:" + hashlib.sha256(raw_id.encode()).hexdigest()[:32]
        return Verdict(
            verdict_id=verdict_id,
            cand_id=candidate.cand_id,
            verifier_id=self._verifier_id,
            decision=decision,
            score=score,
            reason_code=reason_code,
            detail=detail,
            ts=ts,
        )
