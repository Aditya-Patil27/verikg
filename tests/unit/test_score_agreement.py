"""Unit tests for scripts/score_agreement.py using synthetic fixtures."""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))

from score_agreement import (  # noqa: E402
    agrees,
    entity_pair,
    first_try,
    pairs_in_response,
    random_samples,
    recovered,
    summarise,
    tally,
)
from verikg.common.schemas import Candidate  # noqa: E402
from verikg.ingest.biored import ReferenceEntity, ReferenceRelation  # noqa: E402

NOW = "2026-11-22T12:00:00Z"
PSG = "psg:pubmed:1:0"


def _ref(n: str) -> str:
    return "cache:sha256:" + n * 64


def _cand(cand_id: str, attempt: int = 0, response: str = "b", **kw: Any) -> Candidate:
    return Candidate(
        cand_id=f"cand:{cand_id:0>64}",
        passage_id=kw.get("passage_id", PSG),
        run_id="run_2026_11_22_aaaaaa",
        config_hash="cfg:0123456789ab",
        attempt_index=attempt,
        subject={"surface": kw.get("subject", "Aspirin"), "type": "Drug"},
        predicate={"surface": "decreases"},
        object={"surface": kw.get("obj", "headache"), "type": "Disease"},
        span_start=0,
        span_end=10,
        span_text="test span.",
        span_match_score=1.0,
        model_id="test-model",
        prompt_id="extract.v1#sha256:" + "a" * 64,
        raw_response_ref=_ref(response),
        retry_of=f"cand:{'0' * 64}" if attempt > 0 else None,
        triggering_reason="RANGE_VIOLATION" if attempt > 0 else None,
        created_at=NOW,
    )


def _chain(root_id: str, accepted_id: str | None, refs: list[str] | None = None) -> dict[str, Any]:
    return {
        "chain_id": f"chain:{root_id:0>64}",
        "passage_id": PSG,
        "root_cand_id": f"cand:{root_id:0>64}",
        "accepted_cand_id": f"cand:{accepted_id:0>64}" if accepted_id else None,
        "steps": [{"response_ref": r} for r in (refs or [])],
    }


def _gold(m1: str, m2: str) -> ReferenceRelation:
    return ReferenceRelation(
        doc_id="doc:pubmed:1",
        passage_id=PSG,
        relation_type="Negative_Correlation",
        novelty="Novel",
        entity1=ReferenceEntity(ids=["C0001"], type="Drug", mentions=[m1]),
        entity2=ReferenceEntity(ids=["C0002"], type="Disease", mentions=[m2]),
    )


def _response(*pairs: tuple[str, str]) -> str:
    return json.dumps(
        {
            "triples": [
                {"subject": {"surface": s}, "predicate": {"surface": "x"}, "object": {"surface": o}}
                for s, o in pairs
            ]
        }
    )


class TestEntityPair:
    def test_unordered_and_normalised(self) -> None:
        assert entity_pair("Aspirin", " headache.") == entity_pair("HEADACHE", "aspirin")


class TestPairsInResponse:
    def test_parses(self) -> None:
        assert pairs_in_response(_response(("Aspirin", "headache"))) == {entity_pair("aspirin", "headache")}

    def test_fenced(self) -> None:
        text = "```json\n" + _response(("A", "B")) + "\n```"
        assert pairs_in_response(text) == {entity_pair("A", "B")}

    def test_malformed_is_empty(self) -> None:
        assert pairs_in_response("not json") == set()

    def test_skips_bad_items(self) -> None:
        text = json.dumps(
            {"triples": [1, {"subject": {"surface": ""}, "object": {"surface": "B"}}, {"subject": "A"}]}
        )
        assert pairs_in_response(text) == set()


class TestAgrees:
    def test_agrees_with_other_sample(self) -> None:
        samples = {_ref("c"): {entity_pair("Aspirin", "headache")}}
        assert agrees(_cand("1"), samples) is True

    def test_disagrees(self) -> None:
        samples = {_ref("c"): {entity_pair("Aspirin", "fever")}}
        assert agrees(_cand("1"), samples) is False

    def test_own_response_excluded(self) -> None:
        """A random-arm repair cannot agree with the response it came from."""
        samples = {_ref("b"): {entity_pair("Aspirin", "headache")}, _ref("c"): set()}
        assert agrees(_cand("1", response="b"), samples) is False

    def test_no_other_sample(self) -> None:
        assert agrees(_cand("1", response="b"), {_ref("b"): {entity_pair("Aspirin", "headache")}}) is None
        assert agrees(_cand("1"), {}) is None


class TestSelection:
    def test_recovered_once_each(self) -> None:
        cands = [_cand("1"), _cand("2", 1)]
        chains = [_chain("1", "2"), _chain("3", "2"), _chain("4", None)]
        assert [c.cand_id for c in recovered(cands, chains)] == [cands[1].cand_id]

    def test_first_try_excludes_roots(self) -> None:
        cands = [_cand("1"), _cand("5"), _cand("2", 1)]
        assert [c.cand_id for c in first_try(cands, [_chain("1", "2")])] == [cands[1].cand_id]


class TestRandomSamples:
    def test_reads_cache(self, tmp_path: Path) -> None:
        ref = _ref("e")
        digest = "e" * 64
        path = tmp_path / digest[:2] / digest[2:4] / f"{digest}.json"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"response": {"text": _response(("A", "B"))}}), encoding="utf-8")
        out = random_samples([_chain("1", None, [ref, ref])], tmp_path)
        assert out == {PSG: {ref: {entity_pair("A", "B")}}}

    def test_missing_cache_exits(self, tmp_path: Path) -> None:
        with pytest.raises(SystemExit):
            random_samples([_chain("1", None, [_ref("f")])], tmp_path)


class TestTallyAndSummary:
    def test_counts(self) -> None:
        samples = {PSG: {_ref("c"): {entity_pair("Aspirin", "headache")}}}
        gold = {PSG: [_gold("Aspirin", "headache")]}
        triples = [_cand("1"), _cand("2", obj="fever"), _cand("3", passage_id="psg:pubmed:2:0")]
        counts = tally(triples, samples, gold)
        assert counts[PSG] == Counter({"agree": 1, "agree_gold": 1, "disagree": 1, "disagree_gold": 0})
        assert counts["psg:pubmed:2:0"] == Counter({"no_sample": 1})

    def test_summary_point_values(self) -> None:
        rows = [Counter({"agree": 2, "agree_gold": 1, "disagree": 2, "disagree_gold": 0})]
        out = summarise(rows, [[0], [0]])
        assert out["gold_if_agree"]["value"] == 0.5
        assert out["gold_if_disagree"]["value"] == 0.0
        assert out["diff"]["value"] == 0.5
        assert out["agree_rate"]["value"] == 0.5
        assert out["gold_kept"]["value"] == 1.0
        assert out["diff"]["ci_low"] == out["diff"]["ci_high"] == 0.5

    def test_summary_undefined_rate(self) -> None:
        out = summarise([Counter({"disagree": 1})], [[0]])
        assert out["gold_if_agree"]["value"] is None
        assert out["diff"]["ci_low"] is None
