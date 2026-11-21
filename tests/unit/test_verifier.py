"""Unit tests for verify/validator.py (FR-5).

Tests: every reason code in the verify partition fires under the right
conditions; pass verdict when all constraints are satisfied; cardinality state
management; and the critical invariant that verify/ never emits text-side codes
(NO_SPAN_SUPPORT, SPAN_UNRESOLVABLE, MALFORMED).

No gold imports, no ground truth — ADR-007 boundary is maintained by construction.
"""

from __future__ import annotations

import re
import textwrap
from datetime import UTC, datetime
from pathlib import Path

import pytest

from verikg.common.reasons import REASON_EMITTER, ReasonCode
from verikg.common.schemas import Candidate, Term
from verikg.verify.constraint_loader import ConstraintSet, load_constraint_set
from verikg.verify.validator import VERIFIER_ID, SchemaVerifier

# ---------------------------------------------------------------------------
# Shared constraint set fixture
# ---------------------------------------------------------------------------

_CONSTRAINT_YAML = textwrap.dedent("""\
    meta:
      schema_version: "test.v1"
      tbox_source: "Test"
      issued: "2026-09-11"
    classes:
      - name: Drug
        uri_prefix: "UMLS:T121"
      - name: Disease
        uri_prefix: "UMLS:T047"
      - name: Gene
        uri_prefix: "UMLS:T028"
    shapes:
      - id: "t:treats-domain"
        targetRelation: "treats"
        constraint: "domain"
        allowedTypes: [Drug]
        maxCount: null
        reason_code: "DOMAIN_VIOLATION"
      - id: "t:treats-range"
        targetRelation: "treats"
        constraint: "range"
        allowedTypes: [Disease]
        maxCount: null
        reason_code: "RANGE_VIOLATION"
      - id: "t:inhibits-domain"
        targetRelation: "inhibits"
        constraint: "domain"
        allowedTypes: [Drug, Gene]
        maxCount: null
        reason_code: "DOMAIN_VIOLATION"
      - id: "t:inhibits-range"
        targetRelation: "inhibits"
        constraint: "range"
        allowedTypes: [Gene]
        maxCount: null
        reason_code: "RANGE_VIOLATION"
      - id: "t:func-cardinality"
        targetRelation: "has_single_target"
        constraint: "cardinality"
        allowedTypes: []
        maxCount: 1
        reason_code: "CARDINALITY_VIOLATION"
      - id: "t:func-domain"
        targetRelation: "has_single_target"
        constraint: "domain"
        allowedTypes: [Drug]
        maxCount: null
        reason_code: "DOMAIN_VIOLATION"
      - id: "t:func-range"
        targetRelation: "has_single_target"
        constraint: "range"
        allowedTypes: [Gene]
        maxCount: null
        reason_code: "RANGE_VIOLATION"
""")

_RUN_ID = "run_2026_09_11_ab1234"
_CFG_HASH = "cfg:deadbeef"


@pytest.fixture()
def cs(tmp_path: Path) -> ConstraintSet:
    p = tmp_path / "c.yaml"
    p.write_text(_CONSTRAINT_YAML, encoding="utf-8")
    return load_constraint_set(p)


@pytest.fixture()
def verifier(cs: ConstraintSet) -> SchemaVerifier:
    return SchemaVerifier(cs)


# ---------------------------------------------------------------------------
# Candidate factory
# ---------------------------------------------------------------------------

_CAND_COUNTER = 0


def _make_cand(
    subj_surface: str = "aspirin",
    subj_type: str | None = "Drug",
    pred_surface: str = "treats",
    obj_surface: str = "headache",
    obj_type: str | None = "Disease",
    subj_uri: str | None = "UMLS:C0004057",
    attempt_index: int = 0,
    retry_of: str | None = None,
    cand_id: str | None = None,
) -> Candidate:
    global _CAND_COUNTER
    _CAND_COUNTER += 1
    import hashlib

    if cand_id is None:
        payload = (
            f"psg:test:001\x00{subj_surface}\x00{pred_surface}\x00{obj_surface}"
            f"\x00{_RUN_ID}\x00{_CAND_COUNTER}"
        )
        cand_id = "cand:" + hashlib.sha256(payload.encode()).hexdigest()
    return Candidate(
        cand_id=cand_id,
        passage_id="psg:test:001",
        run_id=_RUN_ID,
        config_hash=_CFG_HASH,
        attempt_index=attempt_index,
        subject=Term(surface=subj_surface, uri=subj_uri, type=subj_type),
        predicate=Term(surface=pred_surface, uri=None, type=None),
        object=Term(surface=obj_surface, uri=None, type=obj_type),
        span_start=0,
        span_end=len(f"{subj_surface} {pred_surface} {obj_surface}"),
        span_text=f"{subj_surface} {pred_surface} {obj_surface}",
        span_match_score=0.9,
        model_id="test-model-v1",
        prompt_id=f"test.v1#sha256:{'a' * 64}",
        raw_response_ref=f"cache:sha256:{'b' * 64}",
        retry_of=retry_of,
        triggering_reason=None,
        created_at=datetime.now(tz=UTC),
    )


