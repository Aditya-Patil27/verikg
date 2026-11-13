"""BioRED ingest — BioC XML -> documents, passages, reference relations, splits.

BioRED (Luo et al. 2022, NCBI) is 600 PubMed abstracts annotated with entity
mentions and document-level relations, distributed as a public-domain US
Government Work. Source: https://ftp.ncbi.nlm.nih.gov/pub/lu/BioRED/BIORED.zip

Format choice. The zip ships the same annotations three ways (BioC XML, BioC
JSON, PubTator). BioC XML is parsed here: it is the canonical BioC encoding, the
stdlib reads it, and each passage carries its own ``offset`` into the document,
which is what lets the offset layout be *checked* rather than assumed.

Text layout. Every BioRED document is a title passage at offset 0 and an
abstract passage at ``len(title) + 1``. Joining them with ``"\\n"`` therefore
makes BioRED's own annotation offsets valid against ``Document.text`` with no
arithmetic at all. Any document that breaks that layout raises — a silent
re-offset is exactly how every downstream span becomes wrong without an error.
Trailing whitespace is stripped (19 abstracts end in a space) because
``Base`` strips it on validation anyway; stripping it here keeps
``Passage.end == len(Document.text)`` true by construction.

Passages. ONE passage per abstract (``whole_abstract.v1``). BioRED relations
are document-level — the two entities are often in different sentences — so a
sentence segmenter would cut relations in half and turn true facts into
"unsupported" ones.

Reference relations. BioRED's relation labels go to ``reference_relations.jsonl``,
NOT the ``gold`` table: gold requires double annotation and a kappa round
(``schemas.Gold``) and these labels have neither from us. They are still ground
truth for ADR-007 purposes: **no pipeline component may read
reference_relations.jsonl; only eval may.** This module writes it and never
reads it back.

Entities. ``entities.jsonl`` lists EVERY annotated entity of a passage, whether
or not a relation uses it. It is the input of the entities-given extractor
(ADR-027). Listing only the entities that take part in a relation would tell the
extractor which ones matter; that file would be ground truth. This one is not
conditioned on the relations at all.

Splits. BioRED's own train/dev/test, by ``doc_id``. ``smoke`` is drawn from
train only, deterministically (lowest PMIDs first), so fast-loop iteration can
never touch dev or test.

    uv run python -m verikg.ingest.biored --raw data/raw/biored --out data/biored
"""

from __future__ import annotations

import argparse
import shutil
import sys
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

import orjson
from pydantic import Field

from verikg.common.jsonl import write_rows
from verikg.common.schemas import Base, DocId, Document, Passage, PassageId

__all__ = [
    "LICENSE",
    "SEGMENTER_ID",
    "SMOKE_SIZE",
    "Article",
    "Mention",
    "PassageEntities",
    "RawRelation",
    "ReferenceEntity",
    "ReferenceRelation",
    "build_splits",
    "doc_id_for",
    "ingest",
    "main",
    "parse_bioc",
    "passage_id_for",
    "summarize",
    "to_document",
    "to_passage",
    "to_passage_entities",
    "to_reference_relations",
]

SOURCE_URL = "https://ftp.ncbi.nlm.nih.gov/pub/lu/BioRED/BIORED.zip"
LICENSE = "Public domain (US Government Work); cite Luo et al. 2022 BioRED"
SEGMENTER_ID = "whole_abstract.v1"
SMOKE_SIZE = 50

Split = Literal["train", "dev", "test"]
SPLITS: tuple[Split, ...] = ("train", "dev", "test")
#: Split -> file name inside the ``BioRED/`` folder of BIORED.zip.
SPLIT_FILES: dict[Split, str] = {"train": "Train.BioC.XML", "dev": "Dev.BioC.XML", "test": "Test.BioC.XML"}
ZIP_NAME = "BIORED.zip"

DOCUMENTS_FILE = "documents.jsonl"
PASSAGES_FILE = "passages.jsonl"
REFERENCE_FILE = "reference_relations.jsonl"
SPLITS_FILE = "splits.json"
ENTITIES_FILE = "entities.jsonl"
OUTPUT_FILES = (DOCUMENTS_FILE, PASSAGES_FILE, REFERENCE_FILE, SPLITS_FILE, ENTITIES_FILE)
#: BioRED writes "-" (or nothing) for a mention it could not link to a concept.
_NO_CONCEPT = frozenset({"", "-"})

#: The only passage layout accepted. See the module docstring, "Text layout".
_PASSAGE_TYPES = ["title", "abstract"]
_SEPARATOR = "\n"


