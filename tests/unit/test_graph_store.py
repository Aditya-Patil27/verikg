"""Unit tests for graph/networkx_store.py (FR-7.1-7.4).

Tests: first commit, deduplication (provenance merge, not overwrite),
commit with non-passing verdict raises, commit with unlinked term raises,
edge_count, export_jsonl, export_ntriples.

No gold imports, no ground truth (ADR-007).
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest

from verikg.common.schemas import Candidate, GraphEdge, Provenance, Term, Verdict
from verikg.graph.networkx_store import NetworkXStore, _compute_edge_id
from verikg.graph.store import UnlinkedTermError

_RUN_ID = "run_2026_09_11_ab1234"
_CFG = "cfg:deadbeef"


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


def _make_candidate(
    cand_id_suffix: str = "aa",
    subj_uri: str | None = "UMLS:C0004057",
    pred_uri: str | None = None,
    pred_surface: str = "treats",
    obj_uri: str | None = "UMLS:C0011849",
) -> Candidate:
    import hashlib

    cand_id = "cand:" + hashlib.sha256(f"psg:test:001{cand_id_suffix}".encode()).hexdigest()
    return Candidate(
        cand_id=cand_id,
        passage_id="psg:test:001",
        run_id=_RUN_ID,
        config_hash=_CFG,
        attempt_index=0,
        subject=Term(surface="aspirin", uri=subj_uri, type="Drug"),
        predicate=Term(surface=pred_surface, uri=pred_uri, type=None),
        object=Term(surface="diabetes", uri=obj_uri, type="Disease"),
        span_start=0,
        span_end=20,
        span_text="aspirin treats diabetes",
        span_match_score=0.95,
        model_id="test-model-v1",
        prompt_id=f"test.v1#sha256:{'a' * 64}",
        raw_response_ref=f"cache:sha256:{'b' * 64}",
        retry_of=None,
        triggering_reason=None,
        created_at=datetime.now(tz=UTC),
    )


def _make_pass_verdict(cand_id: str, score: float = 0.9) -> Verdict:
    import hashlib

    ts = datetime.now(tz=UTC)
    verdict_id = "vdt:" + hashlib.sha256(f"{cand_id}pass".encode()).hexdigest()[:32]
    return Verdict(
        verdict_id=verdict_id,
        cand_id=cand_id,
        verifier_id="verify.shacl.v1",
        decision="pass",
        score=score,
        reason_code=None,
        detail=None,
        ts=ts,
    )


def _make_fail_verdict(cand_id: str) -> Verdict:
    import hashlib

    from verikg.common.reasons import ReasonCode

    ts = datetime.now(tz=UTC)
    verdict_id = "vdt:" + hashlib.sha256(f"{cand_id}fail".encode()).hexdigest()[:32]
    return Verdict(
        verdict_id=verdict_id,
        cand_id=cand_id,
        verifier_id="verify.shacl.v1",
        decision="fail",
        score=None,
        reason_code=ReasonCode.DOMAIN_VIOLATION,
        detail="test failure",
        ts=ts,
    )


@pytest.fixture()
def store() -> NetworkXStore:
    return NetworkXStore()


# ---------------------------------------------------------------------------
# edge_id computation
# ---------------------------------------------------------------------------


def test_edge_id_matches_pattern() -> None:
    eid = _compute_edge_id("UMLS:C0004057", "treats", "UMLS:C0011849")
    assert re.match(r"^edge:[a-f0-9]{64}$", eid)


def test_edge_id_is_deterministic() -> None:
    e1 = _compute_edge_id("UMLS:C0004057", "treats", "UMLS:C0011849")
    e2 = _compute_edge_id("UMLS:C0004057", "treats", "UMLS:C0011849")
    assert e1 == e2


def test_edge_id_differs_for_different_triples() -> None:
    e1 = _compute_edge_id("UMLS:C0004057", "treats", "UMLS:C0011849")
    e2 = _compute_edge_id("UMLS:C0004057", "treats", "UMLS:C0020740")
    assert e1 != e2


# ---------------------------------------------------------------------------
# First commit
# ---------------------------------------------------------------------------


def test_first_commit_returns_graph_edge(store: NetworkXStore) -> None:
    cand = _make_candidate("01")
    verdict = _make_pass_verdict(cand.cand_id)
    edge = store.commit(cand, verdict)
    assert isinstance(edge, GraphEdge)


def test_first_commit_edge_id_pattern(store: NetworkXStore) -> None:
    cand = _make_candidate("02")
    verdict = _make_pass_verdict(cand.cand_id)
    edge = store.commit(cand, verdict)
    assert re.match(r"^edge:[a-f0-9]{64}$", edge.edge_id)


def test_first_commit_edge_uris(store: NetworkXStore) -> None:
    cand = _make_candidate("03")
    verdict = _make_pass_verdict(cand.cand_id)
    edge = store.commit(cand, verdict)
    assert edge.subject_uri == "UMLS:C0004057"
    assert edge.predicate_uri == "treats"
    assert edge.object_uri == "UMLS:C0011849"


def test_first_commit_confidence_from_verdict(store: NetworkXStore) -> None:
    cand = _make_candidate("04")
    verdict = _make_pass_verdict(cand.cand_id, score=0.87)
    edge = store.commit(cand, verdict)
    assert edge.confidence == pytest.approx(0.87)


def test_first_commit_provenance_length_one(store: NetworkXStore) -> None:
    cand = _make_candidate("05")
    verdict = _make_pass_verdict(cand.cand_id)
    edge = store.commit(cand, verdict)
    assert len(edge.provenance) == 1


def test_first_commit_provenance_fields(store: NetworkXStore) -> None:
    cand = _make_candidate("06")
    verdict = _make_pass_verdict(cand.cand_id)
    edge = store.commit(cand, verdict)
    prov = edge.provenance[0]
    assert isinstance(prov, Provenance)
    assert prov.cand_id == cand.cand_id
    assert prov.passage_id == cand.passage_id
    assert prov.span_text == cand.span_text
    assert prov.attempt_index == 0


def test_edge_count_increments(store: NetworkXStore) -> None:
    assert store.edge_count() == 0
    cand = _make_candidate("07")
    store.commit(cand, _make_pass_verdict(cand.cand_id))
    assert store.edge_count() == 1


# ---------------------------------------------------------------------------
# Deduplication — FR-7.2
# ---------------------------------------------------------------------------


def test_dedup_same_triple_merges_provenance(store: NetworkXStore) -> None:
    """Same (s, p, o) URIs → provenance merged, NOT overwritten."""
    cand1 = _make_candidate("08a")
    cand2 = _make_candidate("08b")  # different cand_id, same URIs
    v1 = _make_pass_verdict(cand1.cand_id, score=0.9)
    v2 = _make_pass_verdict(cand2.cand_id, score=0.8)

    store.commit(cand1, v1)
    edge = store.commit(cand2, v2)

    assert len(edge.provenance) == 2
    cand_ids = {p.cand_id for p in edge.provenance}
    assert cand1.cand_id in cand_ids
    assert cand2.cand_id in cand_ids


def test_dedup_does_not_overwrite_confidence(store: NetworkXStore) -> None:
    """First-writer's confidence is kept (append-only semantics)."""
    cand1 = _make_candidate("09a")
    cand2 = _make_candidate("09b")
    store.commit(cand1, _make_pass_verdict(cand1.cand_id, score=0.9))
    edge = store.commit(cand2, _make_pass_verdict(cand2.cand_id, score=0.1))
    assert edge.confidence == pytest.approx(0.9)


