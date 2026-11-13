"""BioRED ingest contract tests (no network).

The failures guarded here are all silent: an offset that is off by the length
of a separator, a PMID that lands in both dev and test, a smoke set that quietly
changes between runs or borrows a test document, a rerun that clobbers a table.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path

import orjson
import pytest

from verikg.common.jsonl import read_rows
from verikg.common.schemas import Document, Passage
from verikg.ingest.biored import (
    SPLIT_FILES,
    Article,
    PassageEntities,
    ReferenceRelation,
    build_splits,
    ingest,
    main,
    parse_bioc,
    to_document,
    to_passage,
    to_passage_entities,
    to_reference_relations,
)

NOW = datetime(2026, 9, 13, 12, 0, 0, tzinfo=UTC)

TITLE = "BRCA1 variants and breast cancer."  # 33 chars -> abstract offset 34
ABSTRACT = "We found BRCA1 and TP53 raise breast cancer risk. Tamoxifen helps. "  # trailing space


def _doc(pmid: str, title: str = TITLE, abstract: str = ABSTRACT, extra: str = "") -> str:
    off = len(title) + 1
    return f"""<document><id>{pmid}</id>
<passage><infon key="type">title</infon><offset>0</offset><text>{title}</text>
<annotation id="0"><infon key="identifier">672</infon><infon key="type">GeneOrGeneProduct</infon>
<location offset="0" length="5"/><text>BRCA1</text></annotation>
<annotation id="1"><infon key="identifier">D001943</infon><infon key="type">DiseaseOrPhenotypicFeature</infon>
<location offset="19" length="13"/><text>breast cancer</text></annotation>
</passage>
<passage><infon key="type">abstract</infon><offset>{off}</offset><text>{abstract}</text>
<annotation id="2"><infon key="identifier">672,7157</infon><infon key="type">GeneOrGeneProduct</infon>
<location offset="{off + 9}" length="14"/><text>BRCA1 and TP53</text></annotation>
<annotation id="3"><infon key="identifier">D001943</infon><infon key="type">DiseaseOrPhenotypicFeature</infon>
<location offset="{off + 30}" length="13"/><text>breast cancer</text></annotation>
<annotation id="4"><infon key="identifier">D013629</infon><infon key="type">ChemicalEntity</infon>
<location offset="{off + 50}" length="9"/><text>Tamoxifen</text></annotation>
{extra}
</passage>
<relation id="R0"><infon key="entity1">672</infon><infon key="entity2">D001943</infon>
<infon key="type">Positive_Correlation</infon><infon key="novel">Novel</infon></relation>
<relation id="R1"><infon key="entity1">7157</infon><infon key="entity2">D001943</infon>
<infon key="type">Association</infon><infon key="novel">No</infon></relation>
</document>"""


def _collection(*docs: str) -> bytes:
    head = "<?xml version='1.0' encoding='UTF-8'?><collection><source>PubTator</source>"
    return f"{head}{''.join(docs)}</collection>".encode()


#: One mention whose offset is deliberately wrong: it must be dropped and counted, not kept.
BAD_MENTION = (
    '<annotation id="9"><infon key="identifier">D013629</infon><infon key="type">ChemicalEntity</infon>'
    f'<location offset="{len(TITLE) + 1 + 51}" length="9"/><text>Tamoxifen</text></annotation>'
)


def _raw(train: list[str], dev: list[str], test: list[str]) -> dict[str, bytes]:
    return {
        "train": _collection(*(_doc(p) for p in train)),
        "dev": _collection(*(_doc(p) for p in dev)),
        "test": _collection(*(_doc(p) for p in test)),
    }


def _one(extra: str = "") -> Article:
    (article,) = parse_bioc(_collection(_doc("123", extra=extra)))
    return article


# --------------------------------------------------------------------------- #
# Parsing and offsets
# --------------------------------------------------------------------------- #
def test_parse_extracts_title_abstract_mentions_relations() -> None:
    a = _one()
    assert a.pmid == "123"
    assert a.title == TITLE
    assert a.abstract == ABSTRACT.rstrip()
    assert a.text == f"{TITLE}\n{ABSTRACT.rstrip()}"
    assert len(a.mentions) == 5
    assert a.mentions[2].ids == ("672", "7157")
    assert [(r.entity1, r.entity2, r.relation_type, r.novelty) for r in a.relations] == [
        ("672", "D001943", "Positive_Correlation", "Novel"),
        ("7157", "D001943", "Association", "No"),
    ]


def test_every_kept_mention_reproduces_its_surface() -> None:
    a = _one()
    assert a.dropped_mentions == ()
    for m in a.mentions:
        assert a.text[m.start : m.end] == m.surface


def test_mismatched_offset_is_dropped_and_counted_not_kept() -> None:
    a = _one(extra=BAD_MENTION)
    assert len(a.dropped_mentions) == 1
    assert all(a.text[m.start : m.end] == m.surface for m in a.mentions)


def test_offset_layout_violation_raises() -> None:
    broken = _doc("123").replace(f"<offset>{len(TITLE) + 1}</offset>", f"<offset>{len(TITLE) + 2}</offset>")
    with pytest.raises(ValueError, match="layout requires"):
        parse_bioc(_collection(broken))


# --------------------------------------------------------------------------- #
# Rows
# --------------------------------------------------------------------------- #
def test_document_and_passage_invariant() -> None:
    a = _one()
    doc = to_document(a, split="train", retrieved_at=NOW)
    psg = to_passage(a)
    assert doc.doc_id == "doc:pubmed:123"
    assert doc.external_id == "123"
    assert doc.meta == {"title": TITLE, "biored_split": "train"}
    assert psg.passage_id == "psg:pubmed:123:0"
    assert psg.doc_id == doc.doc_id
    assert (psg.start, psg.end) == (0, len(doc.text))
    assert psg.text == doc.text[psg.start : psg.end]
    # Round-trip through the strict models: stripping must not have moved anything.
    assert Document.model_validate(doc.model_dump()).text == doc.text
    assert Passage.model_validate(psg.model_dump()).text == doc.text


def test_reference_relation_resolves_comma_joined_ids() -> None:
    rows = to_reference_relations(_one())
    assert len(rows) == 2
    tp53 = rows[1].entity1
    assert tp53.ids == ["7157"]
    assert tp53.type == "GeneOrGeneProduct"
    assert tp53.mentions == ["BRCA1 and TP53"]
    assert rows[0].entity1.mentions == ["BRCA1", "BRCA1 and TP53"]
    assert rows[0].entity2.mentions == ["breast cancer"]
    assert rows[0].source == "biored"


# --------------------------------------------------------------------------- #
# Splits
# --------------------------------------------------------------------------- #
def test_splits_disjoint_and_smoke_is_numeric_prefix_of_train() -> None:
    splits = build_splits({"train": ["900", "10000", "80"], "dev": ["5"], "test": ["6"]}, smoke_size=2)
    assert splits["train"] == ["psg:pubmed:80:0", "psg:pubmed:900:0", "psg:pubmed:10000:0"]
    assert splits["smoke"] == ["psg:pubmed:80:0", "psg:pubmed:900:0"]
    assert set(splits) == {"source", "smoke_rule", "smoke", "train", "dev", "test"}
    buckets = [set(splits[s]) for s in ("train", "dev", "test")]
    assert not (buckets[0] & buckets[1] or buckets[0] & buckets[2] or buckets[1] & buckets[2])


def test_smoke_is_deterministic_regardless_of_input_order() -> None:
    a = build_splits({"train": ["3", "1", "2"], "dev": [], "test": []}, smoke_size=2)
    b = build_splits({"train": ["2", "3", "1"], "dev": [], "test": []}, smoke_size=2)
    assert a == b


def test_doc_in_two_splits_raises() -> None:
    with pytest.raises(ValueError, match="both train and test"):
        build_splits({"train": ["1", "2"], "dev": [], "test": ["2"]}, smoke_size=1)


# --------------------------------------------------------------------------- #
# Entity lists (ADR-027)
# --------------------------------------------------------------------------- #
def test_passage_entities_list_every_entity_not_only_related_ones() -> None:
    """Tamoxifen is in no relation and is still listed, so the list does not say who is related."""
    article = _one()
    listed = to_passage_entities(article)
    assert [(e.ids, e.type) for e in listed.entities] == [
        (["672"], "GeneOrGeneProduct"),
        (["D001943"], "DiseaseOrPhenotypicFeature"),
        (["7157"], "GeneOrGeneProduct"),
        (["D013629"], "ChemicalEntity"),
    ]
    assert listed.entities[0].mentions == ["BRCA1", "BRCA1 and TP53"]
    assert listed.entities[3].mentions == ["Tamoxifen"]
    in_relations = {r.entity1 for r in article.relations} | {r.entity2 for r in article.relations}
    assert "D013629" not in in_relations


def test_passage_entities_do_not_depend_on_the_relations() -> None:
    doc = _doc("123")
    (stripped,) = parse_bioc(_collection(re.sub(r"<relation .*?</relation>", "", doc, flags=re.S)))
    assert not stripped.relations
    assert to_passage_entities(stripped) == to_passage_entities(_one())


def test_unlinked_mentions_are_left_out_of_the_entity_list() -> None:
    unlinked = (
        '<annotation id="9"><infon key="identifier">-</infon><infon key="type">ChemicalEntity</infon>'
        f'<location offset="{len(TITLE) + 1}" length="2"/><text>We</text></annotation>'
    )
    listed = to_passage_entities(_one(unlinked))
    assert [e.ids for e in listed.entities] == [["672"], ["D001943"], ["7157"], ["D013629"]]


# --------------------------------------------------------------------------- #
# End to end on disk
# --------------------------------------------------------------------------- #
def test_ingest_writes_all_outputs(tmp_path: Path) -> None:
    out = tmp_path / "biored"
    stats = ingest(_raw(["30", "10", "20"], ["40"], ["50"]), out, retrieved_at=NOW, smoke_size=2)
    assert stats["documents"] == {"train": 3, "dev": 1, "test": 1}
    assert stats["mentions_offset_mismatch"] == 0

    docs = {d.doc_id: d for d in read_rows(out / "documents.jsonl", table="documents")}
    for p in read_rows(out / "passages.jsonl", table="passages"):
        assert isinstance(p, Passage)
        doc = docs[p.doc_id]
        assert isinstance(doc, Document)
        assert p.text == doc.text[p.start : p.end]

    splits = orjson.loads((out / "splits.json").read_bytes())
    assert splits["smoke"] == ["psg:pubmed:10:0", "psg:pubmed:20:0"]
    assert set(splits["smoke"]) <= set(splits["train"])

    lines = (out / "reference_relations.jsonl").read_bytes().splitlines()
    assert len(lines) == 10
    ReferenceRelation.model_validate(orjson.loads(lines[0]))

    listed = [
        PassageEntities.model_validate(orjson.loads(x))
        for x in (out / "entities.jsonl").read_bytes().splitlines()
    ]
    assert {e.passage_id for e in listed} == {f"psg:pubmed:{n}:0" for n in (10, 20, 30, 40, 50)}
    assert all(len(e.entities) == 4 for e in listed)


def test_entities_only_adds_the_file_and_touches_nothing_else(tmp_path: Path) -> None:
    """A folder ingested before ADR-027 gets entities.jsonl without a rebuild."""
    raw, out = _raw_dir(tmp_path), tmp_path / "out"
    assert main(["--raw", str(raw), "--out", str(out), "--retrieved-at", "2026-09-13T12:00:00+00:00"]) == 0
    full = (out / "entities.jsonl").read_bytes()
    (out / "entities.jsonl").unlink()
    before = {p.name: p.read_bytes() for p in out.iterdir()}

    assert main(["--raw", str(raw), "--out", str(out), "--entities-only"]) == 0
    assert (out / "entities.jsonl").read_bytes() == full
    assert {p.name: p.read_bytes() for p in out.iterdir() if p.name != "entities.jsonl"} == before
    assert main(["--raw", str(raw), "--out", str(out), "--entities-only"]) == 2  # never overwrites


def _raw_dir(tmp_path: Path) -> Path:
    raw = tmp_path / "raw"
    (raw / "BioRED").mkdir(parents=True)
    pmids = {"train": [str(i) for i in range(1, 51)], "dev": ["100"], "test": ["200"]}
    for split, name in SPLIT_FILES.items():
        (raw / "BioRED" / name).write_bytes(_collection(*(_doc(p) for p in pmids[split])))
    return raw


def test_main_refuses_overwrite_without_force(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    raw, out = _raw_dir(tmp_path), tmp_path / "out"
    argv = ["--raw", str(raw), "--out", str(out), "--retrieved-at", "2026-09-13T12:00:00+00:00"]
    assert main(argv) == 0
    before = (out / "documents.jsonl").read_bytes()

    capsys.readouterr()
    assert main(argv) == 2
    assert "--force" in capsys.readouterr().err
    assert (out / "documents.jsonl").read_bytes() == before

    (out / "stray.txt").write_text("x")
    assert main([*argv, "--force"]) == 0
    assert not (out / "stray.txt").exists()
    assert (out / "documents.jsonl").read_bytes() == before  # same input + timestamp -> same bytes


def test_force_refuses_to_delete_its_own_input(tmp_path: Path) -> None:
    raw = _raw_dir(tmp_path)
    assert main(["--raw", str(raw), "--out", str(tmp_path), "--force"]) == 2
    assert raw.exists()