# --------------------------------------------------------------------------- #
# Parsed form — plain frozen dataclasses, no I/O
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Mention:
    """One entity annotation. ``ids`` is a tuple: BioRED joins co-referent IDs with commas."""

    ids: tuple[str, ...]
    type: str
    surface: str
    start: int
    end: int


@dataclass(frozen=True)
class RawRelation:
    """One BioRED relation, as the source states it. Entity IDs are concept IDs, not mention IDs."""

    entity1: str
    entity2: str
    relation_type: str
    novelty: Literal["Novel", "No"]


@dataclass(frozen=True)
class Article:
    """One parsed BioRED abstract.

    ``mentions`` holds only mentions whose offsets reproduce their surface in
    ``text``; the rest are in ``dropped_mentions`` so the loss is countable
    rather than silent. Relation entity *types* are resolved over both.
    """

    pmid: str
    title: str
    text: str
    mentions: tuple[Mention, ...]
    dropped_mentions: tuple[Mention, ...]
    relations: tuple[RawRelation, ...]

    @property
    def abstract(self) -> str:
        return self.text[len(self.title) + len(_SEPARATOR) :]


# --------------------------------------------------------------------------- #
# Reference relations — eval-only (ADR-007)
# --------------------------------------------------------------------------- #
class ReferenceEntity(Base):
    """One side of a reference relation: the concept ID(s), its type, and its surfaces in the passage."""

    ids: list[str] = Field(min_length=1)
    type: str
    mentions: list[str] = Field(description="Distinct surface forms, in text order.")


class ReferenceRelation(Base):
    """A BioRED relation label for one passage.

    Eval-only. Per ADR-007 no pipeline component may read
    ``reference_relations.jsonl``; only ``eval`` may. Not a ``Gold`` row: there
    is no double annotation or kappa round behind it, and annotators are known
    to miss true relations — absence here is not evidence of falsehood.
    """

    doc_id: DocId
    passage_id: PassageId
    relation_type: str
    novelty: Literal["Novel", "No"]
    entity1: ReferenceEntity
    entity2: ReferenceEntity
    source: Literal["biored"] = "biored"


class PassageEntities(Base):
    """Every annotated entity of one passage (ADR-027). An extractor INPUT, not ground truth.

    One entry per concept ID, in order of first mention. Built from the mention
    annotations alone: ``to_passage_entities`` never looks at ``Article.relations``,
    so the list says nothing about which entities are related.
    """

    passage_id: PassageId
    doc_id: DocId
    entities: list[ReferenceEntity]
    source: Literal["biored"] = "biored"


# --------------------------------------------------------------------------- #
# Parsing
# --------------------------------------------------------------------------- #
def _infons(el: ET.Element) -> dict[str, str]:
    return {i.get("key", ""): (i.text or "") for i in el.iterfind("infon")}


def _child_text(el: ET.Element, tag: str, *, where: str) -> str:
    child = el.find(tag)
    if child is None:
        raise ValueError(f"{where}: missing <{tag}>")
    return child.text or ""


def _parse_document(doc: ET.Element) -> Article:
    pmid = _child_text(doc, "id", where="<document>")
    if not pmid.isdigit():
        raise ValueError(f"document id {pmid!r} is not a PMID")
    where = f"PMID {pmid}"

    passages = doc.findall("passage")
    types = [_infons(p).get("type") for p in passages]
    if types != _PASSAGE_TYPES:
        raise ValueError(f"{where}: expected passages {_PASSAGE_TYPES}, got {types}")

    text = ""
    annotations: list[ET.Element] = []
    for passage in passages:
        expected = len(text) + len(_SEPARATOR) if text else 0
        offset = int(_child_text(passage, "offset", where=where))
        if offset != expected:
            # Not re-offsetting on purpose: that would move every annotation too.
            raise ValueError(f"{where}: passage offset {offset}, layout requires {expected}")
        text = f"{text}{_SEPARATOR if text else ''}{_child_text(passage, 'text', where=where)}"
        annotations.extend(passage.iterfind("annotation"))

    text = text.rstrip()
    title = _child_text(passages[0], "text", where=where)
    if not text or text != text.lstrip() or title != title.strip():
        raise ValueError(f"{where}: leading or title whitespace would shift every offset")

    kept: list[Mention] = []
    dropped: list[Mention] = []
    for ann in annotations:
        infons = _infons(ann)
        locations = ann.findall("location")
        if len(locations) != 1:
            raise ValueError(
                f"{where}: annotation {ann.get('id')} has {len(locations)} locations; expected 1"
            )
        start = int(locations[0].get("offset", "-1"))
        end = start + int(locations[0].get("length", "0"))
        mention = Mention(
            ids=tuple(i.strip() for i in infons.get("identifier", "").split(",")),
            type=infons.get("type", ""),
            surface=_child_text(ann, "text", where=where),
            start=start,
            end=end,
        )
        (kept if 0 <= start < end and text[start:end] == mention.surface else dropped).append(mention)

    relations: list[RawRelation] = []
    for rel in doc.iterfind("relation"):
        infons = _infons(rel)
        novel = infons.get("novel")
        if novel not in ("Novel", "No"):
            raise ValueError(f"{where}: relation {rel.get('id')} has novelty {novel!r}")
        novelty: Literal["Novel", "No"] = "Novel" if novel == "Novel" else "No"
        relations.append(
            RawRelation(
                entity1=infons.get("entity1", ""),
                entity2=infons.get("entity2", ""),
                relation_type=infons.get("type", ""),
                novelty=novelty,
            )
        )

    return Article(
        pmid=pmid,
        title=title,
        text=text,
        mentions=tuple(kept),
        dropped_mentions=tuple(dropped),
        relations=tuple(relations),
    )


