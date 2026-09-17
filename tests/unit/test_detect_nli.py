"""NLIDetector (FR-4, ADR-004).

Split in two on purpose. The span check, the reason-code ownership and the
hypothesis template are pure and always run. Only the tests that need real
entailment probabilities load DeBERTa, and those skip where the optional
``detect`` extra is not installed — CI installs `dev`, not `detect`.
"""

from __future__ import annotations

import importlib.util
from datetime import UTC, datetime

import pytest

from verikg.common.reasons import REASON_EMITTER, ReasonCode
from verikg.common.schemas import Candidate, Passage, Term
from verikg.detect import NLIDetector, verbalize

HEX64 = "a" * 64
NOW = datetime(2026, 9, 17, tzinfo=UTC)
TEXT = "Aspirin relieves headache in most adults."

has_torch = importlib.util.find_spec("torch") is not None
has_transformers = importlib.util.find_spec("transformers") is not None
needs_model = pytest.mark.skipif(
    not (has_torch and has_transformers),
    reason="optional `detect` extra not installed (uv sync --extra detect)",
)


def make_passage() -> Passage:
    return Passage(
        passage_id="psg:pubmed:1:0",
        doc_id="doc:pubmed:1",
        start=0,
        end=len(TEXT),
        text=TEXT,
        segmenter_id="test.v1",
    )


def make_candidate(
    *,
    span_start: int = 0,
    span_end: int = 25,
    span_text: str = "Aspirin relieves headache",
    subject: str = "Aspirin",
    predicate: str = "relieves",
    obj: str = "headache",
) -> Candidate:
    return Candidate(
        cand_id=f"cand:{0:064x}",
        passage_id="psg:pubmed:1:0",
        run_id="run_2026_09_17_abc123",
        config_hash="cfg:0123456789ab",
        attempt_index=0,
        subject=Term(surface=subject),
        predicate=Term(surface=predicate),
        object=Term(surface=obj),
        span_start=span_start,
        span_end=span_end,
        span_text=span_text,
        span_match_score=1.0,
        model_id="test-model",
        prompt_id=f"extract.v2#sha256:{HEX64}",
        raw_response_ref=f"cache:sha256:{HEX64}",
        created_at=NOW,
    )


# --- pure: no model -------------------------------------------------------


def test_verbalize_turns_snake_case_predicate_into_a_sentence() -> None:
    cand = make_candidate(subject="methyldopa", predicate="associated_with", obj="hypotension")
    assert verbalize(cand) == "methyldopa associated with hypotension."


def test_only_detect_owned_reason_codes_are_declared() -> None:
    """ADR-007: a detector emitting a verify code means the contract has leaked."""
    for code in NLIDetector._OWNED:
        assert REASON_EMITTER[code] == "detect"


def test_threshold_outside_unit_interval_is_rejected() -> None:
    with pytest.raises(ValueError, match="threshold"):
        NLIDetector(threshold=1.5)


def test_offsets_that_do_not_select_the_recorded_span_fail_without_the_model() -> None:
    """Checked before any inference, so this passes with no torch installed."""
    detector = NLIDetector(threshold=0.5)
    cand = make_candidate(span_start=0, span_end=7, span_text="Aspirin relieves headache")

    verdicts = detector.judge(cand, make_passage(), now=NOW)

    assert len(verdicts) == 1
    assert verdicts[0].decision == "fail"
    assert verdicts[0].reason_code is ReasonCode.SPAN_UNRESOLVABLE


def test_empty_object_abstains_rather_than_inventing_a_hypothesis() -> None:
    detector = NLIDetector(threshold=0.5)
    verdicts = detector.judge(make_candidate(obj="   "), make_passage(), now=NOW)

    assert verdicts[0].decision == "abstain"
    assert verdicts[0].reason_code is None


def test_verdict_id_is_stable_for_one_candidate_and_one_verifier() -> None:
    detector = NLIDetector(threshold=0.5)
    passage, cand = make_passage(), make_candidate(span_start=0, span_end=7)

    first = detector.judge(cand, passage, now=NOW)[0]
    second = detector.judge(cand, passage, now=NOW)[0]

    assert first.verdict_id == second.verdict_id


# --- needs the model ------------------------------------------------------


@needs_model
def test_a_grounded_triple_passes_and_scores_high() -> None:
    detector = NLIDetector(threshold=0.5, device="cpu")
    verdicts = detector.judge(make_candidate(), make_passage(), now=NOW)

    assert verdicts[0].decision == "pass"
    assert verdicts[0].reason_code is None
    assert verdicts[0].score is not None and verdicts[0].score > 0.5


@needs_model
def test_a_triple_the_span_does_not_support_fails_as_no_span_support() -> None:
    """Same span, wrong relation — the case precision alone cannot catch."""
    detector = NLIDetector(threshold=0.5, device="cpu")
    cand = make_candidate(predicate="causes")

    verdicts = detector.judge(cand, make_passage(), now=NOW)

    assert verdicts[0].decision == "fail"
    assert verdicts[0].reason_code is ReasonCode.NO_SPAN_SUPPORT


@needs_model
def test_scoring_is_deterministic() -> None:
    """Required by ADR-009: a cached run must reproduce its verdicts."""
    detector = NLIDetector(threshold=0.5, device="cpu")
    premise, hypothesis = TEXT, "Aspirin relieves headache."

    assert detector.entailment_score(premise, hypothesis) == detector.entailment_score(premise, hypothesis)
