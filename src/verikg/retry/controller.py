"""The retry controller — verification-in-the-loop re-extraction (ADR-006, FR-6).

Per passage:

1. attempt 0 through :class:`~verikg.extract.agent.ExtractionAgent` (unchanged B0);
2. judge every candidate with every detector, then every verifier;
3. for each rejected candidate, open a *chain* and retry it up to budget ``k``
   under the arm's policy, judging every retry;
4. stop the chain on the first :class:`Termination` condition that holds.

Three arms share this one controller, so they differ in the request only and are
compared at a matched budget (same ``k``, calls and tokens counted per arm):

* ``targeted`` — ``prompts/retry/<code>.v1.md``: passage, rejected triple, the
  violated constraint in plain language (``Verdict.detail``), reason-specific
  guidance, the extraction schema and the escape hatch (``{"triples": []}``).
* ``placebo`` — ``prompts/retry/placebo.v1.md``: passage, rejected triple and
  "this was rejected", with no reason and no guidance. Separates "the model was
  told *something* was wrong" from "the model was told *what*".
* ``random`` (A4-random) — no feedback at all: the ORIGINAL extraction request
  re-issued with a distinct ``seed`` per attempt and ``resample_temperature > 0``.
  **At temperature 0 behind a response cache blind resampling is degenerate**: the
  same request is a cache hit returning the identical answer, and even a
  seed-distinct request at temperature 0 usually reproduces it. That is why a
  zero resample temperature is refused for this arm.

**The arms differ only on content failures.** When a response is MALFORMED — at
attempt 0 or at any later attempt — every arm, ``random`` and ``placebo``
included, sends the same format-repair prompt, ``prompts/retry/malformed.v1.md``.
"Your JSON did not parse" is format feedback, not content feedback, so every arm
may receive it; the content reason codes emitted by ``detect``/``verify`` are
what the arms disagree on. A repair request is arm-independent: same prompt,
the extractor's own temperature, and an attempt-distinct seed, so a second
repair is never byte-identical to the first and no arm ends its chain early on a
cached replay. A repair spends budget like any other attempt, and is flagged
``format_repair`` in the trajectory so repairs can be reported apart from
content retries. On an all-malformed model the three arms therefore spend
exactly the same number of extra calls.

Every attempt that yields a triple is a ``Candidate`` row (``attempt_index``,
``retry_of``, ``triggering_reason``) and every judgement a ``Verdict`` row; what
yields no row (a malformed or empty answer) is still a step in the chain's
trajectory record, so the whole trajectory survives (FR-3.2, FR-6.6).

Ground truth is never an input here (ADR-007, FR-6.5): the controller sees the
passage, the candidates and the verdicts, nothing else.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Any, Final, Literal

from verikg.common.cache import cache_key
from verikg.common.llm_types import LLMRequest
from verikg.common.reasons import REASON_EMITTER, ReasonCode, retry_prompt_path
from verikg.common.schemas import Candidate, Passage, Verdict
from verikg.extract.agent import ExtractionAgent, ExtractionResult
from verikg.extract.prompt import PromptTemplate, load_prompt
from verikg.retry.judges import Detector, Verifier, make_verdict_id, triple_fingerprint

__all__ = [
    "MAX_BUDGET",
    "PLACEBO_PROMPT_NAME",
    "Arm",
    "AttemptStep",
    "ChainRecord",
    "PassageOutcome",
    "RetryConfig",
    "RetryController",
    "RetryPrompts",
    "Termination",
    "equivalence_key",
    "surface_key",
]

#: ``Candidate.attempt_index`` is capped at 3 by the schema (ADR-006).
MAX_BUDGET: Final[int] = 3
PLACEBO_PROMPT_NAME: Final[str] = "placebo"

_TARGETED_VARS: Final[frozenset[str]] = frozenset({"passage", "rejected_triple", "detail"})
_PLACEBO_VARS: Final[frozenset[str]] = frozenset({"passage", "rejected_triple"})
_EXCERPT_CHARS: Final[int] = 300

#: Fallback when a verdict carries no ``detail``: the Appendix C meaning, which is
#: still more than the bare code (D-08 L1 would be the code alone).
_PLAIN_MEANING: Final[dict[ReasonCode, str]] = {
    ReasonCode.NO_SPAN_SUPPORT: "The quoted evidence does not state this relation.",
    ReasonCode.SPAN_UNRESOLVABLE: "The quoted evidence could not be found in the passage.",
    ReasonCode.ENTITY_TYPE_INVALID: "The subject or object type is not a type the ontology allows.",
    ReasonCode.RELATION_UNKNOWN: "The predicate is not a relation in the schema.",
    ReasonCode.DOMAIN_VIOLATION: "The subject's type is not allowed for this relation.",
    ReasonCode.RANGE_VIOLATION: "The object's type is not allowed for this relation.",
    ReasonCode.CARDINALITY_VIOLATION: "The triple breaks a functional or cardinality constraint.",
    ReasonCode.MALFORMED: "The previous answer was not valid JSON in the required shape.",
}


class Arm(StrEnum):
    TARGETED = "targeted"
    PLACEBO = "placebo"
    RANDOM = "random"


class Termination(StrEnum):
    """Why a chain stopped. Exactly one per chain, and every chain has one."""

    ACCEPTED = "accepted"
    """A retry passed every judge (ADR-006 condition 1)."""
    BUDGET_EXHAUSTED = "budget_exhausted"
    """The attempt index reached ``k`` or the reason's cap (condition 2). ``k=0`` lands here."""
    NO_CHANGE = "no_change"
    """The retry reproduced the triple it was shown (condition 3, D-10)."""
    OSCILLATION = "oscillation"
    """The retry returned to a state already rejected earlier in this chain (condition 4, D-11)."""
    DECLINED = "declined"
    """The model took the escape hatch: a well-formed empty answer."""
    DUPLICATE_REQUEST = "duplicate_request"
    """The next request would be byte-identical to one this chain already sent.

    Happens after an unusable answer under a fixed content prompt; the cache
    would replay the same answer, so another attempt cannot change anything.
    Never after a malformed answer: format repairs carry an attempt-distinct seed.
    """
    NOT_RETRIED = "not_retried"
    """Per-reason policy gives this reason no retries (FR-6.7), or the failure has no reason code."""
    GLOBAL_BUDGET_EXHAUSTED = "global_budget_exhausted"
    """The run-wide retry-call cap was reached (FR-6.2, "globally")."""
    REPAIRED = "repaired"
    """Passage chain only: a malformed attempt-0 answer was re-asked and came back parseable."""
    REFUSED = "refused"
    """The model refused the retry request on safety grounds (``LLMResponse.refused``)."""