def parse_bioc(data: bytes) -> list[Article]:
    """Parse one BioC XML collection. Pure: bytes in, articles out, source order kept.

    ``xml.etree`` does not fetch the external ``BioC.dtd`` the file references,
    and the input is a pinned NCBI download, so the stdlib parser is adequate.
    """
    root = ET.fromstring(data)
    return [_parse_document(doc) for doc in root.iterfind("document")]


# --------------------------------------------------------------------------- #
# Rows
# --------------------------------------------------------------------------- #
def doc_id_for(pmid: str) -> str:
    return f"doc:pubmed:{pmid}"


def passage_id_for(pmid: str) -> str:
    """The single whole-abstract passage of a document is always index 0."""
    return f"psg:pubmed:{pmid}:0"


def to_document(article: Article, *, split: Split, retrieved_at: datetime) -> Document:
    """``retrieved_at`` is injected: a row stamped with a hidden clock read cannot be reproduced."""
    return Document(
        doc_id=doc_id_for(article.pmid),
        source="pubmed",
        external_id=article.pmid,
        text=article.text,
        retrieved_at=retrieved_at,
        license=LICENSE,
        meta={"title": article.title, "biored_split": split},
    )


def to_passage(article: Article) -> Passage:
    return Passage(
        passage_id=passage_id_for(article.pmid),
        doc_id=doc_id_for(article.pmid),
        start=0,
        end=len(article.text),
        text=article.text,
        segmenter_id=SEGMENTER_ID,
    )


def _entity(article: Article, concept_id: str) -> tuple[ReferenceEntity, bool]:
    """Resolve a relation's concept ID to its type and surfaces.

    A relation names a concept ID; that ID may be one member of a comma-joined
    annotation identifier. Returns ``(entity, type_was_ambiguous)`` — BioRED
    assigns one type per concept in practice, but if it ever does not, the types
    are joined with ``|`` rather than one being picked arbitrarily.
    """
    every = [m for m in (*article.mentions, *article.dropped_mentions) if concept_id in m.ids]
    if not every:
        raise ValueError(f"PMID {article.pmid}: relation entity {concept_id!r} has no annotation")
    types = sorted({m.type for m in every})
    kept = sorted((m for m in article.mentions if concept_id in m.ids), key=lambda m: m.start)
    surfaces = list(dict.fromkeys(m.surface for m in kept))
    return ReferenceEntity(ids=[concept_id], type="|".join(types), mentions=surfaces), len(types) > 1


def to_reference_relations(article: Article) -> list[ReferenceRelation]:
    rows: list[ReferenceRelation] = []
    for rel in article.relations:
        e1, _ = _entity(article, rel.entity1)
        e2, _ = _entity(article, rel.entity2)
        rows.append(
            ReferenceRelation(
                doc_id=doc_id_for(article.pmid),
                passage_id=passage_id_for(article.pmid),
                relation_type=rel.relation_type,
                novelty=rel.novelty,
                entity1=e1,
                entity2=e2,
            )
        )
    return rows


def to_passage_entities(article: Article) -> PassageEntities:
    """All linked entities of ``article``, by concept ID, in order of first mention.

    Reads ``article.mentions`` only. Mentions BioRED could not link to a concept
    (identifier ``-``) are left out: they have no ID to group surfaces under.
    """
    ordered = sorted(article.mentions, key=lambda m: m.start)
    concept_ids = dict.fromkeys(cid for m in ordered for cid in m.ids if cid not in _NO_CONCEPT)
    return PassageEntities(
        passage_id=passage_id_for(article.pmid),
        doc_id=doc_id_for(article.pmid),
        entities=[_entity(article, cid)[0] for cid in concept_ids],
    )


