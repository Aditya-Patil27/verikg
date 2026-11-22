"""Unit tests for scripts/score_relmap.py using synthetic fixtures."""

from __future__ import annotations

import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))

from score_relmap import (  # noqa: E402
    SYNONYMS,
    _scores,
    canonical_predicate,
    compare,
    mapped_graph,
)
from verikg.common.schemas import Candidate, Verdict  # noqa: E402
from verikg.eval.pair_match import metrics  # noqa: E402
from verikg.ingest.biored import ReferenceEntity, ReferenceRelation  # noqa: E402
from verikg.retry.judges import make_verdict_id  # noqa: E402
from verikg.verify.shacl import ShaclVerifier  # noqa: E402

CONSTRAINTS = REPO / "configs" / "constraints" / "biored.v1.yaml"
NOW = datetime(2026, 11, 22, 12, tzinfo=UTC)
PSG = "psg:pubmed:1:0"
NLI = "detect.nli_zeroshot.v1"
SHACL = "verify.shacl.v1"


@pytest.fixture(scope="module")
def verifier() -> ShaclVerifier:
    return ShaclVerifier(constraints_path=CONSTRAINTS)


@pytest.fixture(scope="module")
def known(verifier: ShaclVerifier) -> set[str]:
    return set(verifier.known_paths)


def _cand(n: str, pred: str = "reduces", obj_type: str = "Disease", **kw: Any) -> Candidate:
    return Candidate(
        cand_id=f"cand:{n:0>64}",
        passage_id=PSG,
        run_id="run_2026_11_22_aaaaaa",
        config_hash="cfg:0123456789ab",
        attempt_index=0,
        subject={"surface": kw.get("subject", "Aspirin"), "type": "Drug"},
        predicate={"surface": pred},
        object={"surface": kw.get("obj", "headache"), "type": obj_type},
        span_start=0,
        span_end=10,
        span_text="test span.",
        span_match_score=1.0,
        model_id="test-model",
        prompt_id="extract.v1#sha256:" + "a" * 64,
        raw_response_ref="cache:sha256:" + "b" * 64,
        created_at=NOW,
    )


def _verdict(cand: Candidate, verifier_id: str, ok: bool, reason: str | None = None) -> Verdict:
    return Verdict(
        verdict_id=make_verdict_id(cand.cand_id, verifier_id),
        cand_id=cand.cand_id,
        verifier_id=verifier_id,
        decision="pass" if ok else "fail",
        reason_code=None if ok else reason,
        ts=NOW,
    )


def _verdicts(cand: Candidate, nli: bool = True, reason: str = "RELATION_UNKNOWN") -> dict[str, Verdict]:
    return {NLI: _verdict(cand, NLI, nli), SHACL: _verdict(cand, SHACL, False, reason)}


def _gold(m1: str, m2: str, ids: tuple[str, str] = ("C0001", "C0002")) -> ReferenceRelation:
    return ReferenceRelation(
        doc_id="doc:pubmed:1",
        passage_id=PSG,
        relation_type="Negative_Correlation",
        novelty="Novel",
        entity1=ReferenceEntity(ids=[ids[0]], type="Drug", mentions=[m1]),
        entity2=ReferenceEntity(ids=[ids[1]], type="Disease", mentions=[m2]),
    )


class TestCanonicalPredicate:
    def test_schema_name_unchanged(self, known: set[str]) -> None:
        assert canonical_predicate("treats", known) == "treats"

    def test_case_space_and_underscore(self, known: set[str]) -> None:
        assert canonical_predicate("  Associated   With ", known) == "associated_with"
        assert canonical_predicate("Interacts with", known) == "interacts_with"

    def test_auxiliary_stripped(self, known: set[str]) -> None:
        assert canonical_predicate("is associated with", known) == "associated_with"
        assert canonical_predicate("was reduced", known) == "decreases"

    def test_synonyms(self, known: set[str]) -> None:
        assert canonical_predicate("induces", known) == "increases"
        assert canonical_predicate("suppresses", known) == "inhibits"
        assert canonical_predicate("protects against", known) == "prevents"

    def test_ambiguous_and_negations_unmapped(self, known: set[str]) -> None:
        for s in ("improves", "regulates", "reverses", "affects", "does not affect", "failed to affect"):
            assert canonical_predicate(s, known) is None, s

    def test_every_synonym_targets_the_schema(self, known: set[str]) -> None:
        assert set(SYNONYMS.values()) <= known

    def test_unknown_target_ignored(self) -> None:
        assert canonical_predicate("induces", {"treats"}) is None


class TestMappedGraph:
    def test_mapped_and_passes(self, verifier: ShaclVerifier) -> None:
        keep, fix = _cand("1", "treats"), _cand("2", "reduces", obj="fever")
        base, added, tally, unmapped = mapped_graph(
            [keep, fix], {fix.cand_id}, {fix.cand_id: _verdicts(fix)}, verifier
        )
        assert [c.cand_id for c in base] == [keep.cand_id]
        assert [c.predicate.surface for c in added] == ["decreases"]
        assert tally == {"relation_unknown": 1, "mapped": 1, "mapped_pass": 1}
        assert not unmapped

    def test_mapped_then_range_fails(self, verifier: ShaclVerifier) -> None:
        """A Drug cannot 'cause' a Gene: the map exposes a range violation."""
        c = _cand("1", "leads to", obj_type="Gene")
        _, added, tally, _ = mapped_graph([c], {c.cand_id}, {c.cand_id: _verdicts(c)}, verifier)
        assert added == []
        assert tally["mapped_fail_RANGE_VIOLATION"] == 1

    def test_nli_failure_not_mapped(self, verifier: ShaclVerifier) -> None:
        c = _cand("1")
        _, added, tally, _ = mapped_graph([c], {c.cand_id}, {c.cand_id: _verdicts(c, nli=False)}, verifier)
        assert added == [] and tally == {"relation_unknown": 1, "nli_failed": 1}

    def test_other_reason_ignored(self, verifier: ShaclVerifier) -> None:
        c = _cand("1")
        base, added, tally, _ = mapped_graph(
            [c], {c.cand_id}, {c.cand_id: _verdicts(c, reason="RANGE_VIOLATION")}, verifier
        )
        assert base == [] and added == [] and not tally

    def test_unmapped_counted(self, verifier: ShaclVerifier) -> None:
        c = _cand("1", "improves")
        _, added, tally, unmapped = mapped_graph([c], {c.cand_id}, {c.cand_id: _verdicts(c)}, verifier)
        assert added == [] and tally["not_in_map"] == 1 and unmapped == {"improves": 1}


class TestScores:
    def test_added_triple_raises_recall(self) -> None:
        gold = {PSG: [_gold("Aspirin", "headache"), _gold("Aspirin", "fever", ("C0001", "C0003"))]}
        base = [_cand("1", "treats")]
        added = [_cand("2", "decreases", obj="fever")]
        b = _scores(base, [PSG], gold, relation_aware=False)
        m = _scores([*base, *added], [PSG], gold, relation_aware=False)
        out = compare(b, m, [[0], [0]])
        assert metrics(b)["relation_recall"] == 0.5
        assert out["checked_map"]["relation_recall"] == 1.0
        assert out["f1_diff"]["value"] > 0
        assert out["f1_diff"]["ci_low"] == out["f1_diff"]["ci_high"] == out["f1_diff"]["value"]

    def test_empty_graphs(self) -> None:
        out = compare(_scores([], [PSG], {}, False), _scores([], [PSG], {}, False), [[0]])
        assert out["f1_diff"]["value"] is None or out["f1_diff"]["value"] == 0
