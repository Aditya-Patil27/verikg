"""Unit tests for FastAPI REST endpoints (FR-9, FR-10).

Tests: health check, review queue, adjudication submission,
knowledge graph elements & provenance, constraint verifier playground,
and pipeline status.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from verikg.api.main import app


@pytest.fixture()
def client() -> TestClient:
    return TestClient(app)


def test_health_check(client: TestClient) -> None:
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok", "service": "verikg-api", "version": "0.1.0"}


def test_review_queue(client: TestClient) -> None:
    res = client.get("/api/review/queue")
    assert res.status_code == 200
    items = res.json()
    assert isinstance(items, list)
    if items:
        first = items[0]
        assert "cand_id" in first
        assert "passage_id" in first
        assert "subject" in first
        assert "predicate" in first
        assert "object" in first
        assert "span_text" in first


def test_review_submit(client: TestClient) -> None:
    payload = {
        "passage_id": "psg:test:001",
        "subject_surface": "Metformin",
        "subject_uri": "UMLS:C0025598",
        "subject_type": "Drug",
        "predicate_surface": "treats",
        "predicate_uri": "treats",
        "object_surface": "Type 2 Diabetes",
        "object_uri": "UMLS:C0011860",
        "object_type": "Disease",
        "grounded": "yes",
        "correct": "yes",
        "reviewer_id": "test_reviewer",
        "review_duration_seconds": 12.5,
        "kappa_round": 1,
        "notes": "Clear entailment",
    }
    res = client.post("/api/review/submit", json=payload)
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "success"
    assert data["gold_id"].startswith("gold:")


def test_graph_elements(client: TestClient) -> None:
    res = client.get("/api/graph/elements")
    assert res.status_code == 200
    data = res.json()
    assert "nodes" in data
    assert "edges" in data
    assert isinstance(data["nodes"], list)
    assert isinstance(data["edges"], list)


def test_verify_playground_pass(client: TestClient) -> None:
    payload = {
        "schema_name": "umls",
        "subject_surface": "Aspirin",
        "subject_type": "Drug",
        "predicate_surface": "treats",
        "object_surface": "Headache",
        "object_type": "Disease",
    }
    res = client.post("/api/verify/test", json=payload)
    assert res.status_code == 200
    data = res.json()
    assert data["decision"] == "pass"
    assert data["reason_code"] is None


def test_verify_playground_domain_violation(client: TestClient) -> None:
    # Disease cannot treat Drug
    payload = {
        "schema_name": "umls",
        "subject_surface": "Headache",
        "subject_type": "Disease",
        "predicate_surface": "treats",
        "object_surface": "Aspirin",
        "object_type": "Drug",
    }
    res = client.post("/api/verify/test", json=payload)
    assert res.status_code == 200
    data = res.json()
    assert data["decision"] == "fail"
    assert data["reason_code"] == "DOMAIN_VIOLATION"


def test_pipeline_status(client: TestClient) -> None:
    res = client.get("/api/pipeline/status")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "ready"
    assert "tables" in data
