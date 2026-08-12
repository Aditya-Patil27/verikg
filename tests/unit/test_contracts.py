"""Contract tests — the invariants that fail silently if they break.

These are deliberately the first tests in the repo. Every one of them guards
something that, when violated, produces *plausible wrong numbers* rather than an
error. That is the failure mode that ends up in a submitted paper.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from verikg.common.reasons import REASON_EMITTER, RETRY_WORTHINESS, ReasonCode
from verikg.common.schemas import TABLES, Passage


def test_every_reason_code_has_a_retry_hypothesis_and_an_owner() -> None:
    """A code with no prompt template is a code the retry loop cannot act on."""
    for code in ReasonCode:
        assert code in RETRY_WORTHINESS, f"{code} has no retry-worthiness hypothesis"
        assert code in REASON_EMITTER, f"{code} has no declared emitting component"


def test_reason_taxonomy_is_capped_at_eight() -> None:
    """Appendix C caps this deliberately. A 9th code is an ADR, not a commit."""
    assert len(ReasonCode) == 8


def test_detector_and_verifier_reason_codes_do_not_overlap() -> None:
    """ADR-007: a verifier emitting a text-side code means the boundary leaked."""
    text_side = {c for c, owner in REASON_EMITTER.items() if owner == "detect"}
    schema_side = {c for c, owner in REASON_EMITTER.items() if owner == "verify"}
    assert not (text_side & schema_side)


def test_passage_text_must_match_document_offsets() -> None:
    """The invariant: passage.text == document.text[start:end].

    If this drifts, every span offset downstream is wrong and nothing throws.
    """
    doc_text = "Aspirin relieves headache. Ibuprofen does too."
    start, end = 0, 26
    passage = Passage(
        passage_id="psg:0001",
        doc_id="doc:pubmed:12345678",
        start=start,
        end=end,
        text=doc_text[start:end],
        segmenter_id="sent.stub.v1",
    )
    assert passage.text == doc_text[passage.start : passage.end]


def test_schemas_reject_unknown_fields() -> None:
    """extra='forbid': an unexpected key is a bug, not a passthrough."""
    with pytest.raises(ValidationError):
        Passage(
            passage_id="psg:0001",
            doc_id="doc:pubmed:1",
            start=0,
            end=5,
            text="hello",
            segmenter_id="sent.stub.v1",
            confidence=0.9,  # type: ignore[call-arg]
        )


def test_all_tables_are_frozen() -> None:
    """Append-only means immutable rows. A correction is a new row, not an edit."""
    for name, model in TABLES.items():
        assert model.model_config.get("frozen") is True, f"{name} rows are mutable"


def test_six_tables_are_registered() -> None:
    assert set(TABLES) == {"documents", "passages", "candidates", "verdicts", "graph_edges", "gold"}
