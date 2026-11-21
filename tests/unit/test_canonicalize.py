"""Unit tests for graph/canonicalize.py (FR-7.3).

Tests: linked terms, lookup-table hits, unlinked sentinel, case-insensitive
matching, from_file, from_seed_and_file construction.
"""

from __future__ import annotations

import json
from pathlib import Path

from verikg.common.schemas import Term
from verikg.graph.canonicalize import UNLINKED_PREFIX, TermLinker

# ---------------------------------------------------------------------------
# Construction
# ---------------------------------------------------------------------------


def test_from_seed_constructs() -> None:
    linker = TermLinker.from_seed()
    assert isinstance(linker, TermLinker)


def test_from_file_constructs(tmp_path: Path) -> None:
    data = {"penicillin": "UMLS:C0030842"}
    p = tmp_path / "lookup.json"
    p.write_text(json.dumps(data), encoding="utf-8")
    linker = TermLinker.from_file(p)
    term = linker.canonicalize(Term(surface="penicillin", uri=None, type=None))
    assert term.uri == "UMLS:C0030842"


def test_from_seed_and_file_merges(tmp_path: Path) -> None:
    data = {"myNewDrug": "UMLS:CXXXXXXX"}
    p = tmp_path / "extra.json"
    p.write_text(json.dumps(data), encoding="utf-8")
    linker = TermLinker.from_seed_and_file(p)
    # seed entry still present
    term = linker.canonicalize(Term(surface="aspirin", uri=None, type=None))
    assert term.uri == "UMLS:C0004057"
    # file entry also present
    term2 = linker.canonicalize(Term(surface="myNewDrug", uri=None, type=None))
    assert term2.uri == "UMLS:CXXXXXXX"


# ---------------------------------------------------------------------------
# Already-linked terms
# ---------------------------------------------------------------------------


def test_already_linked_term_is_returned_unchanged() -> None:
    linker = TermLinker.from_seed()
    term = Term(surface="aspirin", uri="CUSTOM:X001", type="Drug")
    result = linker.canonicalize(term)
    assert result.uri == "CUSTOM:X001"  # not overwritten
    assert result.surface == "aspirin"


# ---------------------------------------------------------------------------
# Lookup-table hits
# ---------------------------------------------------------------------------


def test_known_surface_gets_linked_uri() -> None:
    linker = TermLinker.from_seed()
    term = Term(surface="aspirin", uri=None, type="Drug")
    result = linker.canonicalize(term)
    assert result.uri == "UMLS:C0004057"
    assert result.surface == "aspirin"
    assert result.type == "Drug"


def test_lookup_is_case_insensitive() -> None:
    linker = TermLinker.from_seed()
    for surface in ("ASPIRIN", "Aspirin", "aspirin", "AsPiRiN"):
        term = Term(surface=surface, uri=None, type=None)
        result = linker.canonicalize(term)
        assert result.uri == "UMLS:C0004057", f"Failed for surface={surface!r}"


def test_alias_resolves_to_same_uri() -> None:
    """acetaminophen and paracetamol should both resolve to the same UMLS CUI."""
    linker = TermLinker.from_seed()
    t1 = linker.canonicalize(Term(surface="acetaminophen", uri=None, type=None))
    t2 = linker.canonicalize(Term(surface="paracetamol", uri=None, type=None))
    assert t1.uri == t2.uri


# ---------------------------------------------------------------------------
# Unlinked sentinel
# ---------------------------------------------------------------------------


def test_unknown_surface_gets_unlinked_sentinel() -> None:
    linker = TermLinker.from_seed()
    term = Term(surface="XYZ_UNKNOWN_ENTITY_9999", uri=None, type=None)
    result = linker.canonicalize(term)
    assert result.uri is not None
    assert result.uri.startswith(UNLINKED_PREFIX)


def test_unlinked_sentinel_is_deterministic() -> None:
    """Same surface → same sentinel URI (important for dedup in the graph)."""
    linker = TermLinker.from_seed()
    surface = "SomeObscureEntity"
    r1 = linker.canonicalize(Term(surface=surface, uri=None, type=None))
    r2 = linker.canonicalize(Term(surface=surface, uri=None, type=None))
    assert r1.uri == r2.uri


def test_is_unlinked_true_for_sentinel() -> None:
    linker = TermLinker.from_seed()
    result = linker.canonicalize(Term(surface="totally_unknown_xyz", uri=None, type=None))
    assert linker.is_unlinked(result.uri or "")


def test_is_unlinked_false_for_real_uri() -> None:
    linker = TermLinker.from_seed()
    assert not linker.is_unlinked("UMLS:C0004057")
    assert not linker.is_unlinked("wd:Q142")


def test_unlinked_term_surface_and_type_preserved() -> None:
    linker = TermLinker.from_seed()
    term = Term(surface="unknownThing", uri=None, type="Disease")
    result = linker.canonicalize(term)
    assert result.surface == "unknownThing"
    assert result.type == "Disease"
    assert result.uri is not None and result.uri.startswith(UNLINKED_PREFIX)


# ---------------------------------------------------------------------------
# Type preservation on linked terms
# ---------------------------------------------------------------------------


def test_linked_term_preserves_type() -> None:
    linker = TermLinker.from_seed()
    term = Term(surface="aspirin", uri=None, type="Pharmacologic_Substance")
    result = linker.canonicalize(term)
    assert result.type == "Pharmacologic_Substance"
