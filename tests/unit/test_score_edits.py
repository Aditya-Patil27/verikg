"""Unit tests for scripts/score_edits.py using synthetic fixtures."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))

from score_edits import audit_run, edit_kinds, follow_droppers, outcomes, root_key  # noqa: E402
from verikg.common.schemas import Candidate  # noqa: E402
from verikg.ingest.biored import ReferenceEntity, ReferenceRelation  # noqa: E402

PSG = "psg:pubmed:1:0"


def _cand(
    cand_id: str,
    attempt: int = 0,
    run: str = "aaaaaa",
    obj: str = "headache",
    pred: str = "decreases",
    obj_type: str | None = "Disease",
) -> Candidate:
    return Candidate(
        cand_id=f"cand:{cand_id:0>64}",
        passage_id=PSG,
        run_id=f"run_2026_11_27_{run}",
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
        raw_response_ref="cache:sha256:" + "b" * 64,
        retry_of=f"cand:{'0' * 64}" if attempt > 0 else None,
        triggering_reason="RANGE_VIOLATION" if attempt > 0 else None,
        created_at="2026-11-27T12:00:00Z",
    )


def _chain(
    root_id: str, accepted_id: str | None, termination: str, kind: str = "candidate"
) -> dict[str, Any]:
    return {
        "kind": kind,
        "root_cand_id": f"cand:{root_id:0>64}",
        "accepted_cand_id": f"cand:{accepted_id:0>64}" if accepted_id else None,
        "termination": termination,
    }


GOLD = {
    PSG: [
        ReferenceRelation(
            doc_id="doc:pubmed:1",
            passage_id=PSG,
            relation_type="Negative_Correlation",
            novelty="Novel",
            entity1=ReferenceEntity(ids=["C0001"], type="Drug", mentions=["Aspirin"]),
            entity2=ReferenceEntity(ids=["C0002"], type="Disease", mentions=["headache"]),
        )
    ]
}


class TestEditKinds:
    def test_type_drop_keeps_pair(self) -> None:
        k = edit_kinds(_cand("2", 1, obj_type=None), _cand("1"))
        assert k == {
            "type_dropped": True,
            "pair_changed": False,
            "predicate_changed": False,
            "to_generic": False,
        }

    def test_switch_to_generic(self) -> None:
        k = edit_kinds(_cand("2", 1, pred="associated_with"), _cand("1", pred="has"))
        assert k["predicate_changed"] and k["to_generic"]

    def test_generic_root_is_not_a_switch(self) -> None:
        k = edit_kinds(_cand("2", 1, pred="associated_with"), _cand("1", pred="associated_with"))
        assert not k["to_generic"]

    def test_pair_change_ignores_order_and_case(self) -> None:
        root = _cand("1")
        assert not edit_kinds(_cand("2", 1, obj="Headache"), root)["pair_changed"]
        assert edit_kinds(_cand("2", 1, obj="fever"), root)["pair_changed"]


class TestOutcomes:
    def test_skips_passage_chains_and_keys_by_content(self) -> None:
        cands = [_cand("1"), _cand("2", 1, obj_type=None)]
        chains = [_chain("1", "2", "accepted"), _chain("9", None, "declined", kind="passage")]
        out = outcomes(cands, chains)
        assert list(out) == [(*root_key(cands[0]), "1")]
        term, root, rep = out[(*root_key(cands[0]), "1")]
        assert (term, root, rep) == ("accepted", cands[0], cands[1])

    def test_duplicate_roots_kept_apart(self) -> None:
        cands = [_cand("1"), _cand("3"), _cand("2", 1)]
        chains = [_chain("1", "2", "accepted"), _chain("3", None, "declined")]
        out = outcomes(cands, chains)
        assert sorted(t for t, _, _ in out.values()) == ["accepted", "declined"]

    def test_key_ignores_run_id(self) -> None:
        assert root_key(_cand("1", run="aaaaaa")) == root_key(_cand("7", run="bbbbbb"))


class TestAudit:
    def test_counts_kinds_and_gold(self) -> None:
        cands = [
            _cand("1"),
            _cand("2", 1, obj_type=None),
            _cand("3", obj="fever", pred="has"),
            _cand("4", 1, obj="fever", pred="associated_with"),
            _cand("5", obj="rash"),
        ]
        chains = [
            _chain("1", "2", "accepted"),
            _chain("3", "4", "accepted"),
            _chain("5", None, "budget_exhausted"),
        ]
        rep = audit_run(outcomes(cands, chains), GOLD)
        assert rep["terminations"] == {"accepted": 2, "budget_exhausted": 1}
        e = rep["edits"]
        assert (e["accepted"], e["accepted_gold"]) == (2, 1)
        assert (e["type_dropped"], e["type_dropped_gold"]) == (1, 1)
        assert (e["to_generic"], e["to_generic_gold"]) == (1, 0)

    def test_follow_droppers(self) -> None:
        base = outcomes(
            [
                _cand("1"),
                _cand("2", 1, obj_type=None),
                _cand("3", obj="fever"),
                _cand("4", 1, obj="fever", obj_type=None),
            ],
            [_chain("1", "2", "accepted"), _chain("3", "4", "accepted")],
        )
        guarded = outcomes(
            [
                _cand("1", run="bbbbbb"),
                _cand("6", 1, run="bbbbbb", pred="associated_with"),
                _cand("3", run="bbbbbb", obj="fever"),
            ],
            [_chain("1", "6", "accepted"), _chain("3", None, "declined")],
        )
        t = follow_droppers(base, guarded, GOLD)
        assert t["droppers"] == 2 and t["droppers_gold"] == 1
        assert t["guarded_declined"] == 1
        assert t["guarded_accepted_pair_kept"] == 1 and t["guarded_accepted_pair_kept_gold"] == 1
        assert t["guarded_accepted_to_generic"] == 1
