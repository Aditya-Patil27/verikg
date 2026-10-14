"""Unit tests for scripts/score_recall_ceiling.py using synthetic fixtures."""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))

from score_recall_ceiling import _funnel, _hits, _kept, _summarise  # noqa: E402
from verikg.common.schemas import Candidate  # noqa: E402
from verikg.eval.pair_match import MATCHERS, score_passage  # noqa: E402
from verikg.ingest.biored import ReferenceEntity, ReferenceRelation  # noqa: E402

NOW = "2026-09-21T20:00:00Z"
PSG = "psg:pubmed:1:0"


def _cand(cand_id: str, attempt: int = 0, subject: str = "Aspirin", obj: str = "headache") -> Candidate:
    return Candidate(
        cand_id=f"cand:{cand_id:0>64}",
        passage_id=PSG,
        run_id="run_2026_09_21_aaaaaa",
        config_hash="cfg:0123456789ab",
        attempt_index=attempt,
        subject={"surface": subject, "type": "Drug"},
        predicate={"surface": "treats"},
        object={"surface": obj, "type": "Disease"},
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


def _rel(e1: tuple[str, list[str]], e2: tuple[str, list[str]]) -> ReferenceRelation:
    """A gold relation between two entities, each given as (concept id, mentions)."""
    return ReferenceRelation(
        doc_id="doc:pubmed:1",
        passage_id=PSG,
        relation_type="Association",
        novelty="Novel",
        entity1=ReferenceEntity(ids=[e1[0]], type="Chemical", mentions=e1[1]),
        entity2=ReferenceEntity(ids=[e2[0]], type="Disease", mentions=e2[1]),
    )


ASPIRIN = ("C1", ["Aspirin", "ASA"])
HEADACHE = ("D1", ["headache"])
FEVER = ("D2", ["fever"])
RASH = ("D3", ["rash"])
IBUPROFEN = ("C2", ["ibuprofen"])


class TestHits:
    def test_exact_equal(self) -> None:
        assert _hits("asa", {"aspirin", "asa"}, contains=False) is True

    def test_exact_no_substring(self) -> None:
        assert _hits("aspirin therapy", {"aspirin"}, contains=False) is False

    def test_contains_whole_word(self) -> None:
        assert _hits("aspirin therapy", {"aspirin"}, contains=True) is True

    def test_contains_not_inside_a_word(self) -> None:
        assert _hits("aspirinate", {"aspirin"}, contains=True) is False

    def test_contains_skips_short_mentions(self) -> None:
        """Mentions under 3 chars are never looked for inside a longer term."""
        assert _hits("no synthase", {"no"}, contains=True) is False

    def test_empty_term(self) -> None:
        assert _hits("", {""}, contains=True) is False


class TestFunnel:
    """One passage, one relation per bin."""

    def setup_method(self) -> None:
        self.relations = [
            _rel(ASPIRIN, HEADACHE),  # matched: a kept triple links them
            _rel(ASPIRIN, FEVER),  # both extracted, never linked
            _rel(ASPIRIN, RASH),  # only aspirin extracted
            _rel(IBUPROFEN, RASH),  # neither extracted
            _rel(ASPIRIN, ("C1", ["aspirin"])),  # self-relation
        ]
        self.pairs = [("headache", "ASPIRIN"), ("fever", "nausea")]

    def test_bins(self) -> None:
        counts = _funnel(self.pairs, self.relations, "exact")
        assert counts["matched"] == 1
        assert counts["both_extracted"] == 1
        assert counts["one_extracted"] == 1
        assert counts["neither_extracted"] == 1
        assert counts["self_relation"] == 1

    def test_matched_agrees_with_eval(self) -> None:
        """Per-relation matching sums to the eval's passage-level count."""
        for name, (normalize, contains, _) in MATCHERS.items():
            counts = _funnel(self.pairs, self.relations, name)
            score = score_passage(self.pairs, self.relations, normalize, contains=contains)
            assert counts["matched"] == score.n_relations_matched
            assert sum(counts.values()) - counts["self_relation"] == score.n_relations

    def test_contains_moves_a_miss(self) -> None:
        """'rash on the arm' is only a hit for rash under contains."""
        pairs = [("headache", "ASPIRIN"), ("aspirin", "rash on the arm")]
        assert _funnel(pairs, self.relations, "exact")["matched"] == 1
        assert _funnel(pairs, self.relations, "contains")["matched"] == 2

    def test_no_candidates(self) -> None:
        counts = _funnel([], self.relations, "exact")
        assert counts["neither_extracted"] == 4
        assert counts["matched"] == 0


class TestSummarise:
    def test_numbers(self) -> None:
        block = _summarise(
            Counter(matched=10, both_extracted=5, one_extracted=50, neither_extracted=35, self_relation=1)
        )
        assert block["n_relations"] == 100
        assert block["n_missed"] == 90
        assert block["n_self_relations_excluded"] == 1
        assert block["funnel"]["both_extracted"]["share_of_missed"] == pytest.approx(5 / 90)
        r = block["recall"]
        assert r["current"] == pytest.approx(0.10)
        assert r["addressable"] == pytest.approx(0.15)
        assert r["current"] + r["headroom_retry"] + r["headroom_extraction"] == pytest.approx(1.0)
        assert block["extraction_to_retry_headroom"] == pytest.approx(85 / 5)

    def test_empty(self) -> None:
        block = _summarise(Counter())
        assert block["recall"]["current"] is None
        assert block["extraction_to_retry_headroom"] is None


class TestKept:
    def test_no_judges_keeps_every_row(self, tmp_path: Path) -> None:
        cands = [_cand("01"), _cand("02")]
        kept, scored_set = _kept(tmp_path, cands)
        assert kept == cands
        assert scored_set == "all"

    def test_judged_run(self, tmp_path: Path) -> None:
        """Attempt-0 passes plus accepted retries; rejected roots and failed retries drop."""
        c1, c2, c3 = _cand("01"), _cand("02"), _cand("03")
        c2r1, c3r1 = _cand("21", attempt=1), _cand("31", attempt=1)
        chains: list[dict[str, Any]] = [
            {"root_cand_id": c2.cand_id, "accepted_cand_id": c2r1.cand_id},
            {"root_cand_id": c3.cand_id, "accepted_cand_id": None},
        ]
        (tmp_path / "trajectories.jsonl").write_text(
            "".join(json.dumps(c) + "\n" for c in chains), encoding="utf-8"
        )
        kept, scored_set = _kept(tmp_path, [c1, c2, c3, c2r1, c3r1])
        assert [c.cand_id for c in kept] == [c1.cand_id, c2r1.cand_id]
        assert scored_set == "kept"