# ---------------------------------------------------------------------------
# Pass verdict
# ---------------------------------------------------------------------------


def test_pass_when_all_constraints_satisfied(verifier: SchemaVerifier) -> None:
    cand = _make_cand()
    verdict = verifier.verify(cand)
    assert verdict.decision == "pass"
    assert verdict.reason_code is None
    assert verdict.score == 1.0


def test_pass_verdict_has_correct_verifier_id(verifier: SchemaVerifier) -> None:
    verdict = verifier.verify(_make_cand())
    assert verdict.verifier_id == VERIFIER_ID


def test_pass_verdict_id_matches_pattern(verifier: SchemaVerifier) -> None:
    verdict = verifier.verify(_make_cand())
    assert re.match(r"^vdt:[A-Za-z0-9_.:-]+$", verdict.verdict_id)


def test_pass_verdict_cand_id_matches_input(verifier: SchemaVerifier) -> None:
    cand = _make_cand()
    verdict = verifier.verify(cand)
    assert verdict.cand_id == cand.cand_id


# ---------------------------------------------------------------------------
# ENTITY_TYPE_INVALID
# ---------------------------------------------------------------------------


def test_entity_type_invalid_for_unknown_subject_type(verifier: SchemaVerifier) -> None:
    cand = _make_cand(subj_type="Concept")  # "Concept" not in classes
    verdict = verifier.verify(cand)
    assert verdict.decision == "fail"
    assert verdict.reason_code == ReasonCode.ENTITY_TYPE_INVALID


def test_entity_type_invalid_for_unknown_object_type(verifier: SchemaVerifier) -> None:
    cand = _make_cand(obj_type="SomeRandomType")
    verdict = verifier.verify(cand)
    assert verdict.decision == "fail"
    assert verdict.reason_code == ReasonCode.ENTITY_TYPE_INVALID


def test_none_type_passes_entity_check(verifier: SchemaVerifier) -> None:
    """None type means type unknown — should not be rejected as ENTITY_TYPE_INVALID."""
    cand = _make_cand(subj_type=None, obj_type=None)
    verdict = verifier.verify(cand)
    # With None types, entity check passes; but domain/range checks may also
    # pass since None is not in the allowed types list — expect DOMAIN_VIOLATION.
    assert verdict.decision == "fail"
    assert verdict.reason_code == ReasonCode.DOMAIN_VIOLATION  # None ∉ [Drug]


# ---------------------------------------------------------------------------
# RELATION_UNKNOWN
# ---------------------------------------------------------------------------


def test_relation_unknown_for_unknown_predicate(verifier: SchemaVerifier) -> None:
    cand = _make_cand(pred_surface="frobnitz")
    verdict = verifier.verify(cand)
    assert verdict.decision == "fail"
    assert verdict.reason_code == ReasonCode.RELATION_UNKNOWN


def test_relation_unknown_detail_is_useful(verifier: SchemaVerifier) -> None:
    cand = _make_cand(pred_surface="unknownRelation")
    verdict = verifier.verify(cand)
    assert verdict.detail is not None
    assert "unknownRelation" in verdict.detail


# ---------------------------------------------------------------------------
# DOMAIN_VIOLATION
# ---------------------------------------------------------------------------


def test_domain_violation_when_subject_type_wrong(verifier: SchemaVerifier) -> None:
    # "treats" requires subject in [Drug]; Disease is wrong domain.
    cand = _make_cand(subj_type="Disease", obj_type="Disease")
    verdict = verifier.verify(cand)
    assert verdict.decision == "fail"
    assert verdict.reason_code == ReasonCode.DOMAIN_VIOLATION


def test_domain_violation_detail_mentions_allowed_types(verifier: SchemaVerifier) -> None:
    cand = _make_cand(subj_type="Gene", obj_type="Disease")  # Gene not in domain of treats
    verdict = verifier.verify(cand)
    assert verdict.reason_code == ReasonCode.DOMAIN_VIOLATION
    assert verdict.detail is not None
    assert "Drug" in verdict.detail  # allowed type mentioned


# ---------------------------------------------------------------------------
# RANGE_VIOLATION
# ---------------------------------------------------------------------------


def test_range_violation_when_object_type_wrong(verifier: SchemaVerifier) -> None:
    # "treats" requires object in [Disease]; Gene is wrong range.
    cand = _make_cand(obj_type="Gene")
    verdict = verifier.verify(cand)
    assert verdict.decision == "fail"
    assert verdict.reason_code == ReasonCode.RANGE_VIOLATION