# --------------------------------------------------------------------------- #
# Splits
# --------------------------------------------------------------------------- #
def build_splits(
    pmids_by_split: Mapping[Split, Sequence[str]], *, smoke_size: int = SMOKE_SIZE
) -> dict[str, object]:
    """BioRED's own train/dev/test plus a deterministic ``smoke`` subset of train.

    Split by document: a PMID in two splits (or twice in one) raises, because
    that is the leakage bug §3.3 warns about, not a data quirk to dedupe.
    ``smoke`` is the ``smoke_size`` lowest PMIDs *numerically* — PMIDs are
    integers, and a string sort would put 10000000 before 9000000.
    """
    if set(pmids_by_split) != set(SPLITS):
        raise ValueError(f"expected splits {list(SPLITS)}, got {sorted(pmids_by_split)}")
    seen: dict[str, Split] = {}
    for split in SPLITS:
        for pmid in pmids_by_split[split]:
            if pmid in seen:
                raise ValueError(f"PMID {pmid} appears in both {seen[pmid]} and {split}")
            seen[pmid] = split

    ordered = {split: sorted(pmids_by_split[split], key=int) for split in SPLITS}
    if len(ordered["train"]) < smoke_size:
        raise ValueError(f"train has {len(ordered['train'])} documents; smoke needs {smoke_size}")
    smoke = ordered["train"][:smoke_size]
    return {
        "source": "biored",
        "smoke_rule": (
            f"first {smoke_size} train documents by ascending numeric PMID; one passage each; "
            "never drawn from dev or test"
        ),
        "smoke": [passage_id_for(p) for p in smoke],
        **{split: [passage_id_for(p) for p in ordered[split]] for split in SPLITS},
    }


# --------------------------------------------------------------------------- #
# Summary
# --------------------------------------------------------------------------- #
def summarize(articles_by_split: Mapping[Split, Sequence[Article]]) -> dict[str, object]:
    """Counts worth reporting (and worth diffing between two ingests)."""
    everything = [a for split in SPLITS for a in articles_by_split[split]]
    relation_types: Counter[str] = Counter(r.relation_type for a in everything for r in a.relations)
    novelty: Counter[str] = Counter(r.novelty for a in everything for r in a.relations)
    entity_types: Counter[str] = Counter(m.type for a in everything for m in a.mentions)
    ambiguous = sum(
        _entity(a, cid)[1] for a in everything for r in a.relations for cid in (r.entity1, r.entity2)
    )
    lengths = [len(a.text) for a in everything]
    return {
        "documents": {split: len(articles_by_split[split]) for split in SPLITS},
        "relations": {split: sum(len(a.relations) for a in articles_by_split[split]) for split in SPLITS},
        "mentions_kept": sum(len(a.mentions) for a in everything),
        "mentions_offset_mismatch": sum(len(a.dropped_mentions) for a in everything),
        "relation_entities_with_ambiguous_type": ambiguous,
        "relation_types": dict(relation_types.most_common()),
        "novelty": dict(novelty.most_common()),
        "mention_types": dict(entity_types.most_common()),
        "avg_passage_chars": round(sum(lengths) / len(lengths), 1) if lengths else 0.0,
    }


# --------------------------------------------------------------------------- #
# I/O
# --------------------------------------------------------------------------- #
def _write_new_jsonl(path: Path, rows: Iterable[Base]) -> int:
    """Same contract as ``jsonl.write_rows`` for a non-table model: new file only, LF endings."""
    written = 0
    with path.open("x", encoding="utf-8", newline="\n") as fh:
        for row in rows:
            fh.write(orjson.dumps(row.model_dump(mode="json")).decode("utf-8"))
            fh.write("\n")
            written += 1
    return written


def load_raw(raw: Path) -> dict[Split, bytes]:
    """Read the three BioC XML files, from ``BIORED.zip`` if present, else an extracted ``BioRED/``."""
    archive = raw / ZIP_NAME
    if archive.is_file():
        with zipfile.ZipFile(archive) as zf:
            return {split: zf.read(f"BioRED/{name}") for split, name in SPLIT_FILES.items()}
    return {split: (raw / "BioRED" / name).read_bytes() for split, name in SPLIT_FILES.items()}