def test_dedup_does_not_increase_edge_count(store: NetworkXStore) -> None:
    cand1 = _make_candidate("10a")
    cand2 = _make_candidate("10b")
    store.commit(cand1, _make_pass_verdict(cand1.cand_id))
    store.commit(cand2, _make_pass_verdict(cand2.cand_id))
    assert store.edge_count() == 1  # one unique (s, p, o)


def test_different_objects_produce_distinct_edges(store: NetworkXStore) -> None:
    cand1 = _make_candidate("11a", obj_uri="UMLS:C0011849")
    cand2 = _make_candidate("11b", obj_uri="UMLS:C0020538")
    e1 = store.commit(cand1, _make_pass_verdict(cand1.cand_id))
    e2 = store.commit(cand2, _make_pass_verdict(cand2.cand_id))
    assert e1.edge_id != e2.edge_id
    assert store.edge_count() == 2


# ---------------------------------------------------------------------------
# Error cases
# ---------------------------------------------------------------------------


def test_commit_non_passing_verdict_raises(store: NetworkXStore) -> None:
    cand = _make_candidate("12")
    verdict = _make_fail_verdict(cand.cand_id)
    with pytest.raises(ValueError, match="non-passing verdict"):
        store.commit(cand, verdict)


def test_commit_with_none_subject_uri_raises(store: NetworkXStore) -> None:
    cand = _make_candidate("13", subj_uri=None)
    verdict = _make_pass_verdict(cand.cand_id)
    with pytest.raises(UnlinkedTermError):
        store.commit(cand, verdict)


