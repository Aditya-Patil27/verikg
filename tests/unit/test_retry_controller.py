"""Retry controller, arms, termination and accounting — stub provider, stub judges, no network."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path

import orjson
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from verikg.common.cache import ResponseCache, cache_key
from verikg.common.cost import CostMeter
from verikg.common.jsonl import read_rows
from verikg.common.llm import CachedLLMClient
from verikg.common.llm_types import LLMRequest, LLMResponse
from verikg.common.providers.stub import StubProvider, estimate_tokens
from verikg.common.reasons import ReasonCode
from verikg.common.run import RunDir
from verikg.common.schemas import Candidate, Passage, Verdict
from verikg.extract.agent import ExtractionAgent, ExtractorConfig
from verikg.extract.prompt import load_prompt
from verikg.retry.controller import (
    Arm,
    PassageOutcome,
    RetryConfig,
    RetryController,
    RetryPrompts,
    Termination,
)
from verikg.retry.judges import StubDetector, StubVerifier, make_verdict_id
from verikg.retry.runner import TRAJECTORIES_FILENAME, run_retry

REPO = Path(__file__).resolve().parents[2]
NOW = datetime(2026, 9, 13, 10, 0, 0, tzinfo=UTC)
RUN_ID = "run_2026_09_13_abc123"
CFG_HASH = "cfg:0123456789ab"
PROMPTS = RetryPrompts.load(REPO)

S1 = "Aspirin is commonly used to relieve headache."
S2 = "Long-term aspirin use was associated with gastrointestinal bleeding."
TEXT = f"{S1} {S2}"
PASSAGE = Passage(
    passage_id="psg:0001", doc_id="doc:pubmed:1", start=0, end=len(TEXT), text=TEXT, segmenter_id="test.v1"
)
RETRY_PREFIXES = ("You previously extracted",)
MALFORMED_MARK = "could not be read as JSON in the required shape"


def now() -> datetime:
    return NOW


def triple(
    predicate: str, span: str = S1, subject: str = "Aspirin", obj: str = "headache"
) -> dict[str, object]:
    return {
        "subject": {"surface": subject, "type": "Drug"},
        "predicate": {"surface": predicate},
        "object": {"surface": obj, "type": "Disease"},
        "span_text": span,
    }


def answer(*triples: dict[str, object]) -> str:
    return json.dumps({"triples": list(triples)})


def is_retry(req: LLMRequest) -> bool:
    return req.prompt_text.startswith(RETRY_PREFIXES)


def shown_predicate(req: LLMRequest) -> str | None:
    """The predicate of the rejected triple rendered into a retry prompt."""
    lines = req.prompt_text.splitlines()
    idx = lines.index("REJECTED TRIPLE") + 1
    try:
        return str(json.loads(lines[idx])["predicate"]["surface"])
    except ValueError:
        return None


class RuleVerifier:
    """Fails any candidate whose predicate is in ``bad``, with a fixed verify-owned reason."""

    def __init__(self, bad: Sequence[str], reason: ReasonCode = ReasonCode.RELATION_UNKNOWN) -> None:
        self.verifier_id = "verify.rule.v1"
        self._bad = set(bad)
        self._reason = reason

    def judge(self, candidate: Candidate, passage: Passage, *, now: datetime) -> list[Verdict]:
        failed = candidate.predicate.surface in self._bad
        return [
            Verdict(
                verdict_id=make_verdict_id(candidate.cand_id, self.verifier_id),
                cand_id=candidate.cand_id,
                verifier_id=self.verifier_id,
                decision="fail" if failed else "pass",
                reason_code=self._reason if failed else None,
                detail=f"'{candidate.predicate.surface}' is not a schema relation" if failed else None,
                ts=now,
            )
        ]


class Recorder:
    """StubProvider responder wrapper that remembers every request it answered."""

    def __init__(self, fn: Callable[[LLMRequest], str]) -> None:
        self.fn = fn
        self.requests: list[LLMRequest] = []

    def __call__(self, req: LLMRequest) -> str:
        self.requests.append(req)
        return self.fn(req)


REFUSE = "<<refuse>>"


class RefusingStub(StubProvider):
    """The stub, except that a responder answer of :data:`REFUSE` comes back as a safety refusal."""

    def complete(self, req: LLMRequest) -> LLMResponse:
        resp = super().complete(req)
        if resp.text == REFUSE:
            return resp.model_copy(update={"text": "", "finish_reason": "refusal:bio"})
        return resp


def make_agent(
    responder: Callable[[LLMRequest], str], *, cache: Path | None = None, meter: CostMeter | None = None
) -> ExtractionAgent:
    client = CachedLLMClient(
        RefusingStub(responder=responder), cache=ResponseCache(cache) if cache else None, meter=meter
    )
    prompt = load_prompt(REPO / "prompts" / "extract.v1.md")
    return ExtractionAgent(client, prompt, ExtractorConfig(provider="stub", model_id="stub-1.0"))


def make_controller(
    responder: Callable[[LLMRequest], str],
    *,
    arm: Arm = Arm.TARGETED,
    budget: int = 3,
    verifiers: Sequence[object] = (),
    detectors: Sequence[object] = (),
    cache: Path | None = None,
    meter: CostMeter | None = None,
    **cfg: object,
) -> RetryController:
    return RetryController(
        make_agent(responder, cache=cache, meter=meter),
        RetryConfig(arm=arm, budget=budget, **cfg),  # type: ignore[arg-type]
        prompts=PROMPTS,
        detectors=detectors,  # type: ignore[arg-type]
        verifiers=verifiers,  # type: ignore[arg-type]
    )


def process(controller: RetryController, passage: Passage = PASSAGE) -> PassageOutcome:
    return controller.process(passage, run_id=RUN_ID, config_hash=CFG_HASH, now=now)


# --------------------------------------------------------------------------- #
# prompts
# --------------------------------------------------------------------------- #
def test_every_reason_code_has_a_loadable_retry_prompt() -> None:
    assert set(PROMPTS.by_reason) == set(ReasonCode)
    for code, template in PROMPTS.by_reason.items():
        assert template.variables == {"passage", "rejected_triple", "detail"}, code
        assert '{"triples": []}' in template.body, f"{code} lacks the escape hatch"
    assert PROMPTS.placebo.variables == {"passage", "rejected_triple"}
    assert '{"triples": []}' in PROMPTS.placebo.body


def test_targeted_and_placebo_prompts_render_the_right_information() -> None:
    def respond(req: LLMRequest) -> str:
        return answer(triple("cures")) if not is_retry(req) else answer()

    targeted = Recorder(respond)
    process(make_controller(targeted, verifiers=[RuleVerifier(["cures"])]))
    t_prompt = targeted.requests[1].prompt_text
    assert TEXT in t_prompt and '"cures"' in t_prompt
    assert "'cures' is not a schema relation" in t_prompt  # Verdict.detail, verbatim
    assert "characters 0-45" in t_prompt  # evidence offsets
    assert "{{" not in t_prompt

    placebo = Recorder(respond)
    process(make_controller(placebo, arm=Arm.PLACEBO, verifiers=[RuleVerifier(["cures"])]))
    p_prompt = placebo.requests[1].prompt_text
    assert TEXT in p_prompt and '"cures"' in p_prompt and "This triple was rejected." in p_prompt
    assert "not a schema relation" not in p_prompt
    assert "HOW TO FIX" not in p_prompt
    assert all(code.value not in p_prompt for code in ReasonCode)
    assert "{{" not in p_prompt


# --------------------------------------------------------------------------- #
# termination conditions
# --------------------------------------------------------------------------- #
def test_accepted_retry_is_a_linked_candidate_with_its_own_verdict() -> None:
    def respond(req: LLMRequest) -> str:
        return answer(triple("treats")) if is_retry(req) else answer(triple("cures"))

    out = process(make_controller(respond, verifiers=[RuleVerifier(["cures"])]))
    root, retry = out.candidates
    (chain,) = out.chains
    assert chain.termination is Termination.ACCEPTED and chain.disposition == "accepted"
    assert retry.attempt_index == 1 and retry.retry_of == root.cand_id
    assert retry.triggering_reason is ReasonCode.RELATION_UNKNOWN
    assert retry.prompt_id.startswith("relation_unknown.v1#sha256:")
    assert [v.cand_id for v in out.verdicts] == [root.cand_id, retry.cand_id]
    assert out.accepted_cand_ids == (retry.cand_id,)
    assert (out.n_candidates_attempt0, out.n_failed_attempt0) == (1, 1)


def test_no_change_fires_and_counts_as_anchoring() -> None:
    out = process(make_controller(lambda _r: answer(triple("cures")), verifiers=[RuleVerifier(["cures"])]))
    (chain,) = out.chains
    assert chain.termination is Termination.NO_CHANGE
    assert len(chain.steps) == 1 and chain.steps[0].anchored
    assert out.accepted_cand_ids == ()


def test_oscillation_fires_when_a_rejected_state_recurs() -> None:
    def respond(req: LLMRequest) -> str:
        if not is_retry(req):
            return answer(triple("cures"))
        return answer(triple("fixes" if shown_predicate(req) == "cures" else "cures"))

    out = process(make_controller(respond, verifiers=[RuleVerifier(["cures", "fixes"])]))
    (chain,) = out.chains
    assert chain.termination is Termination.OSCILLATION
    assert [s.attempt_index for s in chain.steps] == [1, 2]
    assert not chain.steps[1].anchored  # it returned to attempt 0's triple, not the one just shown


@pytest.mark.parametrize("budget", [1, 2, 3])
def test_budget_exhausted_never_exceeds_k(budget: int) -> None:
    preds = ["p0", "p1", "p2", "p3", "p4"]

    def respond(req: LLMRequest) -> str:
        if not is_retry(req):
            return answer(triple("p0"))
        return answer(triple(preds[preds.index(str(shown_predicate(req))) + 1]))

    out = process(make_controller(respond, budget=budget, verifiers=[RuleVerifier(preds)]))
    (chain,) = out.chains
    assert chain.termination is Termination.BUDGET_EXHAUSTED and chain.disposition == "discarded"
    assert max(c.attempt_index for c in out.candidates) == budget
    assert len(chain.steps) == budget


def test_declined_on_explicit_empty_answer() -> None:
    def respond(req: LLMRequest) -> str:
        return answer() if is_retry(req) else answer(triple("cures"))

    out = process(make_controller(respond, verifiers=[RuleVerifier(["cures"])]))
    (chain,) = out.chains
    assert chain.termination is Termination.DECLINED
    assert chain.steps[0].outcome == "declined" and len(out.candidates) == 1


def test_refused_retry_ends_the_chain_as_refused() -> None:
    def respond(req: LLMRequest) -> str:
        return REFUSE if is_retry(req) else answer(triple("cures"))

    out = process(make_controller(respond, verifiers=[RuleVerifier(["cures"])]))
    (chain,) = out.chains
    assert chain.termination is Termination.REFUSED and chain.disposition == "discarded"
    assert [s.outcome for s in chain.steps] == ["refused"] and len(out.candidates) == 1


def test_refused_attempt0_opens_no_chain_and_is_counted(tmp_path: Path) -> None:
    results, run, recorder, _ = run_arm(tmp_path, Arm.TARGETED, lambda _req: REFUSE)
    assert len(recorder.requests) == 1  # no format repair: a refusal is not malformed
    assert results["n_refused_attempt0"] == 1 and results["n_malformed_attempt0"] == 0
    assert results["extra_calls"] == 0
    assert (run.path / TRAJECTORIES_FILENAME).read_bytes() == b""


def test_malformed_retry_is_an_attempt_and_triggers_the_malformed_prompt() -> None:
    def respond(req: LLMRequest) -> str:
        if not is_retry(req):
            return answer(triple("cures"))
        return answer(triple("treats")) if MALFORMED_MARK in req.prompt_text else "not json at all"

    out = process(make_controller(respond, verifiers=[RuleVerifier(["cures"])]))
    (chain,) = out.chains
    assert [s.outcome for s in chain.steps] == ["malformed", "candidate"]
    assert chain.termination is Termination.ACCEPTED
    root, retry = out.candidates
    assert retry.attempt_index == 2 and retry.retry_of == root.cand_id
    assert retry.triggering_reason is ReasonCode.MALFORMED


def test_duplicate_request_stops_a_fixed_prompt_that_cannot_change() -> None:
    unrelated = triple("causes", span=S2, subject="Long-term use", obj="bleeding")

    def respond(req: LLMRequest) -> str:
        return answer(unrelated) if is_retry(req) else answer(triple("cures"))

    out = process(make_controller(respond, verifiers=[RuleVerifier(["cures", "causes"])]))
    (chain,) = out.chains
    assert [s.outcome for s in chain.steps] == ["no_usable"]
    assert chain.termination is Termination.DUPLICATE_REQUEST


def test_per_reason_budget_zero_means_not_retried() -> None:
    recorder = Recorder(lambda _r: answer(triple("cures")))
    out = process(
        make_controller(
            recorder, verifiers=[RuleVerifier(["cures"])], reason_budget={ReasonCode.RELATION_UNKNOWN: 0}
        )
    )
    assert out.chains[0].termination is Termination.NOT_RETRIED
    assert len(recorder.requests) == 1


def test_global_retry_call_cap() -> None:
    out = process(
        make_controller(
            lambda _r: answer(triple("cures")), verifiers=[RuleVerifier(["cures"])], max_retry_calls=0
        )
    )
    assert out.chains[0].termination is Termination.GLOBAL_BUDGET_EXHAUSTED


def test_malformed_attempt_zero_opens_a_passage_chain() -> None:
    def respond(req: LLMRequest) -> str:
        return answer(triple("treats")) if is_retry(req) else "{broken"

    out = process(make_controller(respond, verifiers=[RuleVerifier(["cures"])]))
    (chain,) = out.chains
    assert chain.kind == "passage" and chain.termination is Termination.REPAIRED
    (cand,) = out.candidates
    assert cand.attempt_index == 1 and cand.retry_of is None
    assert cand.triggering_reason is ReasonCode.MALFORMED
    assert out.accepted_cand_ids == (cand.cand_id,)


def test_human_review_disposition() -> None:
    out = process(
        make_controller(
            lambda _r: answer(triple("cures")),
            verifiers=[RuleVerifier(["cures"])],
            on_exhaustion="human_review",
        )
    )
    assert out.chains[0].disposition == "human_review"


# --------------------------------------------------------------------------- #
# k = 0 is verify-and-discard
# --------------------------------------------------------------------------- #
def verify_and_discard(
    agent: ExtractionAgent, judges: Sequence[object]
) -> tuple[list[Candidate], list[Verdict]]:
    res = agent.extract(PASSAGE, run_id=RUN_ID, config_hash=CFG_HASH, now=NOW)
    verdicts = [v for c in res.candidates for j in judges for v in j.judge(c, PASSAGE, now=NOW)]  # type: ignore[attr-defined]
    return list(res.candidates), verdicts


@pytest.mark.parametrize("arm", list(Arm))
def test_k0_is_bit_identical_to_verify_and_discard(arm: Arm) -> None:
    def respond(req: LLMRequest) -> str:
        return answer(triple("cures"), triple("associated_with", span=S2, obj="gastrointestinal bleeding"))

    judges = [StubDetector(fail_rate=0.5), RuleVerifier(["cures"])]
    recorder = Recorder(respond)
    controller = RetryController(
        make_agent(recorder), RetryConfig(arm=arm, budget=0), prompts=PROMPTS,
        detectors=[judges[0]], verifiers=[judges[1]],  # type: ignore[list-item]
    )  # fmt: skip
    out = process(controller)
    cands, verdicts = verify_and_discard(make_agent(respond), judges)

    dump = lambda rows: [orjson.dumps(r.model_dump(mode="json")) for r in rows]  # noqa: E731
    assert dump(out.candidates) == dump(cands)
    assert dump(out.verdicts) == dump(verdicts)
    assert len(recorder.requests) == 1
    assert all(c.termination is Termination.BUDGET_EXHAUSTED and not c.steps for c in out.chains)


# --------------------------------------------------------------------------- #
# random arm
# --------------------------------------------------------------------------- #
def test_random_arm_resamples_the_original_request_with_distinct_seeds(tmp_path: Path) -> None:
    def respond(req: LLMRequest) -> str:
        return answer(triple(f"rel{req.seed}" if req.seed is not None else "cures"))

    recorder = Recorder(respond)
    out = process(
        make_controller(
            recorder, arm=Arm.RANDOM, cache=tmp_path / "cache", verifiers=[StubVerifier(fail_rate=1.0)],
            resample_temperature=0.8,
        )
    )  # fmt: skip
    first, *retries = recorder.requests
    assert len(retries) == 3
    assert first.seed is None
    seeds = [r.seed for r in retries]
    assert None not in seeds and len(set(seeds)) == 3
    assert len({cache_key(r) for r in recorder.requests}) == 4
    for r in retries:
        assert r.prompt_text == first.prompt_text
        assert r.temperature == 0.8
        assert r.thinking_level == first.thinking_level
    (chain,) = out.chains
    assert chain.termination is Termination.BUDGET_EXHAUSTED
    assert all(s.prompt_id.startswith("extract.v1#") for s in chain.steps)
    assert [s.seed for s in chain.steps] == seeds


def test_random_arm_seeds_are_stable_across_runs() -> None:
    def seeds(run_id: str) -> list[int | None]:
        rec = Recorder(lambda r: answer(triple(f"rel{r.seed}")))
        c = make_controller(rec, arm=Arm.RANDOM, verifiers=[StubVerifier(fail_rate=1.0)])
        c.process(PASSAGE, run_id=run_id, config_hash=CFG_HASH, now=now)
        return [r.seed for r in rec.requests]

    assert seeds(RUN_ID) == seeds("run_2026_09_14_def456")


def test_random_arm_refuses_temperature_zero() -> None:
    with pytest.raises(ValueError, match="degenerate"):
        RetryConfig(arm=Arm.RANDOM, resample_temperature=0.0)


def test_from_mapping_reads_legacy_targeted_flag() -> None:
    cfg = RetryConfig.from_mapping({"enabled": True, "budget": 2, "targeted": False})
    assert cfg.arm is Arm.RANDOM and cfg.budget == 2
    with pytest.raises(ValueError, match="unknown"):
        RetryConfig.from_mapping({"bogus": 1})
    with pytest.raises(ValueError, match=r"0\.\.3"):
        RetryConfig(budget=4)


# --------------------------------------------------------------------------- #
# judges
# --------------------------------------------------------------------------- #
def test_stub_judges_respect_reason_ownership() -> None:
    with pytest.raises(ValueError, match="may not emit"):
        StubVerifier(reasons=[ReasonCode.NO_SPAN_SUPPORT])
    with pytest.raises(ValueError, match="may not emit"):
        StubDetector(reasons=[ReasonCode.RANGE_VIOLATION])


def test_controller_rejects_a_judge_emitting_a_foreign_code() -> None:
    wrong = RuleVerifier(["cures"], reason=ReasonCode.NO_SPAN_SUPPORT)
    with pytest.raises(ValueError, match="ADR-007"):
        process(make_controller(lambda _r: answer(triple("cures")), verifiers=[wrong]))


# --------------------------------------------------------------------------- #
# runner: rows, trajectories, accounting
# --------------------------------------------------------------------------- #
def run_arm(
    tmp_path: Path, arm: Arm, respond: Callable[[LLMRequest], str]
) -> tuple[dict[str, object], RunDir, Recorder, CostMeter]:
    meter = CostMeter()
    recorder = Recorder(respond)
    controller = make_controller(recorder, arm=arm, meter=meter, verifiers=[RuleVerifier(["cures"])])
    run = RunDir.create({"arm": arm.value}, runs_root=tmp_path / arm.value, now=NOW)
    results = run_retry([PASSAGE], controller, run, now=now, meter=meter)
    return results, run, recorder, meter


@pytest.mark.parametrize("arm", list(Arm))
def test_runner_accounts_calls_and_tokens_per_arm(tmp_path: Path, arm: Arm) -> None:
    def respond(req: LLMRequest) -> str:
        return answer(triple("cures")) if req.seed is None and not is_retry(req) else answer(triple("treats"))

    results, run, recorder, meter = run_arm(tmp_path, arm, respond)
    retries = recorder.requests[1:]
    assert results["arm"] == arm.value and results["k"] == 3
    assert results["extra_calls"] == len(retries) == 1
    assert results["extra_input_tokens"] == sum(estimate_tokens(r.prompt_text) for r in retries)
    assert results["extra_output_tokens"] == sum(estimate_tokens(respond(r)) for r in retries)
    assert meter.snapshot()["n_calls"] == 1 + results["extra_api_calls"]  # type: ignore[operator]
    assert (results["n_failed_attempt0"], results["n_recovered"], results["n_final_accepted"]) == (1, 1, 1)
    per_reason = results["per_reason"]
    assert per_reason["RELATION_UNKNOWN"] == {
        "attempts": 1,
        "recoveries": 1,
        "chains": 1,
        "chains_recovered": 1,
    }  # type: ignore[index]
    assert results["terminations"]["accepted"] == 1  # type: ignore[index]

    cands = list(read_rows(run.table_path("candidates"), table="candidates"))
    verdicts = list(read_rows(run.table_path("verdicts"), table="verdicts"))
    assert [c.attempt_index for c in cands] == [0, 1]  # type: ignore[attr-defined]
    assert len(verdicts) == 2
    (traj,) = [orjson.loads(line) for line in (run.path / TRAJECTORIES_FILENAME).read_bytes().splitlines()]
    assert traj["termination"] == "accepted" and traj["steps"][0]["cand_id"] == cands[1].cand_id
    assert run.is_complete()


def test_runner_counts_anchoring(tmp_path: Path) -> None:
    results, *_ = run_arm(tmp_path, Arm.TARGETED, lambda _r: answer(triple("cures")))
    assert results["n_anchored"] == 1
    assert results["terminations"]["no_change"] == 1  # type: ignore[index]
    assert results["n_recovered"] == 0 and results["n_final_accepted"] == 0


# --------------------------------------------------------------------------- #
# format repair is shared by every arm; arms differ only on content failures
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("arm", list(Arm))
def test_all_malformed_spends_the_same_budget_in_every_arm(tmp_path: Path, arm: Arm) -> None:
    results, run, recorder, _ = run_arm(tmp_path, arm, lambda _r: "not json")
    retries = recorder.requests[1:]
    assert results["extra_calls"] == results["n_format_repairs"] == 3
    assert results["n_content_retries"] == 0
    assert results["terminations"]["budget_exhausted"] == 1  # type: ignore[index]
    assert all(r.prompt_text.startswith(RETRY_PREFIXES) and MALFORMED_MARK in r.prompt_text for r in retries)
    assert len({r.seed for r in retries}) == 3 and None not in {r.seed for r in retries}
    assert all(r.temperature == recorder.requests[0].temperature for r in retries)
    (traj,) = [orjson.loads(line) for line in (run.path / TRAJECTORIES_FILENAME).read_bytes().splitlines()]
    assert [s["attempt_index"] for s in traj["steps"]] == [1, 2, 3]
    assert all(s["format_repair"] and s["prompt_id"].startswith("malformed.v1#") for s in traj["steps"])


def test_all_malformed_repair_requests_are_identical_across_arms() -> None:
    prompts = {}
    for arm in Arm:
        rec = Recorder(lambda _r: "not json")
        process(make_controller(rec, arm=arm, verifiers=[RuleVerifier(["cures"])]))
        prompts[arm] = [cache_key(r) for r in rec.requests]
    assert prompts[Arm.TARGETED] == prompts[Arm.PLACEBO] == prompts[Arm.RANDOM]


@pytest.mark.parametrize("arm", list(Arm))
def test_malformed_then_valid_repairs_in_every_arm(arm: Arm) -> None:
    def respond(req: LLMRequest) -> str:
        return answer(triple("treats")) if MALFORMED_MARK in req.prompt_text else "not json"

    out = process(make_controller(respond, arm=arm, verifiers=[RuleVerifier(["cures"])]))
    (chain,) = out.chains
    assert chain.termination is Termination.REPAIRED
    assert [s.format_repair for s in chain.steps] == [True]
    (cand,) = out.candidates
    assert cand.triggering_reason is ReasonCode.MALFORMED and out.accepted_cand_ids == (cand.cand_id,)


@pytest.mark.parametrize("arm", list(Arm))
def test_malformed_content_retry_is_followed_by_a_format_repair(arm: Arm) -> None:
    def respond(req: LLMRequest) -> str:
        if MALFORMED_MARK in req.prompt_text:
            return answer(triple("treats"))
        if is_retry(req) or req.seed is not None:
            return "not json"  # the arm's content retry comes back malformed
        return answer(triple("cures"))

    out = process(make_controller(respond, arm=arm, verifiers=[RuleVerifier(["cures"])]))
    (chain,) = out.chains
    assert [s.format_repair for s in chain.steps] == [False, True]
    assert chain.termination is Termination.ACCEPTED


def test_content_failure_retries_still_differ_by_arm() -> None:
    def respond(req: LLMRequest) -> str:
        return answer() if is_retry(req) or req.seed is not None else answer(triple("cures"))

    sent: dict[Arm, LLMRequest] = {}
    for arm in Arm:
        rec = Recorder(respond)
        out = process(make_controller(rec, arm=arm, verifiers=[RuleVerifier(["cures"])]))
        assert [s.format_repair for s in out.chains[0].steps] == [False]
        first, sent[arm] = rec.requests
    detail = "'cures' is not a schema relation"
    assert detail in sent[Arm.TARGETED].prompt_text
    assert detail not in sent[Arm.PLACEBO].prompt_text
    assert "This triple was rejected." in sent[Arm.PLACEBO].prompt_text
    assert sent[Arm.RANDOM].prompt_text == first.prompt_text and sent[Arm.RANDOM].seed is not None


# --------------------------------------------------------------------------- #
# fuzz: termination, budget and chain integrity
# --------------------------------------------------------------------------- #
PREDICATES = ["treats", "cures", "causes", "fixes", "associated_with"]


def chaotic(salt: str) -> Callable[[LLMRequest], str]:
    """A pure-function responder that mixes good, bad, empty, malformed and unrelated answers."""

    def respond(req: LLMRequest) -> str:
        h = hashlib.sha256(f"{salt}|{req.prompt_text}|{req.seed}".encode()).digest()
        kind = h[0] % 6
        if kind == 0:
            return "not json"
        if kind == 1:
            return answer()
        items = [
            triple(PREDICATES[h[i] % len(PREDICATES)], span=(S1, S2)[h[i + 1] % 2])
            for i in range(1, 1 + kind % 3 + 1)
        ]
        return answer(*items)

    return respond


def check_invariants(outcomes: Sequence[PassageOutcome], budget: int) -> None:
    for out in outcomes:
        by_id = {c.cand_id: c for c in out.candidates}
        assert len(by_id) == len(out.candidates), "duplicate cand_id"
        judged = {v.cand_id for v in out.verdicts}
        assert judged <= set(by_id)
        for c in out.candidates:
            assert 0 <= c.attempt_index <= budget
            if c.attempt_index == 0:
                assert c.retry_of is None and c.triggering_reason is None
            else:
                assert c.triggering_reason is not None
                if c.retry_of is not None:
                    parent = by_id[c.retry_of]
                    assert parent.attempt_index < c.attempt_index
        for chain in out.chains:
            assert chain.termination is not None and chain.disposition is not None
            assert len(chain.steps) <= budget
            idx = [s.attempt_index for s in chain.steps]
            assert idx == sorted(set(idx)) and all(1 <= i <= budget for i in idx)
        assert set(out.accepted_cand_ids) <= set(by_id)


@settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    arm=st.sampled_from(list(Arm)),
    budget=st.integers(min_value=0, max_value=3),
    salt=st.text(min_size=0, max_size=6),
    fail_rate=st.floats(min_value=0.0, max_value=1.0),
    key=st.sampled_from(["content", "cand_id"]),
    no_change=st.sampled_from(["exact", "surface"]),
    oscillation_state=st.sampled_from(["triple", "triple_reason"]),
)
def test_fuzz_never_exceeds_k_and_keeps_chains_intact(
    arm: Arm, budget: int, salt: str, fail_rate: float, key: str, no_change: str, oscillation_state: str
) -> None:
    controller = make_controller(
        chaotic(salt), arm=arm, budget=budget, no_change=no_change, oscillation_state=oscillation_state,
        detectors=[StubDetector(fail_rate=fail_rate / 2, salt=salt, key=key)],  # type: ignore[arg-type]
        verifiers=[StubVerifier(fail_rate=fail_rate, salt=salt, key=key)],  # type: ignore[arg-type]
    )  # fmt: skip
    check_invariants([process(controller)], budget)


@pytest.mark.parametrize("arm", list(Arm))
def test_termination_fuzz_over_500_passages(arm: Arm) -> None:
    controller = make_controller(
        chaotic(arm.value),
        arm=arm,
        detectors=[StubDetector(fail_rate=0.3)],
        verifiers=[StubVerifier(fail_rate=0.5)],
    )
    outcomes = []
    for i in range(500):
        p = PASSAGE.model_copy(update={"passage_id": f"psg:{i:04d}"})
        outcomes.append(process(controller, p))
    check_invariants(outcomes, 3)
    assert controller.retry_calls <= 3 * sum(len(o.chains) for o in outcomes)


# --------------------------------------------------------------------------- #
# type-drop guard (post-hoc fix for the blank-type loophole)
# --------------------------------------------------------------------------- #
def _blank_object(predicate: str) -> dict[str, object]:
    t = triple(predicate)
    t["object"] = {"surface": "headache", "type": None}
    return t


def _type_drop_responder(req: LLMRequest) -> str:
    """Attempt 0 says 'cures' (rejected); every retry says 'treats' with the object type blanked.

    A random-arm resample re-sends the extraction prompt at a temperature above 0.
    """
    first_try = not is_retry(req) and req.temperature == 0
    return answer(triple("cures")) if first_try else answer(_blank_object("treats"))


def test_type_drop_passes_without_the_guard() -> None:
    out = process(make_controller(_type_drop_responder, verifiers=[RuleVerifier(["cures"])]))
    (chain,) = out.chains
    assert chain.termination is Termination.ACCEPTED
    accepted = next(c for c in out.candidates if c.cand_id == chain.accepted_cand_id)
    assert accepted.object.type is None


def test_guard_rejects_a_repair_that_blanks_a_root_type() -> None:
    rec = Recorder(_type_drop_responder)
    out = process(make_controller(rec, verifiers=[RuleVerifier(["cures"])], forbid_type_drop=True))
    (chain,) = out.chains
    assert chain.termination is not Termination.ACCEPTED
    assert chain.accepted_cand_id is None
    guard = [v for v in out.verdicts if v.verifier_id == "verify.type_guard.v1"]
    assert guard and all(v.decision == "fail" for v in guard)
    assert guard[0].reason_code is ReasonCode.ENTITY_TYPE_INVALID
    assert "object type is blank" in (guard[0].detail or "")
    assert "'Disease'" in (guard[0].detail or "")
    # the next targeted retry is told why
    assert "object type is blank" in rec.requests[2].prompt_text


def test_guard_lets_a_typed_repair_through_and_skips_first_try() -> None:
    def respond(req: LLMRequest) -> str:
        if not is_retry(req):
            return answer(triple("cures"), _blank_object("treats"))  # first try may be blank
        return answer(triple("treats", obj="headache relief"))

    out = process(make_controller(respond, verifiers=[RuleVerifier(["cures"])], forbid_type_drop=True))
    assert not any(v.verifier_id == "verify.type_guard.v1" for v in out.verdicts)
    (chain,) = out.chains
    assert chain.termination is Termination.ACCEPTED


def test_guard_applies_to_every_arm() -> None:
    for arm in (Arm.RANDOM, Arm.PLACEBO):
        out = process(
            make_controller(
                _type_drop_responder, arm=arm, verifiers=[RuleVerifier(["cures"])], forbid_type_drop=True
            )
        )
        assert all(ch.accepted_cand_id is None for ch in out.chains), arm
        assert any(v.verifier_id == "verify.type_guard.v1" for v in out.verdicts), arm


def test_from_mapping_reads_forbid_type_drop() -> None:
    assert RetryConfig.from_mapping({"forbid_type_drop": True}).forbid_type_drop is True
    assert RetryConfig.from_mapping({}).forbid_type_drop is False
