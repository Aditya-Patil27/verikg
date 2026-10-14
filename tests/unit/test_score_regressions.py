"""Unit tests for scripts/score_regressions.py using synthetic fixtures."""

from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))

from score_regressions import _matches_gold  # noqa: E402
from verikg.common.schemas import Candidate  # noqa: E402
from verikg.ingest.biored import ReferenceRelation  # noqa: E402

NOW = "2026-09-21T20:00:00Z"


def _cand(
    subject: str = "Aspirin",
    obj: str = "headache",
    subj_type: str = "Drug",
    obj_type: str = "Disease",
) -> Candidate:
    return Candidate(
        cand_id="cand:" + "a" * 64,
        passage_id="psg:pubmed:1:0",
        run_id="run_2026_09_21_aaaaaa",
        config_hash="cfg:0123456789ab",
        attempt_index=0,
        subject={"surface": subject, "type": subj_type},
        predicate={"surface": "treats"},
        object={"surface": obj, "type": obj_type},
        span_start=0,
        span_end=10,
        span_text="test span.",
        span_match_score=1.0,
        model_id="test-model",
        prompt_id="extract.v1#sha256:" + "b" * 64,
        raw_response_ref="cache:sha256:" + "c" * 64,
        created_at=NOW,
    )


def _gold_rel(
    entity1_mentions: list[str],
    entity2_mentions: list[str],
    entity1_ids: list[str] | None = None,
    entity2_ids: list[str] | None = None,
) -> ReferenceRelation:
    from verikg.ingest.biored import ReferenceEntity

    return ReferenceRelation(
        doc_id="doc:pubmed:1",
        passage_id="psg:pubmed:1:0",
        relation_type="Negative_Correlation",
        novelty="Novel",
        entity1=ReferenceEntity(
            ids=entity1_ids or ["C0001"],
            type="Drug",
            mentions=entity1_mentions,
        ),
        entity2=ReferenceEntity(
            ids=entity2_ids or ["C0002"],
            type="Disease",
            mentions=entity2_mentions,
        ),
    )


class TestMatchesGold:
    def test_exact_match(self) -> None:
        cand = _cand(subject="Aspirin", obj="headache")
        rels = [_gold_rel(["Aspirin"], ["headache"])]
        assert _matches_gold(cand, rels) is True

    def test_no_match(self) -> None:
        cand = _cand(subject="Aspirin", obj="headache")
        rels = [_gold_rel(["Ibuprofen"], ["fever"])]
        assert _matches_gold(cand, rels) is False

    def test_reversed_order(self) -> None:
        """Gold relation has the entities in the opposite order."""
        cand = _cand(subject="headache", obj="Aspirin")
        rels = [_gold_rel(["Aspirin"], ["headache"])]
        assert _matches_gold(cand, rels) is True

    def test_case_insensitive(self) -> None:
        cand = _cand(subject="aspirin", obj="HEADACHE")
        rels = [_gold_rel(["Aspirin"], ["headache"])]
        assert _matches_gold(cand, rels) is True

    def test_no_gold(self) -> None:
        cand = _cand()
        assert _matches_gold(cand, []) is False

    def test_same_entity_no_match(self) -> None:
        """A candidate with the same entity for subject and object is not a pair match."""
        cand = _cand(subject="Aspirin", obj="Aspirin")
        rels = [_gold_rel(["Aspirin"], ["headache"])]
        assert _matches_gold(cand, rels) is False
