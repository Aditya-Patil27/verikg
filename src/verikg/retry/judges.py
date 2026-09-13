"""Judge interfaces the retry controller consumes, plus deterministic stubs (Phase 3).

The controller never contains detection or verification logic (component
contract, ``retry/__init__``). It only needs something that turns one candidate
into zero or more :class:`~verikg.common.schemas.Verdict` rows. Two roles, one
shape:

* :class:`Detector` — the text side (does the span entail the triple?). May emit
  only codes :data:`~verikg.common.reasons.REASON_EMITTER` assigns to ``detect``.
* :class:`Verifier` — the schema side (is the triple legal in the T-Box?). May
  emit only ``verify`` codes.

The stubs exist so the loop runs end-to-end before the real detector and
validator land (ROADMAP Phase 3, "built against stubs"). They are pure functions
of the candidate's *content* and a salt, and take no path, table or loader: by
construction they cannot see gold (ADR-007).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from datetime import datetime
from typing import Literal, Protocol, runtime_checkable

from verikg.common.reasons import REASON_EMITTER, ReasonCode
from verikg.common.schemas import Candidate, Passage, Verdict

__all__ = [
    "DETECT_REASONS",
    "VERIFY_REASONS",
    "Detector",
    "HashKey",
    "StubDetector",
    "StubVerifier",
    "Verifier",
    "make_verdict_id",
    "triple_fingerprint",
]

DETECT_REASONS: tuple[ReasonCode, ...] = tuple(c for c in ReasonCode if REASON_EMITTER[c] == "detect")
VERIFY_REASONS: tuple[ReasonCode, ...] = tuple(c for c in ReasonCode if REASON_EMITTER[c] == "verify")

#: ``content`` hashes (passage, triple, span): re-proposing the same triple gets
#: the same verdict, as a real deterministic checker would. ``cand_id`` also
#: folds in run and attempt, so an identical retry is re-rolled.
HashKey = Literal["content", "cand_id"]


@runtime_checkable
class Detector(Protocol):
    """Text-side judge (FR-4). Consumes only the candidate and its passage."""

    verifier_id: str

    def judge(self, candidate: Candidate, passage: Passage, *, now: datetime) -> list[Verdict]: ...


@runtime_checkable
class Verifier(Protocol):
    """Schema-side judge (FR-5). T-Box only; instance facts are forbidden inputs."""

    verifier_id: str

    def judge(self, candidate: Candidate, passage: Passage, *, now: datetime) -> list[Verdict]: ...


def make_verdict_id(cand_id: str, verifier_id: str) -> str:
    """Deterministic: one verifier judges one candidate once."""
    digest = hashlib.sha256(f"{cand_id}|{verifier_id}".encode()).hexdigest()
    return f"vdt:{digest}"


def triple_fingerprint(candidate: Candidate) -> str:
    """Content of a candidate independent of run and attempt."""
    payload = {
        "passage_id": candidate.passage_id,
        "subject": candidate.subject.model_dump(mode="json"),
        "predicate": candidate.predicate.model_dump(mode="json"),
        "object": candidate.object.model_dump(mode="json"),
        "span": [candidate.span_start, candidate.span_end],
    }
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


class _HashJudge:
    """Fails a deterministic ``fail_rate`` share of candidates with owned reason codes."""

    _component: str = ""

    def __init__(
        self,
        *,
        verifier_id: str,
        fail_rate: float,
        reasons: Sequence[ReasonCode],
        salt: str = "",
        key: HashKey = "content",
    ) -> None:
        if not 0.0 <= fail_rate <= 1.0:
            raise ValueError(f"fail_rate must be in [0, 1], got {fail_rate}")
        if not reasons:
            raise ValueError("at least one reason code is required")
        foreign = [c for c in reasons if REASON_EMITTER[c] != self._component]
        if foreign:
            raise ValueError(f"{type(self).__name__} may not emit {foreign} (REASON_EMITTER, ADR-007)")
        if not verifier_id.startswith(f"{self._component}."):
            raise ValueError(f"verifier_id must start with '{self._component}.', got {verifier_id!r}")
        self.verifier_id = verifier_id
        self._fail_rate = fail_rate
        self._reasons = tuple(reasons)
        self._salt = salt
        self._key = key

    def judge(self, candidate: Candidate, passage: Passage, *, now: datetime) -> list[Verdict]:
        material = candidate.cand_id if self._key == "cand_id" else triple_fingerprint(candidate)
        digest = hashlib.sha256(f"{self.verifier_id}|{self._salt}|{material}".encode()).digest()
        roll = int.from_bytes(digest[:8], "big") / 2**64
        failed = roll < self._fail_rate
        reason = self._reasons[digest[8] % len(self._reasons)] if failed else None
        return [
            Verdict(
                verdict_id=make_verdict_id(candidate.cand_id, self.verifier_id),
                cand_id=candidate.cand_id,
                verifier_id=self.verifier_id,
                decision="fail" if failed else "pass",
                score=round(roll, 6),
                reason_code=reason,
                detail=f"stub {self.verifier_id} rejected this triple ({reason.value})" if reason else None,
                ts=now,
            )
        ]


class StubDetector(_HashJudge):
    """Deterministic stand-in for the trained detector. Emits only ``detect`` codes."""

    _component = "detect"

    def __init__(
        self,
        *,
        fail_rate: float = 0.2,
        reasons: Sequence[ReasonCode] = DETECT_REASONS,
        salt: str = "",
        key: HashKey = "content",
        verifier_id: str = "detect.stub.v1",
    ) -> None:
        super().__init__(verifier_id=verifier_id, fail_rate=fail_rate, reasons=reasons, salt=salt, key=key)


class StubVerifier(_HashJudge):
    """Deterministic stand-in for the schema validator. Emits only ``verify`` codes."""

    _component = "verify"

    def __init__(
        self,
        *,
        fail_rate: float = 0.2,
        reasons: Sequence[ReasonCode] = VERIFY_REASONS,
        salt: str = "",
        key: HashKey = "content",
        verifier_id: str = "verify.stub.v1",
    ) -> None:
        super().__init__(verifier_id=verifier_id, fail_rate=fail_rate, reasons=reasons, salt=salt, key=key)
