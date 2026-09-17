"""GraphStore abstract base class — ADR-003 swappable interface.

FR-7: Persist, dedupe, canonicalize. The graph/ component MUST NOT make quality
decisions — it only stores what verify/ already passed. Every ``commit()`` call
assumes the caller has already validated the candidate.

ADR-003 decision: networkx now, Neo4j later behind this interface. Swapping
implementations must require zero changes to the callers.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

from verikg.common.schemas import Candidate, GraphEdge, Verdict


class GraphStore(ABC):
    """Abstract graph persistence layer (ADR-003).

    One instance represents one graph store for one run. Thread-safety is
    implementation-specific; document it in the concrete class.
    """

    @abstractmethod
    def commit(self, candidate: Candidate, verdict: Verdict) -> GraphEdge:
        """Persist a passing triple to the graph.

        The ``candidate`` carries all provenance fields (doc_id, passage_id,
        span_text, attempt_index). The ``verdict`` carries confidence (score).

        On deduplication: if the canonicalized (s, p, o) triple already exists,
        provenance MUST be merged (appended), never overwritten (FR-7.2).

        Raises:
            UnlinkedTermError: if subject or object URI is not set after
                canonicalization. An unlinked term can be stored with a
                ``urn:verikg:unlinked:`` sentinel URI (FR-7.3), but the
                caller (pipeline.py) must have done that substitution before
                calling commit — commit itself does not canonicalize.
            ValueError: if verdict.decision != 'pass'.
        """

    @abstractmethod
    def get_edge(self, edge_id: str) -> GraphEdge | None:
        """Retrieve a committed edge by its edge_id, or None if not found."""

    @abstractmethod
    def edge_count(self) -> int:
        """Return the number of unique edges currently in the store."""

    @abstractmethod
    def export_jsonl(self, path: Path) -> int:
        """Write all edges to ``path`` as JSONL. Returns the edge count written."""

    @abstractmethod
    def export_ntriples(self, path: Path) -> int:
        """Write all edges to ``path`` as N-Triples (FR-7.4). Returns triple count."""


class UnlinkedTermError(ValueError):
    """Raised when commit() receives a candidate with an unresolved term URI.

    The graph layer requires full URI grounding (FR-7.3). Callers must run
    canonicalize.py before calling commit(); this exception signals a missing
    step, not a data-quality judgement.
    """
