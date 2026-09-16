"""Failure-reason taxonomy (Master Guide, Appendix C).

Capped at 8 codes on purpose: every code needs its own retry prompt template
under ``prompts/retry/`` and its own row in the per-reason policy analysis.
Adding a 9th code is an ADR-level decision, not a commit.
"""

from __future__ import annotations

from enum import StrEnum


class ReasonCode(StrEnum):
    """Why a candidate triple was rejected. Emitted by ``detect`` and ``verify``."""

    NO_SPAN_SUPPORT = "NO_SPAN_SUPPORT"
    """Triple not entailed by the cited span. Usually a genuine hallucination."""

    SPAN_UNRESOLVABLE = "SPAN_UNRESOLVABLE"
    """Returned span offsets don't match the passage text."""

    ENTITY_TYPE_INVALID = "ENTITY_TYPE_INVALID"
    """Subject or object type is not in the ontology."""

    RELATION_UNKNOWN = "RELATION_UNKNOWN"
    """Predicate is not in the schema. Often a paraphrase of a valid relation."""

    DOMAIN_VIOLATION = "DOMAIN_VIOLATION"
    """Subject type is invalid for this relation."""

    RANGE_VIOLATION = "RANGE_VIOLATION"
    """Object type is invalid for this relation."""

    CARDINALITY_VIOLATION = "CARDINALITY_VIOLATION"
    """Violates a functional or cardinality constraint."""

    MALFORMED = "MALFORMED"
    """Model output failed schema parsing."""


#: Starting hypothesis for retry policy (Appendix C). This is a HYPOTHESIS to be
#: measured in Phase P4, not a fact. The per-reason retry policy in §10 item 1 is
#: derived from measured yield on `dev`, and this table is updated from that
#: measurement — do not tune it by intuition.
RETRY_WORTHINESS: dict[ReasonCode, str] = {
    ReasonCode.NO_SPAN_SUPPORT: "low",
    ReasonCode.SPAN_UNRESOLVABLE: "high",
    ReasonCode.ENTITY_TYPE_INVALID: "high",
    ReasonCode.RELATION_UNKNOWN: "high",
    ReasonCode.DOMAIN_VIOLATION: "high",
    ReasonCode.RANGE_VIOLATION: "high",
    ReasonCode.CARDINALITY_VIOLATION: "medium",
    ReasonCode.MALFORMED: "high",
}

#: Which component is allowed to emit each code. Enforced by
#: ``tests/unit/test_reason_ownership.py`` — a verifier emitting NO_SPAN_SUPPORT
#: means the T-Box/A-Box separation of ADR-007 has leaked.
REASON_EMITTER: dict[ReasonCode, str] = {
    ReasonCode.NO_SPAN_SUPPORT: "detect",
    ReasonCode.SPAN_UNRESOLVABLE: "detect",
    ReasonCode.MALFORMED: "extract",
    ReasonCode.ENTITY_TYPE_INVALID: "verify",
    ReasonCode.RELATION_UNKNOWN: "verify",
    ReasonCode.DOMAIN_VIOLATION: "verify",
    ReasonCode.RANGE_VIOLATION: "verify",
    ReasonCode.CARDINALITY_VIOLATION: "verify",
}


def retry_prompt_path(code: ReasonCode, version: str = "v1") -> str:
    """Path to the reason-conditioned retry prompt for ``code``.

    The retry loop must cite the *specific* violated constraint (ADR-006). A
    generic "try again" prompt is untargeted resampling — which is the A4
    control condition, not the treatment.
    """
    return f"prompts/retry/{code.value.lower()}.{version}.md"