EquivalenceMode = Literal["exact", "surface"]
OscillationState = Literal["triple", "triple_reason"]
Disposition = Literal["accepted", "repaired", "discarded", "human_review"]
StepOutcome = Literal["candidate", "malformed", "declined", "no_usable", "refused"]


def _norm(text: str | None) -> str:
    return " ".join((text or "").split()).casefold()


def surface_key(c: Candidate) -> tuple[str, ...]:
    """(subject, predicate, object) surfaces, case- and whitespace-insensitive."""
    return (_norm(c.subject.surface), _norm(c.predicate.surface), _norm(c.object.surface))


def equivalence_key(c: Candidate, mode: EquivalenceMode) -> tuple[object, ...]:
    """What "the same triple" means for no-change and oscillation (D-10/D-11).

    ``exact`` (default) also compares entity types and the evidence span: a retry
    that fixes a type (``ENTITY_TYPE_INVALID``) or re-quotes the evidence
    (``SPAN_UNRESOLVABLE``) *is* a change. ``surface`` counts only the words.
    """
    if mode == "surface":
        return surface_key(c)
    return (*surface_key(c), _norm(c.subject.type), _norm(c.object.type), c.span_start, c.span_end)


@dataclass(frozen=True)
class RetryConfig:
    """The ``retry`` config block. Every field enters the config hash via the CLI.

    ``budget`` is ``k``: the highest ``attempt_index`` a chain may reach. Values
    for open decisions are defaults, not findings (D-08..D-12).
    """

    arm: Arm = Arm.TARGETED
    budget: int = MAX_BUDGET
    #: Per-reason cap on the attempt index, clipped to ``budget`` (FR-6.7, D-09).
    #: Absent reasons use ``budget``; 0 means "never retry this reason".
    reason_budget: Mapping[ReasonCode, int] = field(default_factory=dict)
    resample_temperature: float = 0.7
    seed_base: int = 20260901
    no_change: EquivalenceMode = "exact"
    oscillation_state: OscillationState = "triple"
    abstain_is_fail: bool = False
    on_exhaustion: Literal["discard", "human_review"] = "discard"
    max_retry_calls: int | None = None
    prompt_version: str = "v1"
    #: Reject a repair that leaves blank an entity type the chain's root triple
    #: had (``verify.type_guard.v1``, ENTITY_TYPE_INVALID). Off by default, so
    #: every earlier run keeps its config hash and its meaning. A post-hoc fix
    #: for the blank-type loophole: the verifier skips the type check on a side
    #: whose type is null, and repairs used that to pass.
    forbid_type_drop: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "arm", Arm(self.arm))
        object.__setattr__(
            self, "reason_budget", {ReasonCode(code): int(n) for code, n in self.reason_budget.items()}
        )
        if not 0 <= self.budget <= MAX_BUDGET:
            raise ValueError(
                f"retry budget must be in 0..{MAX_BUDGET} (Candidate.attempt_index), got {self.budget}"
            )
        for code, cap in self.reason_budget.items():
            if cap < 0:
                raise ValueError(f"reason_budget[{code.value}] must be >= 0, got {cap}")
        if self.arm is Arm.RANDOM and not 0.0 < self.resample_temperature <= 2.0:
            raise ValueError(
                "arm=random needs 0 < resample_temperature <= 2: at temperature 0 a cached, "
                "seed-varied resample reproduces the original answer and the control is degenerate"
            )
        if self.no_change not in ("exact", "surface"):
            raise ValueError(f"no_change must be 'exact' or 'surface', got {self.no_change!r}")
        if self.oscillation_state not in ("triple", "triple_reason"):
            raise ValueError(
                f"oscillation_state must be 'triple' or 'triple_reason', got {self.oscillation_state!r}"
            )
        if self.on_exhaustion not in ("discard", "human_review"):
            raise ValueError(f"on_exhaustion must be 'discard' or 'human_review', got {self.on_exhaustion!r}")
        if self.max_retry_calls is not None and self.max_retry_calls < 0:
            raise ValueError("max_retry_calls must be >= 0 or None")

    def cap_for(self, reason: ReasonCode) -> int:
        return min(self.budget, self.reason_budget.get(reason, self.budget))

    @classmethod
    def from_mapping(cls, cfg: Mapping[str, Any]) -> RetryConfig:
        """Build from the composed ``retry:`` block.

        Keys: ``arm``, ``budget``, ``reason_budget``, ``resample_temperature``,
        ``seed_base``, ``no_change``, ``oscillation_state``, ``abstain_is_fail``,
        ``escalate_on_exhaustion``, ``max_retry_calls``, ``prompt_version``.
        The legacy ``targeted: false`` means ``arm: random`` when ``arm`` is absent.
        Unknown keys other than ``enabled``/``targeted`` raise.
        """
        known = {
            "arm", "budget", "reason_budget", "resample_temperature", "seed_base", "no_change",
            "oscillation_state", "abstain_is_fail", "escalate_on_exhaustion", "max_retry_calls",
            "prompt_version", "forbid_type_drop", "enabled", "targeted",
        }  # fmt: skip
        unknown = set(cfg) - known
        if unknown:
            raise ValueError(f"unknown retry config keys: {sorted(unknown)}")
        arm = cfg.get("arm")
        if arm is None:
            arm = Arm.TARGETED if cfg.get("targeted", True) else Arm.RANDOM
        defaults = cls()
        max_calls = cfg.get("max_retry_calls")
        return cls(
            arm=Arm(str(arm)),
            budget=int(cfg.get("budget", defaults.budget)),
            reason_budget={
                ReasonCode(str(k)): int(v) for k, v in dict(cfg.get("reason_budget") or {}).items()
            },
            resample_temperature=float(cfg.get("resample_temperature", defaults.resample_temperature)),
            seed_base=int(cfg.get("seed_base", defaults.seed_base)),
            no_change=cfg.get("no_change", defaults.no_change),
            oscillation_state=cfg.get("oscillation_state", defaults.oscillation_state),
            abstain_is_fail=bool(cfg.get("abstain_is_fail", defaults.abstain_is_fail)),
            on_exhaustion=cfg.get("escalate_on_exhaustion", defaults.on_exhaustion),
            max_retry_calls=None if max_calls is None else int(max_calls),
            prompt_version=str(cfg.get("prompt_version", defaults.prompt_version)),
            forbid_type_drop=bool(cfg.get("forbid_type_drop", defaults.forbid_type_drop)),
        )


