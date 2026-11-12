"""Dashboard API (FR-10) and the eval-side gold export it reads."""

from __future__ import annotations

import ast
import hashlib
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import orjson
import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

from verikg.api.app import create_app
from verikg.api.live import LiveChecker
from verikg.common.jsonl import write_rows
from verikg.common.schemas import Candidate, Passage, Term
from verikg.eval.review import review_run, write_review
from verikg.ingest.biored import ReferenceEntity, ReferenceRelation
from verikg.pipeline import REPO_ROOT

DEV_RUN = "run_2026_09_14_abcdef"
TEST_RUN = "run_2026_09_15_123456"
PSG_A, PSG_B, PSG_T = "psg:pubmed:1:0", "psg:pubmed:2:0", "psg:pubmed:9:0"
TEXT = "Aspirin relieved headache in most patients."


def _hex(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def cand(run_id: str, passage: str, subject: str, obj: str, index: int, **extra: Any) -> Candidate:
    return Candidate(
        cand_id=f"cand:{_hex(f'{run_id}{passage}{index}')}",
        passage_id=passage,
        run_id=run_id,
        config_hash="cfg:abcdef123456",
        attempt_index=extra.pop("attempt", 0),
        subject=Term(surface=subject, type="Drug"),
        predicate=Term(surface=extra.pop("predicate", "treats")),
        object=Term(surface=obj, type="Disease"),
        span_start=0,
        span_end=len(TEXT),
        span_text=TEXT,
        span_match_score=1.0,
        model_id="stub-model",
        prompt_id=f"extract.v2#sha256:{_hex('prompt')}",
        raw_response_ref=f"cache:sha256:{_hex(str(index))}",
        created_at=datetime(2026, 9, 14, tzinfo=UTC),
        **extra,
    )


def relation(passage: str, a: str, b: str) -> ReferenceRelation:
    return ReferenceRelation(
        doc_id="doc:pubmed:1",
        passage_id=passage,
        relation_type="Negative_Correlation",
        novelty="Novel",
        entity1=ReferenceEntity(ids=[f"C:{a}"], type="ChemicalEntity", mentions=[a]),
        entity2=ReferenceEntity(ids=[f"D:{b}"], type="DiseaseOrPhenotypicFeature", mentions=[b]),
    )


def make_run(
    runs: Path, run_id: str, split: str, cands: list[Candidate], chains: list[dict[str, Any]]
) -> Path:
    run = runs / run_id
    run.mkdir(parents=True)
    config = {
        "run_id": run_id,
        "config_hash": "cfg:abcdef123456",
        "created_at": "2026-09-14T00:00:00+00:00",
        "config": {
            "run": {"seed": 7, "split": split},
            "llm": {"model_id": "stub-model", "provider": "stub"},
            "extract": {"prompt": "prompts/extract.v2.md"},
            "detect": {"enabled": True, "backend": "nli_zeroshot", "threshold": 0.5},
            "verify": {"enabled": True, "backend": "shacl"},
            "retry": {"enabled": True, "arm": "targeted", "budget": 3},
        },
    }
    (run / "config.json").write_bytes(orjson.dumps(config))
    write_rows(run / "candidates.jsonl", cands, table="candidates")
    (run / "trajectories.jsonl").write_bytes(b"".join(orjson.dumps(c) + b"\n" for c in chains))
    verdicts = [
        {
            "verdict_id": f"vdt:{i}",
            "cand_id": c.cand_id,
            "verifier_id": "verify.shacl.v1",
            "decision": "fail" if any(ch["root_cand_id"] == c.cand_id for ch in chains) else "pass",
            "score": 1.0,
            "reason_code": None,
            "detail": None,
            "ts": "2026-09-14T00:00:00Z",
        }
        for i, c in enumerate(cands)
    ]
    (run / "verdicts.jsonl").write_bytes(b"".join(orjson.dumps(v) + b"\n" for v in verdicts))
    return run


@pytest.fixture
def env(tmp_path: Path) -> tuple[Path, Path]:
    data, runs = tmp_path / "data", tmp_path / "runs"
    data.mkdir()
    passages = [
        Passage(passage_id=p, doc_id="doc:pubmed:1", start=0, end=len(TEXT), text=TEXT, segmenter_id="whole")
        for p in (PSG_A, PSG_B, PSG_T)
    ]
    write_rows(data / "passages.jsonl", passages, table="passages")
    (data / "splits.json").write_bytes(orjson.dumps({"smoke": [PSG_A, PSG_B], "test": [PSG_T]}))
    refs = [
        relation(PSG_A, "aspirin", "headache"),
        relation(PSG_B, "ibuprofen", "fever"),
        relation(PSG_T, "x", "y"),
    ]
    (data / "reference_relations.jsonl").write_bytes(
        b"".join(orjson.dumps(r.model_dump(mode="json")) + b"\n" for r in refs)
    )
    good = cand(DEV_RUN, PSG_A, "Aspirin", "headache", 0)
    wrong = cand(DEV_RUN, PSG_A, "aspirin", "nausea", 1)
    chain = {
        "chain_id": "chain:1",
        "passage_id": PSG_A,
        "root_cand_id": wrong.cand_id,
        "root_reason": "RANGE_VIOLATION",
        "accepted_cand_id": None,
        "termination": "budget_exhausted",
        "steps": [],
    }
    make_run(runs, DEV_RUN, "smoke", [good, wrong], [chain])
    make_run(runs, TEST_RUN, "test", [cand(TEST_RUN, PSG_T, "x", "y", 0)], [])
    return runs, data


def client(env: tuple[Path, Path], **kwargs: Any) -> TestClient:
    runs, data = env
    return TestClient(create_app(runs_root=runs, data_root=data, static_dir=None, **kwargs))


# --------------------------------------------------------------------------- #
# eval side: the gold export
# --------------------------------------------------------------------------- #
def test_review_flags_each_triple_and_each_relation(env: tuple[Path, Path]) -> None:
    runs, data = env
    review = review_run(runs / DEV_RUN, data)
    flags = sorted(f["exact"] for f in review["candidates"].values())
    assert flags == [False, True]
    assert review["scored_set"] == "kept"
    assert [r["found"] for r in review["relations"][PSG_A]] == [True]
    # A split passage with no candidates still carries its gold, as in score_run.
    assert [r["found"] for r in review["relations"][PSG_B]] == [False]


def test_review_refuses_a_held_out_split(env: tuple[Path, Path]) -> None:
    runs, data = env
    with pytest.raises(ValueError, match="ADR-007"):
        review_run(runs / TEST_RUN, data)


# --------------------------------------------------------------------------- #
# API
# --------------------------------------------------------------------------- #
def test_runs_are_listed_with_their_split(env: tuple[Path, Path]) -> None:
    rows = {r["run_id"]: r for r in client(env).get("/api/runs").json()}
    assert rows[DEV_RUN]["held_out"] is False
    assert rows[TEST_RUN]["held_out"] is True
    assert rows[DEV_RUN]["detect"]["threshold"] == 0.5


def test_passage_view_joins_verdicts_kept_and_gold(env: tuple[Path, Path]) -> None:
    runs, data = env
    write_review(runs / DEV_RUN, review_run(runs / DEV_RUN, data))
    body = client(env).get(f"/api/runs/{DEV_RUN}/passages/{PSG_A}").json()
    assert body["passage"]["text"] == TEXT
    by_object = {c["object"]["surface"]: c for c in body["candidates"]}
    assert by_object["headache"]["kept"] is True
    assert by_object["headache"]["gold"]["exact"] is True
    assert by_object["nausea"]["kept"] is False  # a failed root with no accepted retry
    assert by_object["nausea"]["verdicts"][0]["stage"] == "verify"
    assert body["gold"]["available"] is True
    assert len(body["chains"]) == 1


def test_test_split_gold_is_never_served_even_if_a_file_appears(env: tuple[Path, Path]) -> None:
    runs, _ = env
    planted = {"candidates": {"x": {"exact": True}}, "relations": {PSG_T: [{"found": True}]}}
    (runs / TEST_RUN / "review_gold.json").write_bytes(orjson.dumps(planted))
    api = client(env)
    body = api.get(f"/api/runs/{TEST_RUN}/passages/{PSG_T}").json()
    assert body["gold"] == {"available": False, "why_not": body["gold"]["why_not"], "relations": []}
    assert "ADR-007" in body["gold"]["why_not"]
    assert all(c["gold"] is None for c in body["candidates"])
    assert api.get(f"/api/runs/{TEST_RUN}/passages").json()["gold_available"] is False
    assert api.get(f"/api/runs/{TEST_RUN}/graph").json()["gold_available"] is False


def test_graph_holds_only_the_runs_output(env: tuple[Path, Path]) -> None:
    body = client(env).get(f"/api/runs/{DEV_RUN}/graph").json()
    assert [(e["source"], e["target"]) for e in body["edges"]] == [("aspirin", "headache")]
    assert {n["id"] for n in body["nodes"]} == {"aspirin", "headache"}


@pytest.mark.parametrize(
    "path",
    [
        "/api/runs/run_2026_09_99_zzzzzz",
        "/api/runs/..%2F..%2Fetc",
        f"/api/runs/{DEV_RUN}/passages/psg:nope",
        f"/api/compare?a={DEV_RUN}&b=run_2026_01_01_000000",
    ],
)
def test_unknown_or_malformed_ids_are_404(env: tuple[Path, Path], path: str) -> None:
    assert client(env).get(path).status_code == 404


def test_compare_lists_config_differences(env: tuple[Path, Path]) -> None:
    body = client(env).get(f"/api/compare?a={DEV_RUN}&b={TEST_RUN}").json()
    assert {"key": "run.split", "a": "smoke", "b": "test"} in body["config_diff"]
    assert body["comparable"] is False


def test_reason_glossary_documents_all_eight_codes(env: tuple[Path, Path]) -> None:
    codes = client(env).get("/api/reasons").json()
    assert len(codes) == 8
    assert all(c["meaning"] and c["emitter"] in {"detect", "verify", "extract"} for c in codes)


def test_check_runs_the_verifier_without_a_detector_checkpoint(
    env: tuple[Path, Path], tmp_path: Path
) -> None:
    checker = LiveChecker(
        checkpoint=tmp_path / "absent",
        threshold=0.9,
        constraints=REPO_ROOT / "configs" / "constraints" / "biored.v1.yaml",
    )
    api = client(env, checker=checker)
    body = api.post(
        "/api/check",
        json={
            "premise": TEXT,
            "subject": "headache",
            "subject_type": "Disease",
            "predicate": "treats",
            "object": "aspirin",
            "object_type": "Drug",
        },
    ).json()
    assert body["detector_available"] is False
    assert "detector-model" in body["detector_unavailable_reason"]
    assert body["decision"] == "fail"
    assert body["first_failure"]["reason_code"] == "DOMAIN_VIOLATION"
    assert body["hypothesis"] == "headache treats aspirin."


def test_check_validates_its_input(env: tuple[Path, Path]) -> None:
    bad = {"premise": "x", "subject": "a", "predicate": "drop table;", "object": "b"}
    assert client(env).post("/api/check", json=bad).status_code == 422


def test_api_never_names_the_reference_file() -> None:
    """ADR-007: the API reads gold only through eval's review_gold.json."""
    for path in (REPO_ROOT / "src" / "verikg" / "api").glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        docstrings = {
            id(node.body[0].value)
            for node in ast.walk(tree)
            if isinstance(node, ast.Module | ast.FunctionDef | ast.ClassDef)
            and node.body
            and isinstance(node.body[0], ast.Expr)
        }
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
                assert "reference_relations" not in node.value, path.name
            if isinstance(node, ast.Name | ast.alias):
                assert "REFERENCE_FILE" not in ast.unparse(node), path.name


def test_schema_lists_each_relation_with_its_domain_and_range(env: tuple[Path, Path], tmp_path: Path) -> None:
    checker = LiveChecker(
        checkpoint=tmp_path / "absent",
        threshold=None,
        constraints=REPO_ROOT / "configs" / "constraints" / "biored.v1.yaml",
    )
    body = client(env, checker=checker).get("/api/schema").json()
    treats = next(r for r in body["relations"] if r["predicate"] == "treats")
    assert treats["range"] == ["Disease"]
    assert "Drug" in treats["domain"]
    assert len(body["relations"]) == 10
