"""Reason-code ownership — the test ``reasons.py`` names in its own docstring.

Two things are guarded here, and both fail silently rather than loudly.

1. **Ownership.** ADR-007 separates the text side (does the span entail the
   triple?) from the schema side (is the triple legal in the T-Box?). If a
   verifier starts emitting ``NO_SPAN_SUPPORT``, that boundary has leaked and
   the per-reason analysis in Phase P4 is measuring two different things under
   one label.
2. **The cap.** Appendix C caps the taxonomy at 8 because every code costs a
   retry prompt template and a row in the per-reason policy analysis. A 9th code
   is an ADR-level decision. This test is what makes adding one by commit fail.
"""

from __future__ import annotations

from pathlib import Path

from verikg.common.reasons import REASON_EMITTER, RETRY_WORTHINESS, ReasonCode, retry_prompt_path

REPO_ROOT = Path(__file__).resolve().parents[2]

#: The declared boundary, written out longhand. Deriving it from REASON_EMITTER
#: would make this test agree with whatever reasons.py currently says, which is
#: the one thing it must not do.
TEXT_SIDE = {ReasonCode.NO_SPAN_SUPPORT, ReasonCode.SPAN_UNRESOLVABLE}
SCHEMA_SIDE = {
    ReasonCode.ENTITY_TYPE_INVALID,
    ReasonCode.RELATION_UNKNOWN,
    ReasonCode.DOMAIN_VIOLATION,
    ReasonCode.RANGE_VIOLATION,
    ReasonCode.CARDINALITY_VIOLATION,
}
PARSE_SIDE = {ReasonCode.MALFORMED}

ALLOWED_EMITTERS = {"extract", "detect", "verify"}


def test_reason_emitter_covers_every_code_exactly() -> None:
    """No missing entry, and no entry for a code that no longer exists."""
    assert set(REASON_EMITTER) == set(ReasonCode)


def test_retry_worthiness_covers_every_code_exactly() -> None:
    assert set(RETRY_WORTHINESS) == set(ReasonCode)


def test_emitters_are_pipeline_components() -> None:
    """Only three components may reject a candidate. A fourth name is a typo or a leak."""
    assert set(REASON_EMITTER.values()) <= ALLOWED_EMITTERS


def test_span_and_entailment_codes_belong_to_detect() -> None:
    """ADR-007: the text side is ``detect``'s alone."""
    for code in TEXT_SIDE:
        owner = REASON_EMITTER[code]
        assert owner == "detect", f"{code} must be emitted by detect, not {owner}"


def test_ontology_and_constraint_codes_belong_to_verify() -> None:
    """ADR-007: T-Box and constraint violations are ``verify``'s alone."""
    for code in SCHEMA_SIDE:
        owner = REASON_EMITTER[code]
        assert owner == "verify", f"{code} must be emitted by verify, not {owner}"


def test_malformed_belongs_to_extract() -> None:
    """A parse failure happens before either verifier ever sees the triple."""
    for code in PARSE_SIDE:
        assert REASON_EMITTER[code] == "extract"


def test_the_three_sides_partition_the_taxonomy() -> None:
    """Every code is on exactly one side — no overlap, nothing unclassified."""
    assert set(ReasonCode) == TEXT_SIDE | SCHEMA_SIDE | PARSE_SIDE
    assert not TEXT_SIDE & SCHEMA_SIDE
    assert not TEXT_SIDE & PARSE_SIDE
    assert not SCHEMA_SIDE & PARSE_SIDE


def test_every_code_has_a_retry_prompt_on_disk() -> None:
    """ADR-006: the retry must cite the specific violated constraint.

    A code with no template on disk means the retry loop falls back to "try
    again", which is untargeted resampling — the A4-random control condition,
    not the treatment.
    """
    for code in ReasonCode:
        prompt = REPO_ROOT / retry_prompt_path(code)
        assert prompt.is_file(), f"{code} has no retry prompt at {retry_prompt_path(code)}"


def test_retry_prompt_directory_has_no_orphans() -> None:
    """8 codes, 8 files, plus the one code-free placebo control (retry arm ``placebo``).

    Any other extra template means a code was removed without its prompt.
    """
    expected = {(REPO_ROOT / retry_prompt_path(code)).resolve() for code in ReasonCode}
    expected.add((REPO_ROOT / "prompts" / "retry" / "placebo.v1.md").resolve())
    on_disk = {p.resolve() for p in (REPO_ROOT / "prompts" / "retry").glob("*.md")}
    assert on_disk == expected