@dataclass(frozen=True)
class RetryPrompts:
    """The 8 reason-conditioned templates plus the placebo, loaded and checked up front."""

    by_reason: Mapping[ReasonCode, PromptTemplate]
    placebo: PromptTemplate

    @classmethod
    def load(cls, repo_root: Path, version: str = "v1") -> RetryPrompts:
        by_reason: dict[ReasonCode, PromptTemplate] = {}
        for code in ReasonCode:
            template = load_prompt(Path(repo_root) / retry_prompt_path(code, version))
            _require_vars(template, _TARGETED_VARS)
            by_reason[code] = template
        placebo = load_prompt(Path(repo_root) / "prompts" / "retry" / f"{PLACEBO_PROMPT_NAME}.{version}.md")
        _require_vars(placebo, _PLACEBO_VARS)
        return cls(by_reason=by_reason, placebo=placebo)


def _require_vars(template: PromptTemplate, expected: frozenset[str]) -> None:
    if template.variables != expected:
        raise ValueError(
            f"prompt {template.name}: placeholders {sorted(template.variables)} "
            f"!= required {sorted(expected)}"
        )


@dataclass
class AttemptStep:
    """One retry call and what came of it. Serialised into ``trajectories.jsonl``."""

    attempt_index: int
    triggering_reason: ReasonCode
    prompt_id: str
    temperature: float
    seed: int | None
    response_ref: str
    cached: bool
    input_tokens: int
    output_tokens: int
    outcome: StepOutcome
    n_proposed: int = 0
    cand_id: str | None = None
    decision: str | None = None
    reason_code: ReasonCode | None = None
    anchored: bool = False
    #: True when this attempt answered a MALFORMED response with the shared
    #: format-repair prompt, not a content retry under the arm's policy.
    format_repair: bool = False