def test_commit_with_none_object_uri_raises(store: NetworkXStore) -> None:
    cand = _make_candidate("14", obj_uri=None)
    verdict = _make_pass_verdict(cand.cand_id)
    with pytest.raises(UnlinkedTermError):
        store.commit(cand, verdict)


# ---------------------------------------------------------------------------
# get_edge
# ---------------------------------------------------------------------------


def test_get_edge_returns_correct_edge(store: NetworkXStore) -> None:
    cand = _make_candidate("15")
    verdict = _make_pass_verdict(cand.cand_id)
    committed = store.commit(cand, verdict)
    retrieved = store.get_edge(committed.edge_id)
    assert retrieved is not None
    assert retrieved.edge_id == committed.edge_id


def test_get_edge_returns_none_for_unknown_id(store: NetworkXStore) -> None:
    assert store.get_edge("edge:" + "0" * 64) is None


# ---------------------------------------------------------------------------
# export_jsonl — FR-7.1
# ---------------------------------------------------------------------------


def test_export_jsonl_writes_valid_graph_edges(store: NetworkXStore, tmp_path: Path) -> None:
    cand = _make_candidate("16")
    store.commit(cand, _make_pass_verdict(cand.cand_id))
    out = tmp_path / "edges.jsonl"
    count = store.export_jsonl(out)
    assert count == 1
    assert out.exists()
    lines = out.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    parsed = GraphEdge.model_validate(json.loads(lines[0]))
    assert parsed.edge_id.startswith("edge:")


def test_export_jsonl_count_matches_edge_count(store: NetworkXStore, tmp_path: Path) -> None:
    for suffix in ("17a", "17b"):
        cand = _make_candidate(suffix, obj_uri=f"UMLS:C{suffix}")
        store.commit(cand, _make_pass_verdict(cand.cand_id))
    out = tmp_path / "edges2.jsonl"
    count = store.export_jsonl(out)
    assert count == store.edge_count()


# ---------------------------------------------------------------------------
# export_ntriples — FR-7.4
# ---------------------------------------------------------------------------


def test_export_ntriples_produces_valid_lines(store: NetworkXStore, tmp_path: Path) -> None:
    cand = _make_candidate("18")
    store.commit(cand, _make_pass_verdict(cand.cand_id))
    out = tmp_path / "edges.nt"
    count = store.export_ntriples(out)
    assert count == 1
    lines = out.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    # N-Triple pattern: <s> <p> <o> .
    assert re.match(r"^<[^>]+> <[^>]+> <[^>]+> \.$", lines[0])


def test_export_ntriples_ends_with_dot(store: NetworkXStore, tmp_path: Path) -> None:
    cand = _make_candidate("19")
    store.commit(cand, _make_pass_verdict(cand.cand_id))
    out = tmp_path / "edges2.nt"
    store.export_ntriples(out)
    for line in out.read_text(encoding="utf-8").strip().splitlines():
        assert line.endswith(" .")
