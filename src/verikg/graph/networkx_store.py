"""NetworkX-backed graph store — concrete implementation for ADR-003.

Uses an in-memory ``networkx.MultiDiGraph`` as the store. A ``_EdgeData``
dataclass accumulates provenance (mutable internally); ``GraphEdge`` objects
(immutable Pydantic rows) are produced only at export time or on ``commit()``
return.

Deduplication (FR-7.2): identical (s, p, o) URIs → same ``edge_id``.  On a
duplicate commit, provenance is APPENDED, not overwritten. First-writer's
``confidence`` is kept (consistent with append-only semantics).

Thread-safety: not re-entrant. Use one instance per run/thread.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

import networkx as nx  # type: ignore[import-untyped]

from verikg.common.schemas import Candidate, GraphEdge, Provenance, Verdict
from verikg.graph.store import GraphStore, UnlinkedTermError

_UNLINKED_PREFIX = "urn:verikg:unlinked:"


@dataclass
class _EdgeData:
    """Mutable internal representation. Frozen ``GraphEdge`` built on demand."""

    edge_id: str
    subject_uri: str
    predicate_uri: str
    object_uri: str
    confidence: float  # first-write wins
    provenance: list[Provenance] = field(default_factory=list)

    def to_graph_edge(self) -> GraphEdge:
        return GraphEdge(
            edge_id=self.edge_id,
            subject_uri=self.subject_uri,
            predicate_uri=self.predicate_uri,
            object_uri=self.object_uri,
            confidence=self.confidence,
            provenance=list(self.provenance),  # copy — GraphEdge is frozen
        )


def _compute_edge_id(subject_uri: str, predicate_uri: str, object_uri: str) -> str:
    """sha256 over the canonicalised (s, p, o) triple, prefixed with 'edge:'."""
    payload = f"{subject_uri}\x00{predicate_uri}\x00{object_uri}"
    return "edge:" + hashlib.sha256(payload.encode()).hexdigest()


def _to_ntriple_uri(uri: str) -> str:
    """Wrap a URI in angle brackets for N-Triples output.

    Full IRIs must be enclosed in ``<...>``. Unlinked sentinels are URNs and
    are valid IRI references, so they get the same treatment.
    """
    # Escape backslash and angle brackets inside the URI (defensive only — our
    # URIs never contain these, but the spec requires it).
    escaped = uri.replace("\\", "\\\\").replace(">", "\\>")
    return f"<{escaped}>"


class NetworkXStore(GraphStore):
    """In-memory graph store backed by ``networkx.MultiDiGraph`` (ADR-003).

    The graph topology is stored in NetworkX; canonical edge data is stored in
    ``self._edges`` (a dict keyed by edge_id). Both are updated in lockstep.
    """

    def __init__(self) -> None:
        self._graph: nx.MultiDiGraph[str] = nx.MultiDiGraph()
        self._edges: dict[str, _EdgeData] = {}

    # ------------------------------------------------------------------
    # GraphStore interface
    # ------------------------------------------------------------------

    def commit(self, candidate: Candidate, verdict: Verdict) -> GraphEdge:
        """Persist a passing triple. Merges provenance on deduplication.

        Raises:
            ValueError: if ``verdict.decision`` is not ``'pass'``.
            UnlinkedTermError: if subject or object URI is None (caller must
                canonicalize terms before committing).
        """
        if verdict.decision != "pass":
            raise ValueError(
                f"commit() called with non-passing verdict (decision={verdict.decision!r}). "
                "Only passed candidates should be committed to the graph."
            )

        subj_uri = candidate.subject.uri
        obj_uri = candidate.object.uri
        pred_uri = candidate.predicate.uri or candidate.predicate.surface

        if subj_uri is None:
            raise UnlinkedTermError(
                f"Subject '{candidate.subject.surface}' has no URI. "
                "Run canonicalize.TermLinker before calling commit()."
            )
        if obj_uri is None:
            raise UnlinkedTermError(
                f"Object '{candidate.object.surface}' has no URI. "
                "Run canonicalize.TermLinker before calling commit()."
            )

        edge_id = _compute_edge_id(subj_uri, pred_uri, obj_uri)

        prov = Provenance(
            cand_id=candidate.cand_id,
            passage_id=candidate.passage_id,
            doc_id=self._resolve_doc_id(candidate),
            span_text=candidate.span_text,
            attempt_index=candidate.attempt_index,
        )

        if edge_id in self._edges:
            # Deduplication path: merge provenance (FR-7.2).
            self._edges[edge_id].provenance.append(prov)
        else:
            # New edge path.
            confidence = verdict.score if verdict.score is not None else 0.0
            data = _EdgeData(
                edge_id=edge_id,
                subject_uri=subj_uri,
                predicate_uri=pred_uri,
                object_uri=obj_uri,
                confidence=confidence,
                provenance=[prov],
            )
            self._edges[edge_id] = data
            self._graph.add_edge(
                subj_uri,
                obj_uri,
                key=edge_id,
                predicate=pred_uri,
                edge_id=edge_id,
            )

        return self._edges[edge_id].to_graph_edge()

    def get_edge(self, edge_id: str) -> GraphEdge | None:
        data = self._edges.get(edge_id)
        return data.to_graph_edge() if data is not None else None

    def edge_count(self) -> int:
        return len(self._edges)

    def export_jsonl(self, path: Path) -> int:
        """Write all committed edges to ``path`` as JSONL (FR-7.1)."""
        path.parent.mkdir(parents=True, exist_ok=True)
        count = 0
        with path.open("w", encoding="utf-8") as fh:
            for data in self._edges.values():
                fh.write(json.dumps(data.to_graph_edge().model_dump(mode="json")) + "\n")
                count += 1
        return count

    def export_ntriples(self, path: Path) -> int:
        """Write all edges to ``path`` as N-Triples (FR-7.4 [S]).

        Each edge becomes one N-Triple: ``<s> <p> <o> .``
        """
        path.parent.mkdir(parents=True, exist_ok=True)
        count = 0
        with path.open("w", encoding="utf-8") as fh:
            for data in self._edges.values():
                s = _to_ntriple_uri(data.subject_uri)
                p = _to_ntriple_uri(data.predicate_uri)
                o = _to_ntriple_uri(data.object_uri)
                fh.write(f"{s} {p} {o} .\n")
                count += 1
        return count

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _resolve_doc_id(candidate: Candidate) -> str:
        """Derive doc_id from passage_id by convention (psg:X → doc:X prefix)."""
        # passage_id pattern: ^psg:[A-Za-z0-9_.:-]+$
        # We cannot look up the Document table here (no I/O, no gold imports).
        # The caller is expected to provide a candidate whose passage context
        # is known. If not available, we return a deterministic placeholder.
        pid = candidate.passage_id  # e.g. "psg:pubmed:12345678:0"
        if pid.startswith("psg:"):
            # strip the psg: prefix and build a doc: ID from the remainder,
            # dropping any trailing segment index (last colon-separated part).
            parts = pid[4:].rsplit(":", 1)
            doc_stem = parts[0] if len(parts) > 1 else pid[4:]
            return f"doc:{doc_stem}"
        return f"doc:derived:{hashlib.sha256(pid.encode()).hexdigest()[:16]}"