@dataclass
class ChainRecord:
    """The trajectory of one rejected candidate (or one malformed attempt-0 answer)."""

    chain_id: str
    passage_id: str
    arm: Arm
    budget: int
    kind: Literal["candidate", "passage"]
    root_cand_id: str | None
    root_reason: ReasonCode | None
    parent_chain_id: str | None = None
    steps: list[AttemptStep] = field(default_factory=list)
    termination: Termination | None = None
    disposition: Disposition | None = None
    accepted_cand_id: str | None = None

    def to_json(self) -> dict[str, Any]:
        return {
            "chain_id": self.chain_id,
            "passage_id": self.passage_id,
            "arm": self.arm.value,
            "budget": self.budget,
            "kind": self.kind,
            "root_cand_id": self.root_cand_id,
            "root_reason": _code(self.root_reason),
            "parent_chain_id": self.parent_chain_id,
            "termination": self.termination.value if self.termination else None,
            "disposition": self.disposition,
            "accepted_cand_id": self.accepted_cand_id,
            "steps": [
                {
                    "attempt_index": s.attempt_index,
                    "triggering_reason": s.triggering_reason.value,
                    "prompt_id": s.prompt_id,
                    "temperature": s.temperature,
                    "seed": s.seed,
                    "response_ref": s.response_ref,
                    "cached": s.cached,
                    "input_tokens": s.input_tokens,
                    "output_tokens": s.output_tokens,
                    "outcome": s.outcome,
                    "n_proposed": s.n_proposed,
                    "cand_id": s.cand_id,
                    "decision": s.decision,
                    "reason_code": _code(s.reason_code),
                    "anchored": s.anchored,
                    "format_repair": s.format_repair,
                }
                for s in self.steps
            ],
        }


def _code(code: ReasonCode | None) -> str | None:
    return code.value if code is not None else None


@dataclass(frozen=True)
class PassageOutcome:
    """Everything one passage produced, in the order rows must be appended."""

    passage_id: str
    attempt0: ExtractionResult
    candidates: tuple[Candidate, ...]
    verdicts: tuple[Verdict, ...]
    chains: tuple[ChainRecord, ...]
    accepted_cand_ids: tuple[str, ...]
    n_candidates_attempt0: int
    n_failed_attempt0: int


