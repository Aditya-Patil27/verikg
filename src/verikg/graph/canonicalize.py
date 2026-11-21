"""Entity canonicalization / linking to ontology identifiers (FR-7.3).

Before committing a candidate to the graph store, each Term's URI must be
resolved. This module provides:

  1. A lookup table (surface form → URI) loaded from a JSON artifact.
  2. A fallback sentinel URI (``urn:verikg:unlinked:<hash>``) for terms
     that cannot be linked — they are STORED, not silently dropped (FR-7.3).

The lookup table is intentionally thin until P3.4 (UMLS T-Box ingest) lands.
The structure is the deliverable; population is the P3.4 deliverable.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from verikg.common.schemas import Term

# Sentinel URI prefix. Any consumer that sees this prefix knows the entity
# was not successfully linked to an ontology identifier.
UNLINKED_PREFIX = "urn:verikg:unlinked:"

# ---------------------------------------------------------------------------
# Built-in mini-lookup — a tiny seed set used until the T-Box artifact exists.
# Populated from well-known UMLS concept unique identifiers (CUIs) for the
# most frequent entities in biomedical NLP benchmarks.
# ---------------------------------------------------------------------------
_SEED_LOOKUP: dict[str, str] = {
    # Drug aliases → UMLS CUI
    "aspirin": "UMLS:C0004057",
    "acetylsalicylic acid": "UMLS:C0004057",
    "ibuprofen": "UMLS:C0020740",
    "paracetamol": "UMLS:C0699203",
    "acetaminophen": "UMLS:C0699203",
    "metformin": "UMLS:C0025598",
    "amoxicillin": "UMLS:C0002637",
    "penicillin": "UMLS:C0030842",
    # Disease aliases → UMLS CUI
    "diabetes": "UMLS:C0011849",
    "diabetes mellitus": "UMLS:C0011849",
    "hypertension": "UMLS:C0020538",
    "high blood pressure": "UMLS:C0020538",
    "cancer": "UMLS:C0006826",
    "alzheimer disease": "UMLS:C0002395",
    "alzheimer's disease": "UMLS:C0002395",
    "parkinson disease": "UMLS:C0030567",
    "covid-19": "UMLS:C5203670",
    "sars-cov-2": "UMLS:C5203671",
    # Gene → UMLS / NCBI
    "brca1": "UMLS:C0694638",
    "tp53": "UMLS:C0080054",
    "egfr": "UMLS:C0812241",
    # Wikidata entities → Wikidata QIDs
    "france": "wd:Q142",
    "germany": "wd:Q183",
    "united states": "wd:Q30",
    "london": "wd:Q84",
    "paris": "wd:Q90",
}


class TermLinker:
    """Link surface-form entities to ontology URIs.

    Usage::

        linker = TermLinker.from_seed()
        term = linker.canonicalize(Term(surface="aspirin", uri=None, type="Drug"))
        # term.uri == "UMLS:C0004057"
    """

    def __init__(self, lookup: dict[str, str]) -> None:
        # Normalise keys to lower-case for case-insensitive matching.
        self._lookup: dict[str, str] = {k.lower(): v for k, v in lookup.items()}

    @classmethod
    def from_seed(cls) -> TermLinker:
        """Construct a TermLinker from the built-in seed lookup."""
        return cls(_SEED_LOOKUP)

    @classmethod
    def from_file(cls, path: Path) -> TermLinker:
        """Load a lookup table from a JSON file (``{surface: uri}`` mapping)."""
        raw: dict[str, str] = json.loads(path.read_text(encoding="utf-8"))
        return cls(raw)

    @classmethod
    def from_seed_and_file(cls, path: Path) -> TermLinker:
        """Merge the seed lookup with an additional file-based lookup."""
        raw: dict[str, str] = json.loads(path.read_text(encoding="utf-8"))
        merged = {**_SEED_LOOKUP, **raw}
        return cls(merged)

    def canonicalize(self, term: Term) -> Term:
        """Return a Term with a resolved URI.

        - If ``term.uri`` is already set → return unchanged (already linked).
        - If the surface form is in the lookup table → return with the URI set.
        - Otherwise → return with a ``urn:verikg:unlinked:`` sentinel URI.

        Never raises. Never silently drops a term.
        """
        if term.uri is not None:
            return term  # already linked — do not override

        key = term.surface.lower().strip()
        uri = self._lookup.get(key)
        if uri is not None:
            return Term(surface=term.surface, uri=uri, type=term.type)

        # Unlinked fallback (FR-7.3): store with sentinel, never drop.
        sentinel = UNLINKED_PREFIX + hashlib.sha256(key.encode()).hexdigest()[:16]
        return Term(surface=term.surface, uri=sentinel, type=term.type)

    def is_unlinked(self, uri: str) -> bool:
        """Return True if the URI is an unlinked sentinel."""
        return uri.startswith(UNLINKED_PREFIX)
