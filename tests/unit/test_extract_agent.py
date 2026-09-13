"""Extraction agent and B0 runner, against the offline stub provider. No network."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest

from verikg.common.cache import ResponseCache
from verikg.common.cost import CostMeter
from verikg.common.jsonl import read_rows
from verikg.common.llm import CachedLLMClient
from verikg.common.llm_types import LLMRequest
from verikg.common.providers.stub import StubProvider
from verikg.common.run import RunDir
from verikg.common.schemas import Candidate, Passage
from verikg.extract.agent import EXTRACTION_SCHEMA, ExtractionAgent, ExtractorConfig
from verikg.extract.prompt import load_prompt
from verikg.extract.runner import run_extraction

REPO = Path(__file__).resolve().parents[2]
NOW = datetime(2026, 9, 13, 10, 0, 0, tzinfo=UTC)
RUN_ID = "run_2026_09_13_abc123"
CFG_HASH = "cfg:0123456789ab"

TEXT = (
    "Aspirin is commonly used to relieve headache. "
    "Long-term aspirin use was associated with gastrointestinal bleeding."
)
PASSAGE = Passage(
    passage_id="psg:0001", doc_id="doc:pubmed:1", start=0, end=len(TEXT), text=TEXT, segmenter_id="test.v1"
)


def triple(subject: str, predicate: str, obj: str, span: str) -> dict[str, object]:
    return {
        "subject": {"surface": subject, "type": "Drug"},
        "predicate": {"surface": predicate},
        "object": {"surface": obj, "type": "Disease"},
        "span_text": span,
    }


GOOD = triple("Aspirin", "treats", "headache", "Aspirin is commonly used to relieve headache.")
INVENTED = triple("Aspirin", "cures", "migraine", "Aspirin cures migraine in every patient.")


def make_agent(response_text: str, tmp_path: Path, meter: CostMeter | None = None) -> ExtractionAgent:
    provider = StubProvider(responder=lambda _req: response_text)
    client = CachedLLMClient(provider, cache=ResponseCache(tmp_path / "cache"), meter=meter)
    prompt = load_prompt(REPO / "prompts" / "extract.v1.md")
    return ExtractionAgent(client, prompt, ExtractorConfig(provider="stub", model_id="stub-1.0"))


def extract(agent: ExtractionAgent):  # type: ignore[no-untyped-def]
    return agent.extract(PASSAGE, run_id=RUN_ID, config_hash=CFG_HASH, now=NOW)


def test_request_is_forced_json_with_the_passage_inside(tmp_path: Path) -> None:
    req = make_agent("{}", tmp_path).build_request(PASSAGE)
    assert isinstance(req, LLMRequest)
    assert req.response_format == EXTRACTION_SCHEMA
    assert TEXT in req.prompt_text
    assert "{{" not in req.prompt_text


def test_grounded_triple_becomes_a_valid_candidate(tmp_path: Path) -> None:
    result = extract(make_agent(json.dumps({"triples": [GOOD]}), tmp_path))
    assert not result.malformed
    (cand,) = result.candidates
    assert TEXT[cand.span_start : cand.span_end] == cand.span_text
    assert cand.span_match_score == 1.0
    assert cand.attempt_index == 0 and cand.retry_of is None and cand.triggering_reason is None
    assert re.fullmatch(r"extract\.v1#sha256:[a-f0-9]{64}", cand.prompt_id)
    assert cand.raw_response_ref == result.response.cache_ref
    Candidate.model_validate(cand.model_dump())  # round-trips the table schema


def test_invented_evidence_is_dropped_and_counted(tmp_path: Path) -> None:
    result = extract(make_agent(json.dumps({"triples": [GOOD, INVENTED]}), tmp_path))
    assert len(result.candidates) == 1
    assert result.n_proposed == 2
    assert result.unresolved_spans == ("Aspirin cures migraine in every patient.",)


def test_duplicates_and_invalid_items_are_counted_not_kept(tmp_path: Path) -> None:
    bad = {"subject": {"surface": ""}, "predicate": {"surface": "treats"}, "object": {"surface": "x"}}
    result = extract(make_agent(json.dumps({"triples": [GOOD, GOOD, bad]}), tmp_path))
    assert len(result.candidates) == 1
    assert (result.n_duplicate, result.n_invalid) == (1, 1)


@pytest.mark.parametrize("text", ["not json", "[1, 2]", '{"answer": []}', '{"triples": "none"}'])
def test_malformed_response_is_flagged_not_repaired(text: str, tmp_path: Path) -> None:
    result = extract(make_agent(text, tmp_path))
    assert result.malformed
    assert result.candidates == ()


def test_code_fenced_json_is_accepted(tmp_path: Path) -> None:
    fenced = "```json\n" + json.dumps({"triples": [GOOD]}) + "\n```"
    assert len(extract(make_agent(fenced, tmp_path)).candidates) == 1


def test_empty_answer_is_valid_and_not_malformed(tmp_path: Path) -> None:
    result = extract(make_agent('{"triples": []}', tmp_path))
    assert not result.malformed
    assert result.candidates == () and result.n_proposed == 0


def test_b0_runner_writes_candidates_and_results(tmp_path: Path) -> None:
    meter = CostMeter()
    agent = make_agent(json.dumps({"triples": [GOOD, INVENTED]}), tmp_path, meter)
    cfg = {"system": "B0", "llm": {"provider": "stub", "model_id": "stub-1.0"}}
    run = RunDir.create(cfg, runs_root=tmp_path / "runs", now=NOW)

    other = Passage(
        passage_id="psg:0002",
        doc_id="doc:pubmed:1",
        start=0,
        end=len(TEXT),
        text=TEXT,
        segmenter_id="test.v1",
    )
    results = run_extraction([PASSAGE, other], agent, run, now=lambda: NOW, meter=meter)

    rows = list(read_rows(run.table_path("candidates"), table="candidates"))
    assert len(rows) == 2
    assert results["n_passages"] == 2
    assert results["unresolved_span_rate"] == 0.5
    # Same prompt text for both passages -> the second call is a cache hit.
    assert results["n_cache_hits"] == 1
    assert run.is_complete()
    assert json.loads(run.results_path.read_text())["cost"] is not None

    with pytest.raises(FileExistsError):
        run_extraction([PASSAGE], agent, run, now=lambda: NOW)
