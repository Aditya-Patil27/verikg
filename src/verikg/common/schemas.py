"""Canonical data schemas — the six append-only JSONL tables (Master Guide §3.5).

These models are the **single source of truth**. The JSON Schema files under
``docs/schemas/`` are generated from them by ``scripts/emit_schemas.py``; CI
fails if they drift. Change a field here, run ``make schemas``, commit both.

Tables are append-only. Nothing is ever updated in place — a corrected value is
a new row with a later ``created_at``. This is what makes a run reproducible and
what lets the evaluation harness replay any historical state.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from verikg.common.reasons import ReasonCode

# Identifier conventions. Prefixed so a bare ID in a log line is self-describing,
# and so a passage_id can never be silently passed where a doc_id is expected.
DocId = Annotated[str, Field(pattern=r"^doc:[A-Za-z0-9_.:-]+$", examples=["doc:pubmed:12345678"])]
PassageId = Annotated[str, Field(pattern=r"^psg:[A-Za-z0-9_.:-]+$", examples=["psg:9f8e7d6c"])]
CandId = Annotated[str, Field(pattern=r"^cand:[a-f0-9]{64}$")]
VerdictId = Annotated[str, Field(pattern=r"^vdt:[A-Za-z0-9_.:-]+$")]
EdgeId = Annotated[str, Field(pattern=r"^edge:[a-f0-9]{64}$")]
GoldId = Annotated[str, Field(pattern=r"^gold:[A-Za-z0-9_.:-]+$")]
RunId = Annotated[str, Field(pattern=r"^run_\d{4}_\d{2}_\d{2}_[a-f0-9]{6}$")]
ConfigHash = Annotated[str, Field(pattern=r"^cfg:[a-f0-9]{6,}$")]
CacheRef = Annotated[str, Field(pattern=r"^cache:sha256:[a-f0-9]{64}$")]


class Base(BaseModel):
    """Strict by default: an unexpected key is a bug, not a passthrough."""

    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)


# --------------------------------------------------------------------------- #
# documents.jsonl
# --------------------------------------------------------------------------- #
class Document(Base):
    """A source document as retrieved. ``text`` is never edited after ingest."""

    doc_id: DocId
    source: Literal["pubmed", "wikidata", "dbpedia", "multihal", "other"]
    external_id: str = Field(description="Source-native ID, e.g. a PMID or QID.")
    text: str
    retrieved_at: datetime
    license: str = Field(description="SPDX ID or a source-specific licence string.")
    meta: dict[str, object] = Field(
        default_factory=dict,
        description="Source-specific fields (journal, year, title...). Never load-bearing.",
    )


# --------------------------------------------------------------------------- #
# passages.jsonl
# --------------------------------------------------------------------------- #
class Passage(Base):
    """A segment of a document, with offsets into ``Document.text``.

    ``text`` MUST equal ``document.text[start:end]``. Enforced by a golden test —
    if this invariant breaks, every span offset downstream is silently wrong.
    """

    passage_id: PassageId
    doc_id: DocId
    start: int = Field(ge=0)
    end: int = Field(gt=0)
    text: str
    segmenter_id: str = Field(description="Versioned segmenter, e.g. 'sent.spacy.v1'.")


# --------------------------------------------------------------------------- #
# candidates.jsonl
# --------------------------------------------------------------------------- #
class Term(Base):
    """One position of a triple: the surface form, plus its optional grounding.

    ``uri`` is None before entity linking. A candidate with an unlinked subject
    is still a valid candidate — linking failure is a verdict, not a parse error.
    """

    surface: str
    uri: str | None = Field(default=None, examples=["UMLS:C0004057", "wd:Q18216"])
    type: str | None = Field(default=None, examples=["Drug", "Disease"])


class Candidate(Base):
    """A triple proposed by the extraction agent for one passage (FR-2).

    One row per *attempt*: a retry produces a new Candidate with
    ``attempt_index + 1``, never a mutation of the original. The attempt chain is
    what the retry-yield analysis in Phase P4 is computed from.
    """

    cand_id: CandId = Field(description="sha256 over (passage_id, triple, run_id, attempt_index).")
    passage_id: PassageId
    run_id: RunId
    config_hash: ConfigHash
    attempt_index: int = Field(ge=0, le=3, description="0 = first extraction. Budget is 3 (ADR-006).")
    subject: Term
    predicate: Term
    object: Term
    span_start: int = Field(ge=0, description="Offset into the PASSAGE, not the document.")
    span_end: int = Field(gt=0)
    span_text: str = Field(description="Verbatim evidence. Mandatory — ADR-002.")
    span_match_score: float = Field(ge=0.0, le=1.0, description="Fuzzy match of span_text to passage.")
    model_id: str = Field(description="Pinned model version. Never a floating alias.")
    prompt_id: str = Field(pattern=r"^[\w.]+#sha256:[a-f0-9]{64}$", examples=["extract.v1#sha256:ab12..."])
    raw_response_ref: CacheRef = Field(description="Content-addressed raw LLM response (ADR-009).")
    retry_of: CandId | None = Field(default=None, description="Set when attempt_index > 0.")
    triggering_reason: ReasonCode | None = Field(
        default=None, description="The reason code this attempt was conditioned on. None at attempt 0."
    )
    created_at: datetime


# --------------------------------------------------------------------------- #
# verdicts.jsonl
# --------------------------------------------------------------------------- #
class Verdict(Base):
    """One verifier's judgement on one candidate (FR-4, FR-5).

    A candidate accumulates multiple verdicts — one per verifier. The retry
    controller reads them all; it does not re-derive them.
    """

    verdict_id: VerdictId
    cand_id: CandId
    verifier_id: str = Field(
        description="Versioned component, e.g. 'detect.deberta.v2' or 'verify.shacl.v1'.",
    )
    decision: Literal["pass", "fail", "abstain"]
    score: float | None = Field(default=None, ge=0.0, le=1.0, description="Calibrated where available.")
    reason_code: ReasonCode | None = Field(default=None, description="Required when decision == 'fail'.")
    detail: str | None = Field(
        default=None,
        description="Plain-language constraint violated. This text is fed to the retry prompt.",
    )
    ts: datetime


# --------------------------------------------------------------------------- #
# graph_edges.jsonl
# --------------------------------------------------------------------------- #
class Provenance(Base):
    """Where a committed edge came from. An edge with empty provenance is a bug."""

    cand_id: CandId
    passage_id: PassageId
    doc_id: DocId
    span_text: str
    attempt_index: int = Field(ge=0)


class GraphEdge(Base):
    """A triple that passed every gate and was committed to the graph (FR-7).

    Fully URI-grounded by construction: an edge with an unlinked term cannot be
    committed. Deduplication merges provenance rather than dropping it.
    """

    edge_id: EdgeId = Field(description="sha256 over the canonicalized (s, p, o) URIs.")
    subject_uri: str
    predicate_uri: str
    object_uri: str
    confidence: float = Field(ge=0.0, le=1.0)
    provenance: list[Provenance] = Field(min_length=1)


# --------------------------------------------------------------------------- #
# gold.jsonl
# --------------------------------------------------------------------------- #
class GoldTriple(Base):
    """Surface + URI form of the annotated triple, independent of any run."""

    subject: Term
    predicate: Term
    object: Term


class Gold(Base):
    """A human-adjudicated ground-truth label (Master Guide §3.4).

    ``grounded`` and ``correct`` are deliberately separate axes — text-side vs
    KG-side. Collapsing them into one label destroys the distinction the paper's
    core measurement rests on (§7.2). Never do it, not even "just for a table".

    NOTE: this table is ground truth. Per ADR-007 no pipeline component may read
    it; only ``eval`` may. The leakage lint in CI enforces the import boundary.
    """

    gold_id: GoldId
    passage_id: PassageId
    triple: GoldTriple
    grounded: Literal["yes", "no", "partial"] = Field(description="Entailed by the cited span?")
    correct: Literal["yes", "no", "unknown"] = Field(description="True per the ground-truth KG?")
    annotators: list[str] = Field(min_length=2, description="Double annotation is mandatory.")
    kappa_round: int = Field(ge=1, description="Which agreement round produced this label.")
    adjudicated_by: str | None = Field(default=None, description="Set only where annotators disagreed.")


#: Table name -> model. Consumed by ``scripts/emit_schemas.py`` and the JSONL
#: reader/writer helpers. Adding a table means adding a row here.
TABLES: dict[str, type[Base]] = {
    "documents": Document,
    "passages": Passage,
    "candidates": Candidate,
    "verdicts": Verdict,
    "graph_edges": GraphEdge,
    "gold": Gold,
}