def ingest(
    raw_by_split: Mapping[Split, bytes],
    out: Path,
    *,
    retrieved_at: datetime,
    smoke_size: int = SMOKE_SIZE,
) -> dict[str, object]:
    """Parse, check, and write all four outputs. Returns ``summarize`` output.

    Every existing output is checked BEFORE anything is written, so a refusal
    never leaves a half-written out dir behind. Everything is built in memory
    first (600 abstracts, a few MB) so a parse error likewise writes nothing.
    """
    clashes = [name for name in OUTPUT_FILES if (out / name).exists()]
    if clashes:
        raise FileExistsError(f"{out} already has {', '.join(clashes)}; pass --force to rebuild it")

    articles = {split: parse_bioc(raw_by_split[split]) for split in SPLITS}
    splits = build_splits({s: [a.pmid for a in articles[s]] for s in SPLITS}, smoke_size=smoke_size)
    documents = [to_document(a, split=s, retrieved_at=retrieved_at) for s in SPLITS for a in articles[s]]
    passages = [to_passage(a) for s in SPLITS for a in articles[s]]
    references = [r for s in SPLITS for a in articles[s] for r in to_reference_relations(a)]
    entities = [to_passage_entities(a) for s in SPLITS for a in articles[s]]

    out.mkdir(parents=True, exist_ok=True)
    write_rows(out / DOCUMENTS_FILE, documents, table="documents")
    write_rows(out / PASSAGES_FILE, passages, table="passages")
    _write_new_jsonl(out / REFERENCE_FILE, references)
    _write_new_jsonl(out / ENTITIES_FILE, entities)
    with (out / SPLITS_FILE).open("x", encoding="utf-8", newline="\n") as fh:
        fh.write(orjson.dumps(splits, option=orjson.OPT_INDENT_2).decode("utf-8"))
        fh.write("\n")
    return summarize(articles)


def write_entities(raw_by_split: Mapping[Split, bytes], out: Path) -> int:
    """Write only ``entities.jsonl`` into an existing ingest folder. Returns the row count.

    For a folder ingested before ADR-027: the other four files stay byte-identical,
    so runs that used them are still reproducible. Refuses to overwrite.
    """
    path = out / ENTITIES_FILE
    if path.exists():
        raise FileExistsError(f"{path} already exists")
    return _write_new_jsonl(
        path, (to_passage_entities(a) for s in SPLITS for a in parse_bioc(raw_by_split[s]))
    )


def _default_retrieved_at(raw: Path) -> datetime:
    """The download time (the zip's mtime), so a rebuild from one download is byte-identical."""
    archive = raw / ZIP_NAME
    if archive.is_file():
        return datetime.fromtimestamp(archive.stat().st_mtime, tz=UTC).replace(microsecond=0)
    return datetime.now(tz=UTC).replace(microsecond=0)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m verikg.ingest.biored",
        description=(
            f"Ingest BioRED ({SOURCE_URL}) into documents.jsonl, passages.jsonl, "
            "reference_relations.jsonl (eval-only, ADR-007), entities.jsonl (ADR-027) and splits.json."
        ),
    )
    parser.add_argument(
        "--raw", type=Path, required=True, help="Folder holding BIORED.zip (or extracted BioRED/)."
    )
    parser.add_argument("--out", type=Path, required=True, help="Output folder, e.g. data/biored.")
    parser.add_argument(
        "--retrieved-at",
        type=datetime.fromisoformat,
        default=None,
        help="ISO timestamp for Document.retrieved_at. Default: BIORED.zip modification time (UTC).",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="DELETE the whole --out folder first, then rebuild. Without it, existing outputs are refused.",
    )
    parser.add_argument(
        "--entities-only",
        action="store_true",
        help="Write only entities.jsonl into an existing --out folder; leave the other files untouched.",
    )
    args = parser.parse_args(argv)
    raw: Path = args.raw
    out: Path = args.out

    if args.entities_only:
        try:
            written = write_entities(load_raw(raw), out)
        except (FileExistsError, FileNotFoundError, KeyError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        print(f"wrote {written} rows to {out / ENTITIES_FILE}")
        return 0

    if args.force and out.exists():
        if raw.resolve().is_relative_to(out.resolve()):
            print(f"refusing --force: {raw} is inside {out} and would be deleted", file=sys.stderr)
            return 2
        shutil.rmtree(out)

    retrieved_at: datetime = args.retrieved_at or _default_retrieved_at(raw)
    if retrieved_at.tzinfo is None:
        retrieved_at = retrieved_at.replace(tzinfo=UTC)
    try:
        stats = ingest(load_raw(raw), out, retrieved_at=retrieved_at)
    except (FileExistsError, FileNotFoundError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(orjson.dumps(stats, option=orjson.OPT_INDENT_2).decode("utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
