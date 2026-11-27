"""Unit tests for scripts/score_policy.py using synthetic fixtures."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))

from score_agreement import entity_pair  # noqa: E402
from score_policy import compare, first_try_passes, policy_graphs  # noqa: E402
from verikg.common.schemas import Candidate  # noqa: E402
from verikg.eval.pair_match import PassageScore  # noqa: E402

PSG = "psg:pubmed:1:0"


def _ref(n: str) -> str:
    return "cache:sha256:" + n * 64


def _cand(cand_id: str, attempt: int = 0, response: str = "b", obj: str = "headache") -> Candidate:
    return Candidate(
        cand_id=f"cand:{cand_id:0>64}",
        passage_id=PSG,
        run_id="run_2026_11_27_aaaaaa",
        config_hash="cfg:0123456789ab",
        attempt_index=attempt,
        subject={"surface": "Aspirin", "type": "Drug"},
        predicate={"surface": "decreases"},
        object={"surface": obj, "type": "Disease"},
        span_start=0,
        span_end=10,
        span_text="test span.",
        span_match_score=1.0,
        model_id="test-model",
        prompt_id="extract.v1#sha256:" + "a" * 64,
        raw_response_ref=_ref(response),
        retry_of=f"cand:{'0' * 64}" if attempt > 0 else None,
        triggering_reason="RANGE_VIOLATION" if attempt > 0 else None,
        created_at="2026-11-27T12:00:00Z",
    )


def _chain(root_id: str, accepted_id: str | None) -> dict[str, Any]:
    return {
        "root_cand_id": f"cand:{root_id:0>64}",
        "accepted_cand_id": f"cand:{accepted_id:0>64}" if accepted_id else None,
    }


@pytest.fixture
def run() -> tuple[list[Candidate], list[dict[str, Any]]]:
    """One first-try pass (1), two rejected roots (2, 3) with accepted retries (4, 5)."""
    cands = [
        _cand("1"),
        _cand("2", obj="fever"),
        _cand("3", obj="nausea"),
        _cand("4", attempt=1, response="c", obj="pain"),
        _cand("5", attempt=1, response="d", obj="rash"),
    ]
    return cands, [_chain("2", "4"), _chain("3", "5")]


class TestFirstTryPasses:
    def test_excludes_roots_and_retries(self, run: tuple[list[Candidate], list[dict[str, Any]]]) -> None:
        cands, chains = run
        assert [c.cand_id[-1] for c in first_try_passes(cands, chains)] == ["1"]


class TestPolicyGraphs:
    def test_sorts_repairs_by_agreement(self, run: tuple[list[Candidate], list[dict[str, Any]]]) -> None:
        cands, chains = run
        samples = {PSG: {_ref("e"): {entity_pair("Aspirin", "pain")}}}
        graphs, sorted_ = policy_graphs(cands, chains, samples)
        assert sorted_ == {"recovered": 2, "agree": 1, "disagree": 1}
        assert [c.cand_id[-1] for c in graphs["no_retry"]] == ["1"]
        assert [c.cand_id[-1] for c in graphs["accept_all"]] == ["1", "4", "5"]
        assert [c.cand_id[-1] for c in graphs["accept_on_agreement"]] == ["1", "4"]

    def test_no_sample_is_discarded(self, run: tuple[list[Candidate], list[dict[str, Any]]]) -> None:
        cands, chains = run
        graphs, sorted_ = policy_graphs(cands, chains, {})
        assert sorted_ == {"recovered": 2, "no_sample": 2}
        assert [c.cand_id[-1] for c in graphs["accept_on_agreement"]] == ["1"]

    def test_own_response_is_not_a_sample(self, run: tuple[list[Candidate], list[dict[str, Any]]]) -> None:
        cands, chains = run
        samples = {PSG: {_ref("c"): {entity_pair("Aspirin", "pain")}}}
        _, sorted_ = policy_graphs(cands, chains, samples)
        assert sorted_["no_sample"] == 1
        assert sorted_["disagree"] == 1


class TestCompare:
    def test_diff_against_reference(self) -> None:
        hit = PassageScore(
            n_candidates=1,
            n_candidates_matched=1,
            n_pairs=1,
            n_pairs_matched=1,
            n_relations=2,
            n_relations_matched=1,
        )
        miss = PassageScore(n_relations=2)
        scores = {"accept_all": [hit, hit], "no_retry": [hit, miss]}
        draws = [[0, 1], [0, 0], [1, 1]]
        out = compare(scores, "accept_all", draws)
        assert "f1_diff_vs_accept_all" not in out["accept_all"]
        d = out["no_retry"]["f1_diff_vs_accept_all"]
        assert d["value"] == pytest.approx(out["no_retry"]["f1"] - out["accept_all"]["f1"])
        # draws: [0, 1] gives the point diff, [0, 0] gives 0, [1, 1] has no F1 and is skipped
        assert d["ci_low"] < d["ci_high"] < 0 < -d["value"]
        assert d["ci_low"] >= d["value"]

    def test_undefined_f1_skipped(self) -> None:
        empty = PassageScore()
        out = compare({"accept_all": [empty], "no_retry": [empty]}, "accept_all", [[0]])
        d = out["no_retry"]["f1_diff_vs_accept_all"]
        assert d == {"value": None, "ci_low": None, "ci_high": None}