def test_range_violation_detail_mentions_allowed_types(verifier: SchemaVerifier) -> None:
    cand = _make_cand(obj_type="Drug")  # Drug not in range of treats
    verdict = verifier.verify(cand)
    assert verdict.reason_code == ReasonCode.RANGE_VIOLATION
    assert verdict.detail is not None
    assert "Disease" in verdict.detail  # allowed range type mentioned


# ---------------------------------------------------------------------------
# CARDINALITY_VIOLATION
# ---------------------------------------------------------------------------


def test_cardinality_violation_on_second_functional_triple(verifier: SchemaVerifier) -> None:
    """has_single_target is declared maxCount=1; second triple with same subject fails."""
    first = _make_cand(
        subj_surface="aspirin",
        subj_type="Drug",
        pred_surface="has_single_target",
        obj_surface="EGFR",
        obj_type="Gene",
        subj_uri="UMLS:C0004057",
    )
    second = _make_cand(
        subj_surface="aspirin",
        subj_type="Drug",
        pred_surface="has_single_target",
        obj_surface="COX2",
        obj_type="Gene",
        subj_uri="UMLS:C0004057",
    )
    v1 = verifier.verify(first)
    v2 = verifier.verify(second)
    assert v1.decision == "pass"
    assert v2.decision == "fail"
    assert v2.reason_code == ReasonCode.CARDINALITY_VIOLATION


def test_cardinality_resets_after_session_reset(verifier: SchemaVerifier) -> None:
    first = _make_cand(
        subj_surface="aspirin",
        subj_type="Drug",
        pred_surface="has_single_target",
        obj_surface="EGFR",
        obj_type="Gene",
        subj_uri="UMLS:C0004057",
    )
    verifier.verify(first)
    verifier.reset_session()
    # After reset, the same triple should pass again.
    fresh = _make_cand(
        subj_surface="aspirin",
        subj_type="Drug",
        pred_surface="has_single_target",
        obj_surface="EGFR",
        obj_type="Gene",
        subj_uri="UMLS:C0004057",
    )
    v = verifier.verify(fresh)
    assert v.decision == "pass"


def test_different_subjects_do_not_conflict_on_functional_relation(
    verifier: SchemaVerifier,
) -> None:
    c1 = _make_cand(
        subj_surface="aspirin",
        subj_type="Drug",
        pred_surface="has_single_target",
        obj_surface="COX1",
        obj_type="Gene",
        subj_uri="UMLS:C0004057",
    )
    c2 = _make_cand(
        subj_surface="ibuprofen",
        subj_type="Drug",
        pred_surface="has_single_target",
        obj_surface="COX2",
        obj_type="Gene",
        subj_uri="UMLS:C0020740",
    )
    assert verifier.verify(c1).decision == "pass"
    assert verifier.verify(c2).decision == "pass"  # different subject → no conflict


def test_cardinality_does_not_reject_same_candidates_own_retry(
    verifier: SchemaVerifier,
) -> None:
    """Regression test.

    ADR-006 defines "no-change" (the retry returns an equivalent triple) as a
    legitimate termination condition for the retry loop. If attempt 0 of a
    functional-relation triple passes, a later attempt in the SAME retry
    lineage (``retry_of`` pointing back through the chain) that resubmits the
    same or an equivalent triple must also pass — it is not a second,
    competing claim on the functional slot, it is the retry controller
    re-checking its own already-accepted answer.

    Before the fix, this resubmission was wrongly rejected with
    CARDINALITY_VIOLATION against its own earlier passing verdict.
    """
    attempt0 = _make_cand(
        subj_surface="aspirin",
        subj_type="Drug",
        pred_surface="has_single_target",
        obj_surface="EGFR",
        obj_type="Gene",
        subj_uri="UMLS:C0004057",
        attempt_index=0,
        retry_of=None,
    )
    v0 = verifier.verify(attempt0)
    assert v0.decision == "pass"

    # Same triple resubmitted as attempt 1, retry_of pointing at attempt 0 —
    # this is exactly what a "no-change" retry termination looks like.
    attempt1 = _make_cand(
        subj_surface="aspirin",
        subj_type="Drug",
        pred_surface="has_single_target",
        obj_surface="EGFR",
        obj_type="Gene",
        subj_uri="UMLS:C0004057",
        attempt_index=1,
        retry_of=attempt0.cand_id,
    )
    v1 = verifier.verify(attempt1)
    assert v1.decision == "pass", f"expected same-lineage retry to pass, got {v1.decision} / {v1.reason_code}"

    # A grandchild retry (attempt 2, retry_of -> attempt 1) must also pass —
    # the lineage check should walk the chain, not just the immediate parent.
    attempt2 = _make_cand(
        subj_surface="aspirin",
        subj_type="Drug",
        pred_surface="has_single_target",
        obj_surface="EGFR",
        obj_type="Gene",
        subj_uri="UMLS:C0004057",
        attempt_index=2,
        retry_of=attempt1.cand_id,
    )
    v2 = verifier.verify(attempt2)
    assert v2.decision == "pass"


