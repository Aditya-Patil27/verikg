"""Unit tests for scripts/eval_detector.py helpers (and the Kaggle script's AUROC)."""

from __future__ import annotations

import random
import sys
from pathlib import Path
from typing import Any

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))

from eval_detector import auroc, bootstrap_auroc, gold_labels, youden_threshold  # noqa: E402
from verikg.common.schemas import Candidate  # noqa: E402
from verikg.ingest.biored import ReferenceEntity, ReferenceRelation  # noqa: E402

PSG = "psg:pubmed:1:0"


def _cand(subject: str, predicate: str, obj: str) -> Candidate:
    return Candidate(
        cand_id=f"cand:{'1' * 64}",
        passage_id=PSG,
        run_id="run_2026_09_21_aaaaaa",
        config_hash="cfg:0123456789ab",
        attempt_index=0,
        subject={"surface": subject, "type": "Drug"},
        predicate={"surface": predicate},
        object={"surface": obj, "type": "Disease"},
        span_start=0,
        span_end=4,
        span_text="text",
        span_match_score=1.0,
        model_id="m",
        prompt_id="extract.v1#sha256:" + "a" * 64,
        raw_response_ref="cache:sha256:" + "b" * 64,
        created_at="2026-09-21T20:00:00Z",
    )


def _gold(relation_type: str = "Negative_Correlation") -> ReferenceRelation:
    return ReferenceRelation(
        doc_id="doc:pubmed:1",
        passage_id=PSG,
        relation_type=relation_type,
        novelty="Novel",
        entity1=ReferenceEntity(ids=["C1"], type="Drug", mentions=["Aspirin"]),
        entity2=ReferenceEntity(ids=["C2"], type="Disease", mentions=["headache"]),
    )


class TestAuroc:
    def test_perfect_and_inverted(self) -> None:
        assert auroc([0.1, 0.2, 0.8, 0.9], [False, False, True, True]) == 1.0
        assert auroc([0.9, 0.8, 0.2, 0.1], [False, False, True, True]) == 0.0

    def test_ties_count_half(self) -> None:
        assert auroc([0.5, 0.5], [True, False]) == 0.5
        assert auroc([0.5, 0.5, 0.5, 0.9], [False, True, False, True]) == pytest.approx(0.75)

    def test_one_class(self) -> None:
        assert auroc([0.1, 0.2], [True, True]) is None
        assert auroc([], []) is None

    def test_matches_brute_force(self) -> None:
        rng = random.Random(3)
        scores = [round(rng.random(), 1) for _ in range(60)]
        labels = [rng.random() < 0.4 for _ in range(60)]
        pos = [s for s, y in zip(scores, labels, strict=True) if y]
        neg = [s for s, y in zip(scores, labels, strict=True) if not y]
        brute = sum(1.0 if p > n else 0.5 if p == n else 0.0 for p in pos for n in neg) / (
            len(pos) * len(neg)
        )
        assert auroc(scores, labels) == pytest.approx(brute)

    def test_kaggle_copy_agrees(self) -> None:
        """The standalone Kaggle script carries its own AUROC; it must match this one."""
        pytest.importorskip("torch")
        pytest.importorskip("transformers")
        sys.path.insert(0, str(REPO / "scripts" / "kaggle" / "detector"))
        from train_detector import auroc as kaggle_auroc

        rng = random.Random(5)
        scores = [round(rng.random(), 2) for _ in range(80)]
        labels = [rng.random() < 0.3 for _ in range(80)]
        assert kaggle_auroc(scores, labels) == pytest.approx(auroc(scores, labels))
        assert kaggle_auroc([0.1], [True]) is None


class TestYouden:
    def test_separable(self) -> None:
        assert youden_threshold([0.1, 0.2, 0.7, 0.9], [False, False, True, True]) == 0.7

    def test_lowest_of_ties(self) -> None:
        # t=0.3 and t=0.6 both give J=0.5; the lower one wins.
        assert youden_threshold([0.1, 0.3, 0.5, 0.6], [False, True, False, True]) == 0.3

    def test_needs_both_classes(self) -> None:
        with pytest.raises(ValueError, match="both classes"):
            youden_threshold([0.1, 0.2], [True, True])


class TestBootstrapAuroc:
    @staticmethod
    def _items(n_passages: int, flip: bool = False) -> tuple[list[tuple[str, float, float, bool]], list[str]]:
        items: list[tuple[str, float, float, bool]] = []
        for i in range(n_passages):
            pid = f"psg:pubmed:{i}:0"
            # score ranks perfectly; base ranks backwards.
            items.append((pid, 0.9, 0.1, not flip))
            items.append((pid, 0.1, 0.9, flip))
        return items, [f"psg:pubmed:{i}:0" for i in range(n_passages)]

    def test_paired_gain(self) -> None:
        items, passages = self._items(20)
        draws = [[random.Random(s).randrange(20) for _ in range(20)] for s in range(50)]
        res: dict[str, Any] = bootstrap_auroc(items, draws, passages)
        assert res["auroc"] == 1.0
        assert res["gain_over_zeroshot"] == 1.0
        assert res["ci"] == [1.0, 1.0] and res["gain_ci"] == [1.0, 1.0]
        assert res["valid_resamples"] == 50
        assert res["n"] == 40 and res["n_gold"] == 20

    def test_skips_one_class_resamples(self) -> None:
        items = [("p0", 0.9, 0.9, True), ("p1", 0.1, 0.1, False)]
        res = bootstrap_auroc(items, [[0, 0], [0, 1], [1, 1]], ["p0", "p1"])
        assert res["valid_resamples"] == 1
        assert res["gain_over_zeroshot"] == 0.0

    def test_passages_without_items(self) -> None:
        items = [("p0", 0.9, 0.5, True), ("p0", 0.1, 0.5, False)]
        res = bootstrap_auroc(items, [[0, 1], [1, 1]], ["p0", "p_empty"])
        assert res["valid_resamples"] == 1
        assert res["gain_over_zeroshot"] == 0.5


class TestGoldLabels:
    def test_exact_and_rel(self) -> None:
        assert gold_labels(_cand("Aspirin", "decreases", "headache"), [_gold()]) == (True, True)

    def test_pair_right_predicate_wrong(self) -> None:
        assert gold_labels(_cand("Aspirin", "increases", "headache"), [_gold()]) == (True, False)

    def test_no_match(self) -> None:
        assert gold_labels(_cand("Ibuprofen", "decreases", "headache"), [_gold()]) == (False, False)
        assert gold_labels(_cand("Aspirin", "decreases", "headache"), []) == (False, False)
