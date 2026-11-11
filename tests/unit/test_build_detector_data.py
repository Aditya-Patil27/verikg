"""Unit tests for scripts/build_detector_data.py using synthetic articles."""

from __future__ import annotations

import random
import sys
from pathlib import Path
from typing import ClassVar

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))

from build_detector_data import (  # noqa: E402
    CHEMICAL,
    DISEASE,
    Pair,
    apply_llm_labels,
    article_pairs,
    balance,
    concepts_of,
    hypothesis,
    orient,
    predicate_for,
    sentence_spans,
)
from verikg.common.schemas import Candidate  # noqa: E402
from verikg.detect.nli import verbalize  # noqa: E402
from verikg.eval.pair_match import RELATION_TYPES  # noqa: E402
from verikg.ingest.biored import Article, Mention, RawRelation  # noqa: E402

GENE = "GeneOrGeneProduct"


def _article(
    text: str, mentions: list[tuple[str, str, str]], relations: list[tuple[str, str, str]]
) -> Article:
    """``mentions`` are (concept id, type, surface); each surface's first occurrence is used."""
    built = []
    for cid, etype, surface in mentions:
        start = text.index(surface)
        built.append(Mention(ids=(cid,), type=etype, surface=surface, start=start, end=start + len(surface)))
    return Article(
        pmid="1",
        title=text.split("\n")[0],
        text=text,
        mentions=tuple(built),
        dropped_mentions=(),
        relations=tuple(RawRelation(a, b, t, "Novel") for a, b, t in relations),
    )


class TestSentenceSpans:
    def test_splits_on_break_and_newline(self) -> None:
        text = "Title here\nAspirin helps. Cisplatin hurts.  (A) third."
        assert [text[a:b] for a, b in sentence_spans(text)] == [
            "Title here",
            "Aspirin helps.",
            "Cisplatin hurts.",
            "(A) third.",
        ]

    def test_no_split_before_lowercase(self) -> None:
        text = "Given 5 mg. daily it worked."
        assert [text[a:b] for a, b in sentence_spans(text)] == [text]

    def test_empty(self) -> None:
        assert sentence_spans("") == []
        assert sentence_spans("  \n ") == []


class TestHypothesis:
    def test_matches_pipeline_verbalize(self) -> None:
        """Training hypotheses must be the exact sentence the detector sees at run time."""
        cand = Candidate(
            cand_id=f"cand:{'1' * 64}",
            passage_id="psg:pubmed:1:0",
            run_id="run_2026_09_21_aaaaaa",
            config_hash="cfg:0123456789ab",
            attempt_index=0,
            subject={"surface": " Aspirin ", "type": "Drug"},
            predicate={"surface": "associated_with"},
            object={"surface": "headache", "type": "Disease"},
            span_start=0,
            span_end=4,
            span_text="text",
            span_match_score=1.0,
            model_id="m",
            prompt_id="extract.v1#sha256:" + "a" * 64,
            raw_response_ref="cache:sha256:" + "b" * 64,
            created_at="2026-09-21T20:00:00Z",
        )
        assert hypothesis(" Aspirin ", "associated_with", "headache") == verbalize(cand)
        assert hypothesis("A", "causes", "B") == "A causes B."


class TestOrient:
    def test_disease_is_object(self) -> None:
        assert orient(("flu", DISEASE), ("IL6", GENE)) == (("IL6", GENE), ("flu", DISEASE))

    def test_chemical_is_subject(self) -> None:
        assert orient(("IL6", GENE), ("aspirin", CHEMICAL)) == (("aspirin", CHEMICAL), ("IL6", GENE))

    def test_tie_keeps_order(self) -> None:
        assert orient(("A", GENE), ("B", GENE)) == (("A", GENE), ("B", GENE))


