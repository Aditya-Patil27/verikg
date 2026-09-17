"""Unit tests for baselines/b3/extractor.py and runner.py.

Tests: extraction correctness, span validity, Candidate schema compliance,
sentinel field values. No I/O against real JSONL files.
"""

from __future__ import annotations

import hashlib
import re

import pytest

from verikg.baselines.b3.extractor import RawTriple, _span_match_score, extract
from verikg.baselines.b3.runner import (
    _PROMPT_ID,
    _VERSION_STRING,
    _cand_id,
    _config_hash,
    _raw_response_ref,
    _triple_to_candidate,
)
from verikg.common.schemas import Candidate, Passage

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

_PASSAGE_TEXT = (
    "Aspirin treats headache. Ibuprofen inhibits COX-2. Metformin is associated with reduced cancer risk."
)
_PASSAGE = Passage(
    passage_id="psg:test:0001",
    doc_id="doc:pubmed:12345678",
    start=0,
    end=len(_PASSAGE_TEXT),
    text=_PASSAGE_TEXT,
    segmenter_id="sent.stub.v1",
)
_RUN_ID = "run_2026_09_11_ab1234"


# ---------------------------------------------------------------------------
# Extractor — basic correctness
# ---------------------------------------------------------------------------


def test_extract_returns_list() -> None:
    result = extract(_PASSAGE_TEXT)
    assert isinstance(result, list)


def test_extract_finds_at_least_one_triple() -> None:
    """The passage contains clear 'treats' and 'inhibits' patterns."""
    result = extract(_PASSAGE_TEXT)
    assert len(result) >= 1, f"Expected ≥1 triple, got: {result}"


def test_all_results_are_raw_triple() -> None:
    for triple in extract(_PASSAGE_TEXT):
        assert isinstance(triple, RawTriple)


def test_span_offsets_are_valid() -> None:
    """span_start < span_end and span_end ≤ len(passage)."""
    for triple in extract(_PASSAGE_TEXT):
        assert triple.span_start >= 0, f"span_start < 0: {triple}"
        assert triple.span_end > triple.span_start, f"span_end ≤ span_start: {triple}"
        assert triple.span_end <= len(_PASSAGE_TEXT), f"span_end out of bounds: {triple}"


def test_span_text_matches_passage_slice() -> None:
    """triple.span_text must match _PASSAGE_TEXT[span_start:span_end]."""
    for triple in extract(_PASSAGE_TEXT):
        expected = _PASSAGE_TEXT[triple.span_start : triple.span_end]
        assert triple.span_text == expected, (
            f"span_text mismatch: got {triple.span_text!r}, expected {expected!r}"
        )


def test_span_match_score_in_range() -> None:
    for triple in extract(_PASSAGE_TEXT):
        assert 0.0 <= triple.span_match_score <= 1.0, (
            f"span_match_score out of [0, 1]: {triple.span_match_score}"
        )


def test_subject_and_object_non_empty() -> None:
    for triple in extract(_PASSAGE_TEXT):
        assert len(triple.subject) >= 2, f"Subject too short: {triple.subject!r}"
        assert len(triple.object) >= 2, f"Object too short: {triple.object!r}"


def test_relation_is_non_empty_string() -> None:
    for triple in extract(_PASSAGE_TEXT):
        assert isinstance(triple.relation, str)
        assert len(triple.relation) > 0


def test_empty_passage_returns_empty_list() -> None:
    assert extract("") == []


def test_no_verb_match_returns_empty() -> None:
    assert extract("The quick brown fox.") == []


# ---------------------------------------------------------------------------
# span_match_score helper
# ---------------------------------------------------------------------------


def test_span_match_score_identical_strings() -> None:
    text = "aspirin treats headache"
    score = _span_match_score(text, text, 0, len(text))
    assert score == pytest.approx(1.0, abs=0.01)


def test_span_match_score_zero_for_no_overlap() -> None:
    score = _span_match_score("abc", "xyz xyz xyz xyz", 0, 12)
    assert score == pytest.approx(0.0, abs=0.3)


# ---------------------------------------------------------------------------
# Runner — sentinel field conventions
# ---------------------------------------------------------------------------


def test_model_id_sentinel() -> None:
    assert _VERSION_STRING == "openie.rules.v1"


def test_prompt_id_matches_pattern() -> None:
    pattern = re.compile(r"^[\w.]+#sha256:[a-f0-9]{64}$")
    assert pattern.match(_PROMPT_ID), f"prompt_id does not match pattern: {_PROMPT_ID!r}"