@dataclass
class _PassageState:
    passage: Passage
    run_id: str
    config_hash: str
    now: Callable[[], datetime]
    candidates: list[Candidate] = field(default_factory=list)
    verdicts: list[Verdict] = field(default_factory=list)
    chains: list[ChainRecord] = field(default_factory=list)
    accepted: list[str] = field(default_factory=list)
    emitted: set[str] = field(default_factory=set)
    accepted_keys: set[tuple[str, ...]] = field(default_factory=set)


TYPE_GUARD_ID: Final[str] = "verify.type_guard.v1"


def _is_blank_type(type_: str | None) -> bool:
    return not (type_ or "").strip()


def _type_guard_verdict(cand: Candidate, root: Candidate, *, now: datetime) -> Verdict | None:
    """A fail verdict when ``cand`` blanks a type that ``root`` had; ``None`` otherwise.

    The same test as ``n_type_dropped`` in ``scripts/score_vsh.py``.
    """
    for side, new, old in (
        ("subject", cand.subject.type, root.subject.type),
        ("object", cand.object.type, root.object.type),
    ):
        if _is_blank_type(new) and not _is_blank_type(old):
            return Verdict(
                verdict_id=make_verdict_id(cand.cand_id, TYPE_GUARD_ID),
                cand_id=cand.cand_id,
                verifier_id=TYPE_GUARD_ID,
                decision="fail",
                score=0.0,
                reason_code=ReasonCode.ENTITY_TYPE_INVALID,
                detail=(
                    f"The {side} type is blank, but the rejected triple typed it as '{old}'. "
                    "Give the entity a type the schema allows; do not leave it blank."
                ),
                ts=now,
            )
    return None


