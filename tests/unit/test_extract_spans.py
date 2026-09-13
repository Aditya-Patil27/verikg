"""Span re-anchoring (ADR-002). The invariant under test everywhere below:
``passage[start:end] == match.text`` — if that breaks, every offset downstream is wrong.
"""

from __future__ import annotations

from hypothesis import given
from hypothesis import strategies as st

from verikg.extract.spans import resolve_span

PASSAGE = (
    "Aspirin is commonly used to relieve headache. In a cohort of 120 patients, "
    "long-term aspirin use was associated with gastrointestinal bleeding."
)


def test_exact_match_scores_one() -> None:
    quote = "Aspirin is commonly used to relieve headache."
    match = resolve_span(quote, PASSAGE)
    assert match is not None
    assert (match.start, match.method, match.score) == (0, "exact", 1.0)
    assert PASSAGE[match.start : match.end] == quote


def test_case_and_whitespace_differences_still_score_one() -> None:
    match = resolve_span("  aspirin is   commonly used\nto relieve HEADACHE ", PASSAGE)
    assert match is not None
    assert match.method == "normalised"
    assert match.score == 1.0
    assert PASSAGE[match.start : match.end] == "Aspirin is commonly used to relieve headache"


def test_small_paraphrase_resolves_fuzzily_with_real_offsets() -> None:
    quote = "long-term aspirin use was associated with gastro-intestinal bleeding"
    match = resolve_span(quote, PASSAGE)
    assert match is not None
    assert match.method == "fuzzy"
    assert 0.9 <= match.score < 1.0
    assert PASSAGE[match.start : match.end] == match.text
    assert match.text.startswith("long-term aspirin")


def test_invented_evidence_is_unresolvable() -> None:
    assert resolve_span("Ibuprofen cures migraine in all patients.", PASSAGE) is None


def test_floor_is_respected() -> None:
    quote = "long-term aspirin use was linked with stomach bleeding"
    assert resolve_span(quote, PASSAGE, floor=0.99) is None


def test_empty_inputs_are_unresolvable() -> None:
    assert resolve_span("   ", PASSAGE) is None
    assert resolve_span("aspirin", "") is None


@given(st.text(min_size=1, max_size=200), st.data())
def test_any_substring_resolves_to_its_own_text(passage: str, data: st.DataObject) -> None:
    start = data.draw(st.integers(0, len(passage) - 1))
    end = data.draw(st.integers(start + 1, len(passage)))
    quote = passage[start:end]
    match = resolve_span(quote, passage)
    if not quote.strip():
        assert match is None
        return
    assert match is not None
    assert match.score == 1.0
    assert passage[match.start : match.end] == match.text
