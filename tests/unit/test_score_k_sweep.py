"""Unit tests for scripts/score_k_sweep.py using synthetic fixtures."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))

from score_k_sweep import _accepted_at, _kept_set_at_k, _load_trajectories  # noqa: E402
from verikg.common.schemas import Candidate  # noqa: E402

NOW = "2026-09-21T20:00:00Z"


def _cand(cand_id: str, passage_id: str, attempt: int = 0, **kw: Any) -> Candidate:
    return Candidate(
        cand_id=f"cand:{cand_id:0>64}",
        passage_id=passage_id,
        run_id="run_2026_09_21_aaaaaa",
        config_hash="cfg:0123456789ab",
        attempt_index=attempt,
        subject={"surface": kw.get("subject", "Aspirin"), "type": kw.get("subj_type", "Drug")},
        predicate={"surface": kw.get("predicate", "treats")},
        object={"surface": kw.get("obj", "headache"), "type": kw.get("obj_type", "Disease")},
        span_start=0,
        span_end=10,
        span_text="test span.",
        span_match_score=1.0,
        model_id="test-model",
        prompt_id="extract.v1#sha256:" + "a" * 64,
        raw_response_ref="cache:sha256:" + "b" * 64,
        retry_of=f"cand:{'0' * 64}" if attempt > 0 else None,
        triggering_reason="RELATION_UNKNOWN" if attempt > 0 else None,
        created_at=NOW,
    )


def _chain(
    root_id: str,
    passage_id: str,
    root_reason: str = "RELATION_UNKNOWN",
    steps: list[dict[str, Any]] | None = None,
    accepted_cand_id: str | None = None,
    termination: str = "budget_exhausted",
) -> dict[str, Any]:
    return {
        "chain_id": f"chain:{root_id:0>64}",
        "passage_id": passage_id,
        "arm": "targeted",
        "budget": 3,
        "kind": "candidate",
        "root_cand_id": f"cand:{root_id:0>64}",
        "root_reason": root_reason,
        "parent_chain_id": None,
        "termination": termination,
        "disposition": "accepted" if accepted_cand_id else "discarded",
        "accepted_cand_id": f"cand:{accepted_cand_id:0>64}" if accepted_cand_id else None,
        "steps": steps or [],
    }


def _step(
    attempt_index: int,
    cand_id: str | None = None,
    decision: str | None = None,
    in_tok: int = 100,
    out_tok: int = 50,
) -> dict[str, Any]:
    return {
        "attempt_index": attempt_index,
        "triggering_reason": "RELATION_UNKNOWN",
        "prompt_id": "test",
        "temperature": 0.0,
        "seed": None,
        "response_ref": "cache:sha256:" + "c" * 64,
        "cached": False,
        "input_tokens": in_tok,
        "output_tokens": out_tok,
        "outcome": "candidate" if cand_id else "no_usable",
        "n_proposed": 1 if cand_id else 0,
        "cand_id": f"cand:{cand_id:0>64}" if cand_id else None,
        "decision": decision,
        "reason_code": None if decision == "pass" else "RELATION_UNKNOWN",
        "anchored": False,
        "format_repair": False,
    }


class TestAcceptedAt:
    def test_no_steps(self) -> None:
        chain = _chain("1", "psg:pubmed:1:0")
        assert _accepted_at(chain) is None

    def test_accepted_at_1(self) -> None:
        chain = _chain(
            "1",
            "psg:pubmed:1:0",
            steps=[_step(1, cand_id="a1", decision="pass")],
            accepted_cand_id="a1",
            termination="accepted",
        )
        assert _accepted_at(chain) == 1

    def test_accepted_at_2(self) -> None:
        chain = _chain(
            "1",
            "psg:pubmed:1:0",
            steps=[
                _step(1, cand_id="f1", decision="fail"),
                _step(2, cand_id="a2", decision="pass"),
            ],
            accepted_cand_id="a2",
            termination="accepted",
        )
        assert _accepted_at(chain) == 2

    def test_no_acceptance(self) -> None:
        chain = _chain(
            "1",
            "psg:pubmed:1:0",
            steps=[
                _step(1, cand_id="f1", decision="fail"),
                _step(2),
            ],
        )
        assert _accepted_at(chain) is None


class TestKeptSetAtK:
    """Test _kept_set_at_k with synthetic candidates and chains."""

    def setup_method(self) -> None:
        """Set up a scenario: 5 attempt-0 candidates, 2 chains."""
        self.psg = "psg:pubmed:1:0"
        # 3 candidates pass judges at attempt 0 (not roots of any chain)
        self.c1 = _cand("01", self.psg, subject="A")
        self.c2 = _cand("02", self.psg, subject="B")
        self.c3 = _cand("03", self.psg, subject="C")
        # 2 candidates fail (are roots of chains)
        self.c4 = _cand("04", self.psg, subject="D")
        self.c5 = _cand("05", self.psg, subject="E")
        # Retry candidates
        self.c4r1 = _cand("41", self.psg, attempt=1, subject="D_fixed")
        self.c5r1 = _cand("51", self.psg, attempt=1, subject="E_try1")
        self.c5r2 = _cand("52", self.psg, attempt=2, subject="E_fixed")

        self.all_cands = [self.c1, self.c2, self.c3, self.c4, self.c5, self.c4r1, self.c5r1, self.c5r2]

        # Chain for c4: accepted at attempt 1
        self.chain4 = _chain(
            "04",
            self.psg,
            steps=[_step(1, cand_id="41", decision="pass", in_tok=200, out_tok=100)],
            accepted_cand_id="41",
            termination="accepted",
        )
        # Chain for c5: failed at attempt 1, accepted at attempt 2
        self.chain5 = _chain(
            "05",
            self.psg,
            steps=[
                _step(1, cand_id="51", decision="fail", in_tok=200, out_tok=100),
                _step(2, cand_id="52", decision="pass", in_tok=300, out_tok=150),
            ],
            accepted_cand_id="52",
            termination="accepted",
        )
        self.chains = [self.chain4, self.chain5]

    def test_k0_no_retries(self) -> None:
        """k=0: only attempt-0 non-roots kept."""
        kept, n_recov, n_calls, in_tok, out_tok = _kept_set_at_k(self.all_cands, self.chains, 0)
        assert len(kept) == 3  # c1, c2, c3
        assert n_recov == 0
        assert n_calls == 0
        assert in_tok == 0
        assert out_tok == 0

    def test_k1_one_recovery(self) -> None:
        """k=1: chain4 recovers (accepted at 1), chain5 does not (accepted at 2)."""
        kept, n_recov, n_calls, in_tok, out_tok = _kept_set_at_k(self.all_cands, self.chains, 1)
        assert len(kept) == 4  # c1, c2, c3, c4r1
        assert n_recov == 1
        assert n_calls == 2  # 1 step from each chain
        assert in_tok == 400  # 200 + 200
        assert out_tok == 200  # 100 + 100

    def test_k2_both_recover(self) -> None:
        """k=2: both chains recover."""
        kept, n_recov, n_calls, in_tok, out_tok = _kept_set_at_k(self.all_cands, self.chains, 2)
        assert len(kept) == 5  # c1, c2, c3, c4r1, c5r2
        assert n_recov == 2
        assert n_calls == 3  # chain4: 1 step, chain5: 2 steps
        assert in_tok == 700
        assert out_tok == 350

    def test_k3_same_as_k2(self) -> None:
        """k=3 has no additional steps so should match k=2."""
        kept3, n3, calls3, _, _ = _kept_set_at_k(self.all_cands, self.chains, 3)
        kept2, n2, calls2, _, _ = _kept_set_at_k(self.all_cands, self.chains, 2)
        assert len(kept3) == len(kept2)
        assert n3 == n2
        assert calls3 == calls2

    def test_no_chains(self) -> None:
        """No chains means all attempt-0 candidates are kept."""
        cands = [self.c1, self.c2, self.c3]
        kept, n_recov, _, _, _ = _kept_set_at_k(cands, [], 3)
        assert len(kept) == 3
        assert n_recov == 0


class TestLoadTrajectories:
    def test_round_trip(self, tmp_path: Path) -> None:
        chain = _chain("1", "psg:pubmed:1:0", steps=[_step(1)])
        path = tmp_path / "trajectories.jsonl"
        path.write_text(json.dumps(chain) + "\n", encoding="utf-8")
        loaded = _load_trajectories(tmp_path)
        assert len(loaded) == 1
        assert loaded[0]["chain_id"] == chain["chain_id"]