class RetryController:
    """One controller, three arms. Stateless per passage except the global call counter."""

    def __init__(
        self,
        agent: ExtractionAgent,
        config: RetryConfig,
        *,
        prompts: RetryPrompts | None = None,
        detectors: Sequence[Detector] = (),
        verifiers: Sequence[Verifier] = (),
    ) -> None:
        if prompts is None:
            # Every arm needs them: even ``random`` sends the shared format-repair prompt.
            raise ValueError(f"arm={config.arm.value} needs RetryPrompts")
        self._agent = agent
        self._config = config
        self._prompts = prompts
        self._judges: tuple[tuple[str, Detector | Verifier], ...] = (
            *(("detect", d) for d in detectors),
            *(("verify", v) for v in verifiers),
        )
        self._retry_calls = 0

    @property
    def config(self) -> RetryConfig:
        return self._config

    @property
    def retry_calls(self) -> int:
        """Retry calls issued so far by this controller, cached or not."""
        return self._retry_calls

    # ------------------------------------------------------------------ #
    def process(
        self, passage: Passage, *, run_id: str, config_hash: str, now: Callable[[], datetime]
    ) -> PassageOutcome:
        st = _PassageState(passage=passage, run_id=run_id, config_hash=config_hash, now=now)
        res0 = self._agent.extract(passage, run_id=run_id, config_hash=config_hash, now=now())

        n_failed = 0
        if res0.malformed:
            self._passage_chain(st, res0)
        else:
            failed: list[tuple[Candidate, Verdict | None]] = []
            for cand in res0.candidates:
                failure = self._emit_and_judge(st, cand)
                if failure is False:
                    continue
                failed.append((cand, failure))
            n_failed = len(failed)
            for cand, failure in failed:
                self._candidate_chain(st, cand, failure, parent=None)

        return PassageOutcome(
            passage_id=passage.passage_id,
            attempt0=res0,
            candidates=tuple(st.candidates),
            verdicts=tuple(st.verdicts),
            chains=tuple(st.chains),
            accepted_cand_ids=tuple(st.accepted),
            n_candidates_attempt0=len(res0.candidates),
            n_failed_attempt0=n_failed,
        )

    # ------------------------------------------------------------------ #
    def _emit_and_judge(
        self, st: _PassageState, cand: Candidate, root: Candidate | None = None
    ) -> Verdict | Literal[False] | None:
        """Record ``cand`` and its verdicts. ``False`` = accepted; else the first failing verdict.

        A failure with no reason code (or an abstention under ``abstain_is_fail``)
        is returned as ``None``: rejected, but nothing to condition a retry on.
        ``root`` is the chain's root triple when ``cand`` is a repair; with
        ``forbid_type_drop`` it adds the type-guard verdict.
        """
        st.candidates.append(cand)
        st.emitted.add(cand.cand_id)
        verdicts: list[Verdict] = []
        for component, judge in self._judges:
            for verdict in judge.judge(cand, st.passage, now=st.now()):
                if verdict.cand_id != cand.cand_id:
                    raise ValueError(f"{judge.verifier_id} returned a verdict for another candidate")
                code = verdict.reason_code
                if code is not None and REASON_EMITTER[code] != component:
                    raise ValueError(
                        f"{judge.verifier_id} ({component}) emitted {code.value}, owned by "
                        f"{REASON_EMITTER[code]} (ADR-007)"
                    )
                verdicts.append(verdict)
        if self._config.forbid_type_drop and root is not None:
            guard = _type_guard_verdict(cand, root, now=st.now())
            if guard is not None:
                verdicts.append(guard)
        st.verdicts.extend(verdicts)
        for verdict in verdicts:
            if verdict.decision == "fail" or (verdict.decision == "abstain" and self._config.abstain_is_fail):
                return verdict if verdict.reason_code is not None else None
        st.accepted.append(cand.cand_id)
        st.accepted_keys.add(surface_key(cand))
        return False

    def _stop_reason(self, attempt: int, reason: ReasonCode, has_steps: bool) -> Termination | None:
        cfg = self._config
        if attempt >= cfg.cap_for(reason):
            if attempt >= cfg.budget or has_steps:
                return Termination.BUDGET_EXHAUSTED
            return Termination.NOT_RETRIED
        if cfg.max_retry_calls is not None and self._retry_calls >= cfg.max_retry_calls:
            return Termination.GLOBAL_BUDGET_EXHAUSTED
        return None

    def _call(
        self,
        st: _PassageState,
        shown: Candidate | None,
        reason: ReasonCode,
        detail: str,
        attempt: int,
        sent: set[str],
    ) -> tuple[ExtractionResult, AttemptStep] | None:
        """Issue one retry. ``None`` when the request repeats one this chain already sent."""
        request, prompt_id, seed = self._build_request(st.passage, shown, reason, detail, attempt)
        key = cache_key(request)
        if key in sent:
            return None
        sent.add(key)
        self._retry_calls += 1
        result = self._agent.extract_request(
            st.passage,
            request,
            run_id=st.run_id,
            config_hash=st.config_hash,
            now=st.now(),
            attempt_index=attempt,
            prompt_id=prompt_id,
            retry_of=shown.cand_id if shown is not None else None,
            triggering_reason=reason,
        )
        resp = result.response
        step = AttemptStep(
            attempt_index=attempt,
            triggering_reason=reason,
            prompt_id=prompt_id,
            temperature=request.temperature,
            seed=seed,
            response_ref=resp.cache_ref,
            cached=resp.cached,
            input_tokens=resp.input_tokens,
            output_tokens=resp.output_tokens,
            outcome="refused"
            if result.refused
            else "malformed"
            if result.malformed
            else "declined"
            if result.n_proposed == 0
            else "no_usable",
            n_proposed=result.n_proposed,
            format_repair=reason is ReasonCode.MALFORMED,
        )
        return result, step

    def _candidate_chain(
        self, st: _PassageState, root: Candidate, failure: Verdict | None, *, parent: str | None
    ) -> None:
        cfg = self._config
        reason = failure.reason_code if failure is not None else None
        chain = ChainRecord(
            chain_id=f"chain:{root.cand_id.removeprefix('cand:')}",
            passage_id=st.passage.passage_id,
            arm=cfg.arm,
            budget=cfg.budget,
            kind="candidate",
            root_cand_id=root.cand_id,
            root_reason=reason,
            parent_chain_id=parent,
        )
        st.chains.append(chain)
        if reason is None:
            self._finish(chain, Termination.NOT_RETRIED)
            return

        shown = root
        detail = _detail(failure)
        visited = {self._state(shown, reason)}
        sent: set[str] = set()
        attempt = root.attempt_index

        while True:
            stop = self._stop_reason(attempt, reason, bool(chain.steps))
            if stop is not None:
                self._finish(chain, stop)
                return
            call = self._call(st, shown, reason, detail, attempt + 1, sent)
            if call is None:
                self._finish(chain, Termination.DUPLICATE_REQUEST)
                return
            result, step = call
            attempt += 1
            chain.steps.append(step)

            if result.refused:
                self._finish(chain, Termination.REFUSED)
                return
            if result.malformed:
                reason, detail = ReasonCode.MALFORMED, _malformed_detail(result.response.text)
                continue
            if result.n_proposed == 0:
                self._finish(chain, Termination.DECLINED)
                return
            successor = self._select(st, result.candidates, shown)
            if successor is None:
                continue  # proposals, but none usable as a retry of this triple

            step.outcome = "candidate"
            step.cand_id = successor.cand_id
            step.anchored = surface_key(successor) == surface_key(shown)
            new_failure = self._emit_and_judge(st, successor, root)
            if new_failure is False:
                step.decision = "pass"
                chain.accepted_cand_id = successor.cand_id
                self._finish(chain, Termination.ACCEPTED)
                return
            step.decision = "fail"
            if new_failure is None:
                self._finish(chain, Termination.NOT_RETRIED)
                return
            step.reason_code = new_failure.reason_code
            new_reason = new_failure.reason_code
            assert new_reason is not None  # guaranteed by _emit_and_judge
            if equivalence_key(successor, cfg.no_change) == equivalence_key(shown, cfg.no_change):
                self._finish(chain, Termination.NO_CHANGE)
                return
            state = self._state(successor, new_reason)
            if state in visited:
                self._finish(chain, Termination.OSCILLATION)
                return
            visited.add(state)
            shown, reason, detail = successor, new_reason, _detail(new_failure)

    def _passage_chain(self, st: _PassageState, res0: ExtractionResult) -> None:
        """Attempt 0 was malformed as a whole: there is no candidate to attach a verdict to."""
        cfg = self._config
        chain = ChainRecord(
            chain_id=f"chain:passage:{st.passage.passage_id}",
            passage_id=st.passage.passage_id,
            arm=cfg.arm,
            budget=cfg.budget,
            kind="passage",
            root_cand_id=None,
            root_reason=ReasonCode.MALFORMED,
        )
        st.chains.append(chain)
        reason = ReasonCode.MALFORMED
        detail = _malformed_detail(res0.response.text)
        sent: set[str] = set()
        attempt = 0
        while True:
            stop = self._stop_reason(attempt, reason, bool(chain.steps))
            if stop is not None:
                self._finish(chain, stop)
                return
            call = self._call(st, None, reason, detail, attempt + 1, sent)
            if call is None:
                self._finish(chain, Termination.DUPLICATE_REQUEST)
                return
            result, step = call
            attempt += 1
            chain.steps.append(step)
            if result.refused:
                self._finish(chain, Termination.REFUSED)
                return
            if result.malformed:
                detail = _malformed_detail(result.response.text)
                continue
            if result.n_proposed == 0:
                self._finish(chain, Termination.DECLINED)
                return
            usable = [
                c
                for c in result.candidates
                if c.cand_id not in st.emitted and surface_key(c) not in st.accepted_keys
            ]
            if not usable:
                continue
            step.outcome = "candidate"
            self._finish(chain, Termination.REPAIRED)
            failed: list[tuple[Candidate, Verdict | None]] = []
            for cand in usable:
                failure = self._emit_and_judge(st, cand)
                if failure is not False:
                    failed.append((cand, failure))
            for cand, failure in failed:
                self._candidate_chain(st, cand, failure, parent=chain.chain_id)
            return

    # ------------------------------------------------------------------ #
    def _finish(self, chain: ChainRecord, termination: Termination) -> None:
        chain.termination = termination
        if termination is Termination.ACCEPTED:
            chain.disposition = "accepted"
        elif termination is Termination.REPAIRED:
            chain.disposition = "repaired"
        else:
            chain.disposition = (
                "human_review" if self._config.on_exhaustion == "human_review" else "discarded"
            )

    def _state(self, cand: Candidate, reason: ReasonCode) -> tuple[object, ...]:
        key = equivalence_key(cand, self._config.no_change)
        return (*key, reason.value) if self._config.oscillation_state == "triple_reason" else key

    def _select(
        self, st: _PassageState, proposals: Sequence[Candidate], shown: Candidate
    ) -> Candidate | None:
        """The proposal that is a retry *of* ``shown``; the same rule for every arm.

        A proposal qualifies when its evidence overlaps ``shown``'s or it shares a
        subject, predicate or object surface; the best by (overlap chars, shared
        surfaces) wins, first on ties. Proposals already accepted in this passage,
        or already emitted, are skipped — a resample of the whole passage must not
        re-count a triple that attempt 0 already got right.
        """
        best: Candidate | None = None
        best_score = (0, 0)
        shown_key = surface_key(shown)
        for cand in proposals:
            if cand.cand_id in st.emitted or surface_key(cand) in st.accepted_keys:
                continue
            overlap = max(0, min(cand.span_end, shown.span_end) - max(cand.span_start, shown.span_start))
            shared = sum(a == b for a, b in zip(surface_key(cand), shown_key, strict=True))
            score = (overlap, shared)
            if score > best_score:
                best, best_score = cand, score
        return best

    def _build_request(
        self, passage: Passage, shown: Candidate | None, reason: ReasonCode, detail: str, attempt: int
    ) -> tuple[LLMRequest, str, int | None]:
        base = self._agent.build_request(passage).model_dump()
        cfg = self._config
        assert self._prompts is not None  # loaded for every arm in __init__
        if reason is ReasonCode.MALFORMED:
            # Format repair: identical for every arm (see module docstring). The
            # extractor's own temperature, plus an attempt-distinct seed so a
            # second repair is never byte-identical to the first in ANY arm.
            template = self._prompts.by_reason[ReasonCode.MALFORMED]
            seed = self._seed(passage, shown, attempt)
            text = template.render(
                passage=passage.text, rejected_triple=_render_rejected(shown), detail=detail
            )
            request = LLMRequest.model_validate({**base, "prompt_text": text, "seed": seed})
            return request, template.prompt_id, seed
        if cfg.arm is Arm.RANDOM:
            seed = self._seed(passage, shown, attempt)
            request = LLMRequest.model_validate(
                {**base, "temperature": cfg.resample_temperature, "seed": seed}
            )
            return request, self._agent.prompt_id, seed
        values = {"passage": passage.text, "rejected_triple": _render_rejected(shown)}
        if cfg.arm is Arm.PLACEBO:
            template = self._prompts.placebo
        else:
            template = self._prompts.by_reason[reason]
            values["detail"] = detail
        request = LLMRequest.model_validate({**base, "prompt_text": template.render(**values)})
        return request, template.prompt_id, None

    def _seed(self, passage: Passage, shown: Candidate | None, attempt: int) -> int:
        """Stable across runs (no run_id), distinct per chain and attempt, so resumes replay the cache."""
        anchor = triple_fingerprint(shown) if shown is not None else "passage"
        blob = f"{self._config.seed_base}|{passage.passage_id}|{anchor}|{attempt}".encode()
        return int.from_bytes(hashlib.sha256(blob).digest()[:4], "big") & 0x7FFFFFFF


def _detail(verdict: Verdict | None) -> str:
    if verdict is None or verdict.reason_code is None:
        return ""
    return verdict.detail or _PLAIN_MEANING[verdict.reason_code]


def _malformed_detail(text: str) -> str:
    excerpt = json.dumps(text[:_EXCERPT_CHARS], ensure_ascii=False)
    more = " (truncated)" if len(text) > _EXCERPT_CHARS else ""
    return f"{_PLAIN_MEANING[ReasonCode.MALFORMED]} It began: {excerpt}{more}"


def _render_rejected(shown: Candidate | None) -> str:
    if shown is None:
        return "none - your previous answer could not be read, so no triple was extracted from it"
    triple = {
        "subject": {"surface": shown.subject.surface, "type": shown.subject.type},
        "predicate": {"surface": shown.predicate.surface},
        "object": {"surface": shown.object.surface, "type": shown.object.type},
        "span_text": shown.span_text,
    }
    return (
        json.dumps(triple, ensure_ascii=False)
        + f"\n(the quoted evidence is characters {shown.span_start}-{shown.span_end} of the passage)"
    )