class TestPredicateFor:
    @pytest.mark.parametrize(
        ("relation_type", "subj", "obj"),
        [
            ("Association", GENE, DISEASE),
            ("Positive_Correlation", CHEMICAL, DISEASE),
            ("Positive_Correlation", GENE, GENE),
            ("Negative_Correlation", CHEMICAL, DISEASE),
            ("Negative_Correlation", GENE, DISEASE),
            ("Negative_Correlation", CHEMICAL, GENE),
            ("Bind", CHEMICAL, GENE),
            ("Drug_Interaction", CHEMICAL, CHEMICAL),
        ],
    )
    def test_maps_back_to_its_type(self, relation_type: str, subj: str, obj: str) -> None:
        """Every predicate drawn must score as this relation type under the eval's +rel rule."""
        rng = random.Random(0)
        for _ in range(20):
            assert relation_type in RELATION_TYPES[predicate_for(relation_type, subj, obj, rng)]

    def test_disease_direction(self) -> None:
        rng = random.Random(0)
        assert predicate_for("Positive_Correlation", GENE, DISEASE, rng) == "causes"
        assert predicate_for("Negative_Correlation", GENE, DISEASE, rng) == "prevents"

    def test_unusable_type(self) -> None:
        with pytest.raises(ValueError, match=r"no extract\.v2 predicate"):
            predicate_for("Cotreatment", CHEMICAL, CHEMICAL, random.Random(0))


class TestConcepts:
    def test_skips_blank_and_dash_ids(self) -> None:
        art = _article("A and B.", [("C1", GENE, "A")], [])
        art = Article(
            pmid=art.pmid,
            title=art.title,
            text=art.text,
            mentions=(*art.mentions, Mention(("-",), GENE, "B", 6, 7), Mention(("",), GENE, "B", 6, 7)),
            dropped_mentions=(),
            relations=(),
        )
        assert set(concepts_of(art)) == {"C1"}


class TestArticlePairs:
    TEXT = "Title\nAspirin lowers IL6 in flu. Cisplatin was given. IL8 rose."
    MENTIONS: ClassVar[list[tuple[str, str, str]]] = [
        ("D1", CHEMICAL, "Aspirin"),
        ("G1", GENE, "IL6"),
        ("X1", DISEASE, "flu"),
        ("D2", CHEMICAL, "Cisplatin"),
        ("G2", GENE, "IL8"),
    ]

    def test_kinds_and_labels(self) -> None:
        art = _article(self.TEXT, self.MENTIONS, [("D1", "G1", "Negative_Correlation")])
        pools = article_pairs(art, random.Random(0))
        assert {p.label for p in pools["pos"]} == {"entailment"}
        assert {p.label for p in pools["n1"]} == {"neutral"}
        assert {p.label for p in pools["n2"]} == {"neutral"}
        assert {p.label for p in pools["n3"]} == {"contradiction"}
        assert len(pools["pos"]) == 1 and len(pools["n3"]) == 1
        # Aspirin-flu and IL6-flu co-occur with no gold relation.
        assert len(pools["n1"]) == 2
        pos = pools["pos"][0]
        assert pos.premise == "Aspirin lowers IL6 in flu."
        assert pos.hypothesis.split()[1] in ("decreases", "inhibits")

    def test_n2_swap_is_absent_and_same_type(self) -> None:
        art = _article(self.TEXT, self.MENTIONS, [("D1", "G1", "Negative_Correlation")])
        for seed in range(10):
            for p in article_pairs(art, random.Random(seed))["n2"]:
                assert ("Cisplatin" in p.hypothesis) != ("IL8" in p.hypothesis)
                assert "Cisplatin" not in p.premise and "IL8" not in p.premise

    def test_unusable_type_gives_no_positive(self) -> None:
        art = _article(self.TEXT, self.MENTIONS, [("D1", "G1", "Cotreatment")])
        pools = article_pairs(art, random.Random(0))
        assert pools["pos"] == [] and pools["n3"] == [] and pools["n2"] == []

    def test_species_make_no_pairs(self) -> None:
        """BioRED never relates a species, so "X interacts with patients." is not a useful negative."""
        mentions = [("D1", CHEMICAL, "Aspirin"), ("T1", "OrganismTaxon", "patients")]
        art = _article("Title\nAspirin was given to patients.", mentions, [])
        assert all(pool == [] for pool in article_pairs(art, random.Random(0)).values())

    def test_one_span_two_concepts_skipped(self) -> None:
        """A comma-joined annotation gives two concepts the same span: nothing to state."""
        text = "Title\nIL6 rose."
        art = Article(
            pmid="1",
            title="Title",
            text=text,
            mentions=(Mention(("G1", "G2"), GENE, "IL6", 6, 9),),
            dropped_mentions=(),
            relations=(RawRelation("G1", "G2", "Bind", "Novel"),),
        )
        assert all(pool == [] for pool in article_pairs(art, random.Random(0)).values())

    def test_distinct_spans_pair(self) -> None:
        mentions = [("G1", GENE, "IL6"), ("G2", GENE, "IL6R")]
        art = _article("Title\nIL6 binds IL6R.", mentions, [("G1", "G2", "Bind")])
        pools = article_pairs(art, random.Random(0))
        assert [p.hypothesis for p in pools["pos"]] in (
            ["IL6 interacts with IL6R."],
            ["IL6R interacts with IL6."],
        )


