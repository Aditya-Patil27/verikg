"""Unit tests for scripts/score_router.py using synthetic fixtures."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import orjson
import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))

from score_router import (  # noqa: E402
    ARMS,
    _markov,
    _match_failures,
    _overlap,
    _per_reason,
    _root_key,
    _score_policy,
    _score_union,
    main,
)
from verikg.common.jsonl import write_rows  # noqa: E402
from verikg.common.schemas import Candidate  # noqa: E402

NOW = "2026-09-21T20:00:00Z"
PSG = "psg:pubmed:1:0"
# One digit per arm keeps cand_ids run-specific, as the real cand_id hash is.
ARM_DIGIT = {"targeted": "1", "random": "2", "placebo": "3"}


def _id(*parts: str) -> str:
    return "cand:" + "".join(parts).rjust(64, "0")


def _cand(cand_id: str, attempt: int = 0, run_id: str = "run_2026_09_21_aaaaaa", **kw: Any) -> Candidate:
    return Candidate(
        cand_id=cand_id,
        passage_id=PSG,
        run_id=run_id,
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
        retry_of=_id("0") if attempt > 0 else None,
        triggering_reason="RELATION_UNKNOWN" if attempt > 0 else None,
        created_at=NOW,
    )


def _step(
    attempt_index: int,
    triggering: str = "RELATION_UNKNOWN",
    decision: str | None = None,
    reason_code: str | None = None,
    cand_id: str | None = None,
    outcome: str | None = None,
    in_tok: int = 100,
    out_tok: int = 50,
) -> dict[str, Any]:
    return {
        "attempt_index": attempt_index,
        "triggering_reason": triggering,
        "input_tokens": in_tok,
        "output_tokens": out_tok,
        "outcome": outcome or ("candidate" if decision else "no_usable"),
        "cand_id": cand_id,
        "decision": decision,
        "reason_code": reason_code,
    }


def _chain(
    root_cand_id: str | None,
    root_reason: str = "RELATION_UNKNOWN",
    steps: list[dict[str, Any]] | None = None,
    accepted_cand_id: str | None = None,
    termination: str = "budget_exhausted",
) -> dict[str, Any]:
    return {
        "passage_id": PSG,
        "kind": "candidate" if root_cand_id else "passage",
        "root_cand_id": root_cand_id,
        "root_reason": root_reason,
        "termination": termination,
        "accepted_cand_id": accepted_cand_id,
        "steps": steps or [],
    }


def _recovered_chain(root_id: str, accepted_id: str, reason: str = "RELATION_UNKNOWN") -> dict[str, Any]:
    step = _step(1, triggering=reason, decision="pass", cand_id=accepted_id)
    return _chain(root_id, reason, [step], accepted_id, "accepted")


def _failed_chain(root_id: str, reason: str = "RELATION_UNKNOWN") -> dict[str, Any]:
    step = _step(1, triggering=reason, decision="fail", reason_code=reason, cand_id=_id("f", root_id[-4:]))
    return _chain(root_id, reason, [step], None, "no_change")


def _row(reason: str, recovered: dict[str, bool], tokens: dict[str, int]) -> dict[str, Any]:
    """A failure row as _match_failures builds it, for the policy tests."""
    arms = {
        arm: {"recovered": recovered[arm], "tokens": tokens[arm], "n_steps": 1 if tokens[arm] else 0}
        for arm in recovered
    }
    return {"root_reason": reason, "recovered_by": [a for a in recovered if recovered[a]], "arms": arms}


class TestRootKey:
    def test_same_content_different_run(self) -> None:
        a = _cand(_id("1"), run_id="run_2026_09_21_aaaaaa")
        b = _cand(_id("2"), run_id="run_2026_09_23_bbbbbb")
        assert _root_key(a) == _root_key(b)

    def test_entity_type_is_part_of_the_key(self) -> None:
        assert _root_key(_cand(_id("1"))) != _root_key(_cand(_id("1"), obj_type=None))


class TestMatchFailures:
    def setup_method(self) -> None:
        """Two arms, two shared roots (A, B) with run-specific ids; T recovers A, R recovers B."""
        self.t_a, self.t_b = _cand(_id("1a"), subject="A"), _cand(_id("1b"), subject="B")
        self.r_a, self.r_b = _cand(_id("2a"), subject="A"), _cand(_id("2b"), subject="B")
        self.targeted = (
            [self.t_a, self.t_b],
            [_recovered_chain(self.t_a.cand_id, _id("1a1")), _failed_chain(self.t_b.cand_id)],
        )
        self.random = (
            [self.r_a, self.r_b],
            [_failed_chain(self.r_a.cand_id), _recovered_chain(self.r_b.cand_id, _id("2b1"))],
        )

    def test_matches_by_content(self) -> None:
        rows, info = _match_failures({"targeted": self.targeted, "random": self.random})
        assert [r["subject"] for r in rows] == ["A", "B"]
        assert rows[0]["recovered_by"] == ["targeted"]
        assert rows[1]["recovered_by"] == ["random"]
        assert rows[0]["arms"]["random"]["root_cand_id"] == self.r_a.cand_id
        assert info["n_matched"] == 2
        assert info["attempt0_identical"] is True
        assert info["n_same_raw_response_ref"] == 2

    def test_different_roots_raise(self) -> None:
        other = _cand(_id("2c"), subject="C")
        random = ([self.r_a, other], [_failed_chain(self.r_a.cand_id), _failed_chain(other.cand_id)])
        with pytest.raises(ValueError, match="differ"):
            _match_failures({"targeted": self.targeted, "random": random})

    def test_different_root_reason_raises(self) -> None:
        chains = [_failed_chain(self.r_a.cand_id, "RANGE_VIOLATION"), _failed_chain(self.r_b.cand_id)]
        with pytest.raises(ValueError, match="root reason"):
            _match_failures({"targeted": self.targeted, "random": ([self.r_a, self.r_b], chains)})

    def test_passage_chain_is_skipped(self) -> None:
        cands, chains = self.random
        rows, info = _match_failures({"targeted": self.targeted, "random": (cands, [*chains, _chain(None)])})
        assert len(rows) == 2
        assert info["n_passage_chains_skipped"] == {"targeted": 0, "random": 1}


class TestPolicies:
    def setup_method(self) -> None:
        """RELATION_UNKNOWN suits targeted, RANGE_VIOLATION suits random."""
        tok = {"targeted": 100, "random": 300, "placebo": 200}
        self.rows = [
            _row("RELATION_UNKNOWN", {"targeted": True, "random": False, "placebo": False}, tok),
            _row("RELATION_UNKNOWN", {"targeted": True, "random": True, "placebo": False}, tok),
            _row("RANGE_VIOLATION", {"targeted": False, "random": True, "placebo": False}, tok),
            _row("RANGE_VIOLATION", {"targeted": False, "random": False, "placebo": False}, tok),
        ]

    def test_best_arm_per_reason(self) -> None:
        by_reason = _per_reason(self.rows, ARMS)
        assert by_reason["RELATION_UNKNOWN"]["best_arm"] == "targeted"
        assert by_reason["RANGE_VIOLATION"]["best_arm"] == "random"
        assert by_reason["RANGE_VIOLATION"]["union"] == 1

    def test_tie_goes_to_fewer_tokens(self) -> None:
        rows = [
            _row(
                "X",
                {"targeted": True, "random": True, "placebo": False},
                {"targeted": 9, "random": 5, "placebo": 1},
            )
        ]
        assert _per_reason(rows, ARMS)["X"]["best_arm"] == "random"

    def test_router_beats_uniform(self) -> None:
        router = {"RELATION_UNKNOWN": "targeted", "RANGE_VIOLATION": "random"}
        got = _score_policy(self.rows, router, None)
        assert got["n_recovered"] == 3
        assert got["tokens"] == 100 + 100 + 300 + 300
        assert got["tokens_per_recovered"] == pytest.approx(800 / 3)
        assert got["n_recovered_matching_gold"] is None
        uniform = _score_policy(self.rows, dict.fromkeys(router, "targeted"), None)
        assert uniform["n_recovered"] == 2

    def test_gold_is_summed_per_assigned_reason(self) -> None:
        gold = {
            "targeted": {"RELATION_UNKNOWN": 2, "RANGE_VIOLATION": 0},
            "random": {"RELATION_UNKNOWN": 1, "RANGE_VIOLATION": 1},
        }
        router = {"RELATION_UNKNOWN": "targeted", "RANGE_VIOLATION": "random"}
        assert _score_policy(self.rows, router, gold)["n_recovered_matching_gold"] == 3

    def test_no_recoveries_gives_no_rate(self) -> None:
        got = _score_policy(
            self.rows, dict.fromkeys(("RELATION_UNKNOWN", "RANGE_VIOLATION"), "placebo"), None
        )
        assert got["n_recovered"] == 0
        assert got["tokens_per_recovered"] is None

    def test_union_pays_for_every_arm(self) -> None:
        got = _score_union(self.rows, ARMS)
        assert got["n_recovered"] == 3
        assert got["tokens"] == 4 * 600

    def test_overlap(self) -> None:
        ov = _overlap(self.rows, ARMS)
        assert ov["recovered"] == {"targeted": 2, "random": 2, "placebo": 0}
        assert ov["both"]["targeted&random"] == 1
        assert ov["only"] == {"targeted": 1, "random": 1, "placebo": 0}
        assert ov["all"] == 0
        assert (ov["union"], ov["none"]) == (3, 1)


class TestMarkov:
    def test_transitions_and_absorbing(self) -> None:
        cascade = _chain(
            _id("1"),
            steps=[
                _step(1, "RELATION_UNKNOWN", "fail", "ENTITY_TYPE_INVALID"),
                _step(2, "ENTITY_TYPE_INVALID", "fail", "ENTITY_TYPE_INVALID"),
            ],
        )
        accepted = _recovered_chain(_id("2"), _id("21"))
        declined = _chain(
            _id("3"), "RANGE_VIOLATION", [_step(1, "RANGE_VIOLATION", outcome="declined")], None, "declined"
        )
        m = _markov([cascade, accepted, declined])

        assert m["n_steps"] == 4
        ru = m["transitions"]["RELATION_UNKNOWN"]
        assert ru["counts"] == {"ENTITY_TYPE_INVALID": 1, "ACCEPTED": 1}
        assert ru["probs"]["ACCEPTED"] == pytest.approx(0.5)
        assert m["transitions"]["ENTITY_TYPE_INVALID"]["counts"] == {"ENTITY_TYPE_INVALID": 1}
        assert m["transitions"]["RANGE_VIOLATION"]["counts"] == {"NO_CANDIDATE": 1}
        assert m["chains_rejected_for"] == {"ENTITY_TYPE_INVALID": 1}

        ab = m["absorbing"]
        assert (ab["accepted"], ab["not_accepted"]) == (1, 2)
        assert ab["by_root_reason"]["RELATION_UNKNOWN"]["p_accepted"] == pytest.approx(0.5)
        assert ab["terminations"] == {"budget_exhausted": 1, "accepted": 1, "declined": 1}
        # The cascade ends stuck in ENTITY_TYPE_INVALID; the declined chain never left its root reason.
        assert ab["not_accepted_last_reason"] == {"ENTITY_TYPE_INVALID": 1, "RANGE_VIOLATION": 1}


def _write_run(root: Path, arm: str, recovered: list[bool], reasons: tuple[str, ...]) -> Path:
    """One synthetic run: a passing attempt-0 candidate plus one rejected root per entry."""
    run = root / f"run_{arm}"
    run.mkdir()
    d = ARM_DIGIT[arm]
    run_id = f"run_2026_09_2{d}_{d * 6}"
    config = {
        "run": {"split": "dev", "seed": 1},
        "llm": {"model_id": "test-model"},
        "extract": {"prompt": "prompts/extract.v2.md"},
        "detect": {"threshold": 0.0},
        "retry": {"arm": arm, "budget": 3},
    }
    (run / "config.json").write_text(json.dumps({"run_id": run_id, "config": config}), encoding="utf-8")

    cands = [_cand(_id(d, "ff"), run_id=run_id, subject="kept")]
    chains = []
    for i, (ok, reason) in enumerate(zip(recovered, reasons, strict=True)):
        root = _cand(_id(d, f"{i}0"), run_id=run_id, subject=f"root{i}")
        cands.append(root)
        if ok:
            fixed = _cand(_id(d, f"{i}1"), attempt=1, run_id=run_id, subject=f"root{i}", predicate="causes")
            cands.append(fixed)
            chains.append(_recovered_chain(root.cand_id, fixed.cand_id, reason))
        else:
            chains.append(_failed_chain(root.cand_id, reason))
    write_rows(run / "candidates.jsonl", cands, table="candidates")
    (run / "trajectories.jsonl").write_text("".join(json.dumps(c) + "\n" for c in chains), encoding="utf-8")
    return run


class TestMain:
    REASONS = ("RELATION_UNKNOWN", "RELATION_UNKNOWN", "RANGE_VIOLATION")

    def _runs(self, tmp_path: Path) -> dict[str, Path]:
        return {
            "targeted": _write_run(tmp_path, "targeted", [True, True, False], self.REASONS),
            "random": _write_run(tmp_path, "random", [True, False, True], self.REASONS),
            "placebo": _write_run(tmp_path, "placebo", [False, False, False], self.REASONS),
        }

    def _argv(self, runs: dict[str, Path], out: Path, *extra: str) -> list[str]:
        argv = ["score_router.py", "--out", str(out), *extra]
        for arm, run in runs.items():
            argv += [f"--{arm}", str(run)]
        return argv

    def test_end_to_end(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        runs, out = self._runs(tmp_path), tmp_path / "router.json"
        monkeypatch.setattr(sys, "argv", self._argv(runs, out))
        main()
        report = orjson.loads(out.read_bytes())

        assert report["metric"] == "router.v1"
        assert report["derived_from"] == {
            "targeted": "run_targeted",
            "random": "run_random",
            "placebo": "run_placebo",
        }
        assert report["n_failures"] == 3
        assert report["router"]["assignment"] == {"RANGE_VIOLATION": "random", "RELATION_UNKNOWN": "targeted"}
        assert report["policies"]["router"]["n_recovered"] == 3
        assert report["policies"]["uniform:targeted"]["n_recovered"] == 2
        assert report["policies"]["uniform:placebo"]["tokens_per_recovered"] is None
        assert report["overlap"]["union"] == 3
        assert "in-sample" in report["note"]
        assert report["cross_checks"] == []  # no k_sweep.json / regressions.json in the fixture

        # Refuses to overwrite without --force.
        with pytest.raises(SystemExit):
            main()
        monkeypatch.setattr(sys, "argv", self._argv(runs, out, "--force"))
        main()

    def test_wrong_arm_exits(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        runs = self._runs(tmp_path)
        runs["targeted"], runs["random"] = runs["random"], runs["targeted"]
        monkeypatch.setattr(sys, "argv", self._argv(runs, tmp_path / "router.json"))
        with pytest.raises(SystemExit, match="config arm"):
            main()

    def test_k_sweep_check_counts_passage_chain_tokens(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A malformed attempt 0 opens a passage chain. The router skips it, but its
        format repair is in k_sweep.json's token total, so the cross-check adds it back."""
        runs, out = self._runs(tmp_path), tmp_path / "router.json"
        passage = _chain(None, "MALFORMED", [_step(1, triggering="MALFORMED", outcome="candidate")])
        with (runs["targeted"] / "trajectories.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(passage) + "\n")
        # Three root chains of one 150-token step each, plus the 150-token format repair.
        sweep = {"sweep": {"3": {"k": 3, "n_recovered": 2, "total_tokens": 600}}}
        (runs["targeted"] / "k_sweep.json").write_text(json.dumps(sweep), encoding="utf-8")
        monkeypatch.setattr(sys, "argv", self._argv(runs, out))
        main()
        report = orjson.loads(out.read_bytes())
        assert "targeted k_sweep k=3" in report["cross_checks"]
        assert report["policies"]["uniform:targeted"]["tokens"] == 450

    def test_policy_from_scores_router_held_out(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A router chosen on another split is scored on the failures it covers only."""
        runs, out = self._runs(tmp_path), tmp_path / "router.json"
        source = tmp_path / "router_other.json"
        source.write_bytes(
            orjson.dumps({"split": "test", "router": {"assignment": {"RELATION_UNKNOWN": "random"}}})
        )
        monkeypatch.setattr(sys, "argv", self._argv(runs, out, "--policy-from", str(source)))
        main()
        held = orjson.loads(out.read_bytes())["held_out"]

        assert held["source_split"] == "test"
        assert (held["n_failures"], held["n_covered"]) == (3, 2)
        assert held["not_covered"] == {"RANGE_VIOLATION": 1}
        assert held["router"]["n_recovered"] == 1
        assert held["uniform"]["targeted"]["n_recovered"] == 2
        assert (held["vs_uniform"]["targeted"]["a_only"], held["vs_uniform"]["targeted"]["b_only"]) == (0, 1)
        assert held["vs_uniform"]["random"]["b"] + held["vs_uniform"]["random"]["c"] == 0

    def test_policy_from_same_split_exits(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        runs = self._runs(tmp_path)
        source = tmp_path / "router_dev.json"
        source.write_bytes(
            orjson.dumps({"split": "dev", "router": {"assignment": {"RELATION_UNKNOWN": "random"}}})
        )
        monkeypatch.setattr(
            sys, "argv", self._argv(runs, tmp_path / "router.json", "--policy-from", str(source))
        )
        with pytest.raises(SystemExit, match="not be held out"):
            main()

    def test_regressions_mismatch_exits(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        runs = self._runs(tmp_path)
        bad = {"per_reason": {"RELATION_UNKNOWN": {"n_rejected_attempt0": 2, "n_recovered": 0}}}
        (runs["targeted"] / "regressions.json").write_text(json.dumps(bad), encoding="utf-8")
        monkeypatch.setattr(sys, "argv", self._argv(runs, tmp_path / "router.json"))
        with pytest.raises(SystemExit, match="regressions"):
            main()
