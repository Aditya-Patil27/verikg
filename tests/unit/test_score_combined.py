"""Unit tests for scripts/score_combined.py using synthetic fixtures."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))

from score_agreement import entity_pair  # noqa: E402
from score_combined import STEPS, ladder, repairs_with_roots  # noqa: E402
from verikg.common.schemas import Candidate  # noqa: E402

PSG = "psg:pubmed:1:0"


def _cand(
    cand_id: str,
    attempt: int = 0,
    obj: str = "headache",
    pred: str = "decreases",
    obj_type: str | None = "Disease",
    response: str = "b",
) -> Candidate:
    return Candidate(
        cand_id=f"cand:{cand_id:0>64}",
        passage_id=PSG,
        run_id="run_2026_11_28_aaaaaa",
        config_hash="cfg:0123456789ab",
        attempt_index=attempt,
        subject={"surface": "Aspirin", "type": "Drug"},
        predicate={"surface": pred},
        object={"surface": obj, "type": obj_type},
        span_start=0,
        span_end=10,
        span_text="test span.",
        span_match_score=1.0,
        model_id="test-model",
        prompt_id="extract.v1#sha256:" + "a" * 64,
        raw_response_ref="cache:sha256:" + response * 64,
        retry_of=f"cand:{'0' * 64}" if attempt > 0 else None,
        triggering_reason="RANGE_VIOLATION" if attempt > 0 else None,
        created_at="2026-11-28T12:00:00Z",
    )


def _chain(root_id: str | None, accepted_id: str | None, kind: str = "candidate") -> dict[str, Any]:
    return {
        "kind": kind,
        "root_cand_id": f"cand:{root_id:0>64}" if root_id else None,
        "accepted_cand_id": f"cand:{accepted_id:0>64}" if accepted_id else None,
    }


def _run() -> tuple[list[Candidate], list[dict[str, Any]]]:
    """First-try pass 1; roots 2-5 with accepted retries 6 (generic), 7 (type drop), 8, 9 (plain)."""
    cands = [
        _cand("1"),
        _cand("2", obj="fever", pred="has"),
        _cand("3", obj="rash"),
        _cand("4", obj="pain"),
        _cand("5", obj="cough", pred="cures"),
        _cand("6", 1, obj="fever", pred="associated_with", response="c"),
        _cand("7", 1, obj="rash", obj_type=None, response="c"),
        _cand("8", 1, obj="pain", response="c"),
        _cand("9", 1, obj="cough", pred="decreases", response="c"),
    ]
    chains = [_chain("2", "6"), _chain("3", "7"), _chain("4", "8"), _chain("5", "9")]
    return cands, chains


def _ids(graph: list[Candidate]) -> list[str]:
    return sorted(c.cand_id[-1] for c in graph)


class TestRepairsWithRoots:
    def test_passage_chain_has_no_root(self) -> None:
        cands = [_cand("1"), _cand("2", 1)]
        out = repairs_with_roots(cands, [_chain("1", "2", kind="passage")])
        assert [(r.cand_id[-1], root) for r, root in out] == [("2", None)]

    def test_accepted_once(self) -> None:
        cands = [_cand("1"), _cand("2", 1)]
        out = repairs_with_roots(cands, [_chain("1", "2"), _chain("1", "2")])
        assert len(out) == 1 and out[0][1] is cands[0]


class TestLadder:
    def test_each_step_removes_its_kind(self) -> None:
        cands, chains = _run()
        samples = {PSG: {"cache:sha256:" + "e" * 64: {entity_pair("Aspirin", "pain")}}}
        mapped = cands[4].model_copy(
            update={"predicate": cands[4].predicate.model_copy(update={"surface": "treats"})}
        )
        graphs, removed = ladder(cands, chains, samples, {cands[4].cand_id: mapped})
        assert list(graphs) == list(STEPS)
        assert _ids(graphs["no_retry"]) == ["1"]
        assert _ids(graphs["accept_all"]) == ["1", "6", "7", "8", "9"]
        assert _ids(graphs["-generic"]) == ["1", "7", "8", "9"]
        assert _ids(graphs["-type_drop"]) == ["1", "8", "9"]
        assert _ids(graphs["+agreement"]) == ["1", "8"]
        assert _ids(graphs["+relmap"]) == ["1", "5", "8"]
        assert graphs["+relmap"][1].predicate.surface == "treats"
        assert removed == {
            "accepted": 4,
            "-generic": 1,
            "-type_drop": 1,
            "+agreement": 1,
            "rescued_by_map": 1,
        }

    def test_rescued_root_drops_its_retry(self) -> None:
        cands, chains = _run()
        samples = {PSG: {"cache:sha256:" + "e" * 64: {entity_pair("Aspirin", "pain")}}}
        graphs, removed = ladder(cands, chains, samples, {cands[3].cand_id: cands[3]})
        assert _ids(graphs["+relmap"]) == ["1", "4"]
        assert removed["+relmap"] == 1

    def test_generic_root_keeps_generic_retry(self) -> None:
        cands = [_cand("1", pred="associated_with"), _cand("2", 1, pred="associated_with")]
        graphs, removed = ladder(cands, [_chain("1", "2")], {}, {})
        assert _ids(graphs["-generic"]) == ["2"]
        assert "-generic" not in removed