class TestBalance:
    @staticmethod
    def _pairs(kind: str, label: str, n: int, prefix: str = "") -> list[Pair]:
        return [Pair("psg:pubmed:1:0", f"{prefix}premise {i}", f"{kind} {i}.", label, kind) for i in range(n)]

    def test_caps(self) -> None:
        pools = {
            "pos": self._pairs("pos", "entailment", 4),
            "n1": self._pairs("n1", "neutral", 10),
            "n2": self._pairs("n2", "neutral", 10),
            "n3": self._pairs("n3", "contradiction", 10),
        }
        kinds = [p.kind for p in balance(pools, random.Random(0))]
        assert kinds.count("pos") == 4
        assert kinds.count("n1") == 4
        assert kinds.count("n2") == 2
        assert kinds.count("n3") == 2

    def test_cap_counts_unique_positives(self) -> None:
        """Duplicate positives must not raise the negative caps."""
        pools = {
            "pos": self._pairs("pos", "entailment", 2) * 3,
            "n1": self._pairs("n1", "neutral", 10),
            "n2": [],
            "n3": [],
        }
        kinds = [p.kind for p in balance(pools, random.Random(0))]
        assert kinds.count("pos") == 2 and kinds.count("n1") == 2

    def test_drops_conflicting_and_duplicate_text(self) -> None:
        clash = Pair("psg:pubmed:1:0", "same premise", "same hyp.", "entailment", "pos")
        dup = Pair("psg:pubmed:1:0", "p", "h.", "entailment", "pos")
        pools = {
            "pos": [clash, dup, dup],
            "n1": [Pair("psg:pubmed:1:0", "same premise", "same hyp.", "neutral", "n1")],
            "n2": [],
            "n3": [],
        }
        assert balance(pools, random.Random(0)) == [dup]


def _rows(*labels: str) -> list[dict[str, str]]:
    return [
        {
            "pair_id": f"pos:{i}",
            "passage_id": "psg:pubmed:1:0",
            "premise": "p",
            "hypothesis": "h",
            "label": "entailment",
            "kind": "pos",
        }
        for i in range(len(labels))
    ]


def _labelled(rows: list[dict[str, str]], llm: list[str | None]) -> list[dict[str, object]]:
    return [r | {"llm_label": lab} for r, lab in zip(rows, llm, strict=True)]


def test_llm_labels_replace_the_distant_label_and_keep_it_for_the_record() -> None:
    rows = _rows("a", "b", "c")
    out, stats = apply_llm_labels(rows, _labelled(rows, ["entailment", "neutral", None]), {"psg:pubmed:1:0"})
    assert [r["label"] for r in out] == ["entailment", "neutral", "entailment"]
    assert out[1]["distant_label"] == "entailment"
    assert stats == {"entailment->entailment": 1, "entailment->neutral": 1, "unlabelled": 1}


def test_llm_labels_from_another_build_are_refused() -> None:
    """A label file from an older train.jsonl would silently attach labels to the wrong pairs."""
    rows = _rows("a", "b")
    stale = _labelled(rows, ["neutral", "neutral"])
    stale[1]["pair_id"] = "pos:other"
    with pytest.raises(SystemExit, match="rebuild"):
        apply_llm_labels(rows, stale, {"psg:pubmed:1:0"})


def test_llm_labels_outside_train_are_refused() -> None:
    """ADR-007: labels bought for train passages only."""
    rows = _rows("a")
    with pytest.raises(SystemExit, match="ADR-007"):
        apply_llm_labels(rows, _labelled(rows, ["neutral"]), {"psg:pubmed:2:0"})


def test_an_unknown_llm_label_is_refused() -> None:
    rows = _rows("a")
    with pytest.raises(SystemExit, match="maybe"):
        apply_llm_labels(rows, _labelled(rows, ["maybe"]), {"psg:pubmed:1:0"})