def test_cardinality_still_rejects_a_different_lineage_on_same_slot(
    verifier: SchemaVerifier,
) -> None:
    """The retry-lineage exemption must not become a loophole.

    A genuinely different candidate (no retry relationship at all) claiming
    the same functional (subject, predicate) slot after another lineage has
    already passed must still fail — that is the real violation FR-5.1
    exists to catch.
    """
    first = _make_cand(
        subj_surface="aspirin",
        subj_type="Drug",
        pred_surface="has_single_target",
        obj_surface="EGFR",
        obj_type="Gene",
        subj_uri="UMLS:C0004057",
        attempt_index=0,
        retry_of=None,
    )
    assert verifier.verify(first).decision == "pass"

    unrelated = _make_cand(
        subj_surface="aspirin",
        subj_type="Drug",
        pred_surface="has_single_target",
        obj_surface="COX2",
        obj_type="Gene",
        subj_uri="UMLS:C0004057",
        attempt_index=0,
        retry_of=None,  # NOT a retry of `first` — a separate extraction lineage
    )
    v = verifier.verify(unrelated)
    assert v.decision == "fail"
    assert v.reason_code == ReasonCode.CARDINALITY_VIOLATION


# ---------------------------------------------------------------------------
# Fail verdict invariants
# ---------------------------------------------------------------------------


def test_fail_verdict_always_has_reason_code(verifier: SchemaVerifier) -> None:
    """Every fail verdict must carry a reason_code (FR-5.3)."""
    failing_cases = [
        _make_cand(subj_type="Concept"),
        _make_cand(pred_surface="made_up_relation"),
        _make_cand(subj_type="Disease"),
        _make_cand(obj_type="Drug"),
    ]
    for cand in failing_cases:
        v = verifier.verify(cand)
        if v.decision == "fail":
            assert v.reason_code is not None, f"Fail verdict has no reason_code: {v}"


def test_fail_verdict_always_has_detail(verifier: SchemaVerifier) -> None:
    """Every fail verdict must carry a detail string (feeds retry prompt)."""
    cand = _make_cand(pred_surface="unknown_relation")
    verdict = verifier.verify(cand)
    assert verdict.decision == "fail"
    assert verdict.detail is not None
    assert len(verdict.detail) > 10


# ---------------------------------------------------------------------------
# ADR-007 invariant: verify/ MUST NOT emit text-side reason codes
# ---------------------------------------------------------------------------


def test_verifier_never_emits_no_span_support(cs: ConstraintSet) -> None:
    """verify/ must not emit NO_SPAN_SUPPORT (owned by detect)."""
    verifier = SchemaVerifier(cs)
    candidates = [
        _make_cand(),
        _make_cand(subj_type="Concept"),
        _make_cand(pred_surface="unknown"),
        _make_cand(subj_type="Disease"),
        _make_cand(obj_type="Drug"),
    ]
    for cand in candidates:
        v = verifier.verify(cand)
        assert v.reason_code != ReasonCode.NO_SPAN_SUPPORT, f"verify emitted NO_SPAN_SUPPORT: {v}"


def test_verifier_never_emits_span_unresolvable(cs: ConstraintSet) -> None:
    verifier = SchemaVerifier(cs)
    for cand in [_make_cand(), _make_cand(pred_surface="unknown")]:
        v = verifier.verify(cand)
        assert v.reason_code != ReasonCode.SPAN_UNRESOLVABLE


def test_verifier_never_emits_malformed(cs: ConstraintSet) -> None:
    verifier = SchemaVerifier(cs)
    for cand in [_make_cand(), _make_cand(subj_type="Concept")]:
        v = verifier.verify(cand)
        assert v.reason_code != ReasonCode.MALFORMED


def test_all_emitted_codes_are_verify_owned(cs: ConstraintSet) -> None:
    """All reason codes emitted by SchemaVerifier must have owner='verify'."""
    verifier = SchemaVerifier(cs)
    candidates = [
        _make_cand(),
        _make_cand(subj_type="Concept"),
        _make_cand(pred_surface="unknown"),
        _make_cand(subj_type="Disease"),
        _make_cand(obj_type="Drug"),
    ]
    verify_owned = {c for c, owner in REASON_EMITTER.items() if owner == "verify"}
    for cand in candidates:
        v = verifier.verify(cand)
        if v.reason_code is not None:
            assert v.reason_code in verify_owned, f"verify emitted non-verify-owned code {v.reason_code}"