def test_prompt_id_hash_is_of_version_string() -> None:
    expected_hash = hashlib.sha256(_VERSION_STRING.encode()).hexdigest()
    assert _PROMPT_ID.endswith(expected_hash)


def test_raw_response_ref_matches_pattern() -> None:
    pattern = re.compile(r"^cache:sha256:[a-f0-9]{64}$")
    ref = _raw_response_ref(b"some raw output")
    assert pattern.match(ref), f"raw_response_ref does not match pattern: {ref!r}"


def test_raw_response_ref_is_deterministic() -> None:
    payload = b"deterministic"
    assert _raw_response_ref(payload) == _raw_response_ref(payload)


def test_cand_id_matches_pattern() -> None:
    pattern = re.compile(r"^cand:[a-f0-9]{64}$")
    cid = _cand_id("psg:test:001", "aspirin", "treats", "headache", _RUN_ID)
    assert pattern.match(cid), f"cand_id does not match pattern: {cid!r}"


def test_config_hash_matches_pattern() -> None:
    pattern = re.compile(r"^cfg:[a-f0-9]{6,}$")
    assert pattern.match(_config_hash())


# ---------------------------------------------------------------------------
# Runner — Candidate schema compliance
# ---------------------------------------------------------------------------


def _make_raw_triple() -> RawTriple:
    return RawTriple(
        subject="Aspirin",
        relation="treats",
        object="headache",
        span_start=0,
        span_end=23,
        span_text=_PASSAGE_TEXT[0:23],
        span_match_score=0.85,
    )


def test_triple_to_candidate_validates_schema() -> None:
    """_triple_to_candidate must produce a Candidate that passes Pydantic validation."""
    triple = _make_raw_triple()
    raw_bytes = b'[{"s": "Aspirin", "r": "treats", "o": "headache"}]'
    cand = _triple_to_candidate(triple, _PASSAGE, "doc:pubmed:12345678", _RUN_ID, raw_bytes)
    assert isinstance(cand, Candidate)


def test_candidate_attempt_index_is_zero() -> None:
    triple = _make_raw_triple()
    cand = _triple_to_candidate(triple, _PASSAGE, "doc:pubmed:12345678", _RUN_ID, b"raw")
    assert cand.attempt_index == 0


def test_candidate_retry_of_is_none() -> None:
    triple = _make_raw_triple()
    cand = _triple_to_candidate(triple, _PASSAGE, "doc:pubmed:12345678", _RUN_ID, b"raw")
    assert cand.retry_of is None


def test_candidate_triggering_reason_is_none() -> None:
    triple = _make_raw_triple()
    cand = _triple_to_candidate(triple, _PASSAGE, "doc:pubmed:12345678", _RUN_ID, b"raw")
    assert cand.triggering_reason is None


def test_candidate_model_id_is_sentinel() -> None:
    triple = _make_raw_triple()
    cand = _triple_to_candidate(triple, _PASSAGE, "doc:pubmed:12345678", _RUN_ID, b"raw")
    assert cand.model_id == "openie.rules.v1"


def test_candidate_prompt_id_matches_pattern() -> None:
    pattern = re.compile(r"^[\w.]+#sha256:[a-f0-9]{64}$")
    triple = _make_raw_triple()
    cand = _triple_to_candidate(triple, _PASSAGE, "doc:pubmed:12345678", _RUN_ID, b"raw")
    assert pattern.match(cand.prompt_id)


def test_candidate_raw_response_ref_matches_pattern() -> None:
    pattern = re.compile(r"^cache:sha256:[a-f0-9]{64}$")
    triple = _make_raw_triple()
    cand = _triple_to_candidate(triple, _PASSAGE, "doc:pubmed:12345678", _RUN_ID, b"raw")
    assert pattern.match(cand.raw_response_ref)


def test_candidate_span_text_matches_passage() -> None:
    triple = _make_raw_triple()
    cand = _triple_to_candidate(triple, _PASSAGE, "doc:pubmed:12345678", _RUN_ID, b"raw")
    assert cand.span_text == _PASSAGE_TEXT[cand.span_start : cand.span_end]


def test_full_extract_produces_valid_candidates() -> None:
    """End-to-end: extract triples from passage → all produce valid Candidates."""
    triples = extract(_PASSAGE_TEXT)
    raw_bytes = b"raw"
    for triple in triples:
        cand = _triple_to_candidate(triple, _PASSAGE, "doc:pubmed:12345678", _RUN_ID, raw_bytes)
        # Will raise ValidationError if schema is violated.
        assert isinstance(cand, Candidate)
