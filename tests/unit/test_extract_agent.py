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
from verikg.common.llm_types import LLMRequest, LLMResponse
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


class FinishStub(StubProvider):
    """The stub, but its answers end with a chosen ``finish_reason`` (refusal, cut-off)."""

    def __init__(self, text: str, finish_reason: str) -> None:
        super().__init__(responder=lambda _req: text)
        self._finish = finish_reason

    def complete(self, req: LLMRequest) -> LLMResponse:
        return super().complete(req).model_copy(update={"finish_reason": self._finish})


def finish_agent(text: str, finish_reason: str, tmp_path: Path) -> ExtractionAgent:
    client = CachedLLMClient(FinishStub(text, finish_reason), cache=ResponseCache(tmp_path / "cache"))
    prompt = load_prompt(REPO / "prompts" / "extract.v1.md")
    return ExtractionAgent(client, prompt, ExtractorConfig(provider="stub", model_id="stub-1.0"))


def test_refusal_is_recorded_not_malformed_and_survives_the_cache(tmp_path: Path) -> None:
    agent = finish_agent("", "refusal:bio", tmp_path)
    first, again = extract(agent), extract(agent)
    for result in (first, again):
        assert result.refused and not result.malformed and result.candidates == ()
    assert again.response.cached and again.response.finish_reason == "refusal:bio"


def test_cut_off_answer_is_malformed_even_when_it_parses(tmp_path: Path) -> None:
    result = extract(finish_agent(json.dumps({"triples": [GOOD]}), "max_tokens", tmp_path))
    assert result.malformed and not result.refused and result.candidates == ()


def test_b0_runner_counts_refusals_and_keeps_going(tmp_path: Path) -> None:
    run = RunDir.create({"system": "B0"}, runs_root=tmp_path / "runs", now=NOW)
    results = run_extraction([PASSAGE], finish_agent("", "refusal", tmp_path), run, now=lambda: NOW)
    assert results["n_refused"] == 1 and results["refused_rate"] == 1.0
    assert results["malformed_rate"] == 0.0 and results["n_candidates"] == 0


def test_request_is_forced_json_with_the_passage_inside(tmp_path: Path) -> None:
    req = make_agent("{}", tmp_path).build_request(PASSAGE)
    assert isinstance(req, LLMRequest)
    assert req.response_format == EXTRACTION_SCHEMA
    assert TEXT in req.prompt_text
    assert "{{" not in req.prompt_text


def entities_agent(tmp_path: Path, entities: dict[str, str] | None) -> ExtractionAgent:
    client = CachedLLMClient(StubProvider(responder=lambda _req: "{}"), cache=ResponseCache(tmp_path / "c"))
    prompt = load_prompt(REPO / "prompts" / "extract.v3.md")
    return ExtractionAgent(
        client, prompt, ExtractorConfig(provider="stub", model_id="stub-1.0"), entities=entities
    )


def test_entities_given_prompt_shows_the_passages_entity_list(tmp_path: Path) -> None:
    """ADR-027: the list is part of the prompt text, so it is part of the cache key."""
    block = "- ChemicalEntity: Aspirin\n- DiseaseOrPhenotypicFeature: headache"
    req = entities_agent(tmp_path, {PASSAGE.passage_id: block}).build_request(PASSAGE)
    assert req.prompt_text.endswith(f"PASSAGE\n{TEXT}\n\nENTITIES\n{block}\n\nAnswer:")
    assert "{{" not in req.prompt_text


def test_entity_list_and_prompt_must_agree_before_any_call(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="needs an entity list"):
        entities_agent(tmp_path, None)
    client = CachedLLMClient(StubProvider(responder=lambda _req: "{}"), cache=None)
    v2 = load_prompt(REPO / "prompts" / "extract.v2.md")
    with pytest.raises(ValueError, match="no place for"):
        ExtractionAgent(client, v2, ExtractorConfig(provider="stub", model_id="s"), entities={})
    with pytest.raises(KeyError, match="no entity list for passage"):
        entities_agent(tmp_path, {"psg:other": "- x"}).build_request(PASSAGE)


def glean_agent(tmp_path: Path, answers: list[str]) -> ExtractionAgent:
    """An entities-given agent with the second pass on; ``answers`` are returned in call order."""
    queue = iter(answers)
    client = CachedLLMClient(
        StubProvider(responder=lambda _req: next(queue)), cache=ResponseCache(tmp_path / "c")
    )
    return ExtractionAgent(
        client,
        load_prompt(REPO / "prompts" / "extract.v3.md"),
        ExtractorConfig(provider="stub", model_id="stub-1.0"),
        entities={PASSAGE.passage_id: "- ChemicalEntity: Aspirin | aspirin"},
        glean_prompt=load_prompt(REPO / "prompts" / "glean.v1.md"),
    )


def test_glean_request_lists_what_the_first_pass_found(tmp_path: Path) -> None:
    agent = glean_agent(tmp_path, [json.dumps({"triples": [GOOD]})])
    first = extract(agent)
    text = agent.build_glean_request(PASSAGE, first.candidates).prompt_text
    assert text.endswith("ALREADY FOUND\n- Aspirin | treats | headache\n\nAnswer:")
    assert f"PASSAGE\n{TEXT}\n\nENTITIES\n- ChemicalEntity: Aspirin | aspirin\n\nALREADY FOUND" in text
    assert agent.build_glean_request(PASSAGE, ()).prompt_text.endswith("ALREADY FOUND\n(none)\n\nAnswer:")
    assert "{{" not in text


def test_gleaned_rows_are_first_extraction_rows_under_the_glean_prompt_id(tmp_path: Path) -> None:
    bleeding = triple(
        "aspirin",
        "Positive_Correlation",
        "gastrointestinal bleeding",
        "Long-term aspirin use was associated with gastrointestinal bleeding.",
    )
    agent = glean_agent(tmp_path, [json.dumps({"triples": [GOOD]}), json.dumps({"triples": [bleeding]})])
    first = extract(agent)
    second = agent.glean(PASSAGE, first.candidates, run_id=RUN_ID, config_hash=CFG_HASH, now=NOW)
    (cand,) = second.candidates
    assert cand.attempt_index == 0 and cand.retry_of is None
    assert cand.prompt_id == agent.glean_prompt_id
    assert cand.prompt_id.startswith("glean.v1#sha256:")
    assert first.candidates[0].prompt_id.startswith("extract.v3#sha256:")


def test_glean_prompt_must_show_passage_entities_and_found(tmp_path: Path) -> None:
    client = CachedLLMClient(StubProvider(responder=lambda _req: "{}"), cache=None)
    v3 = load_prompt(REPO / "prompts" / "extract.v3.md")
    config = ExtractorConfig(provider="stub", model_id="s")
    with pytest.raises(ValueError, match="must have exactly the placeholders"):
        ExtractionAgent(client, v3, config, entities={}, glean_prompt=v3)  # no {{found}}
    one_pass = ExtractionAgent(client, v3, config, entities={PASSAGE.passage_id: "- x"})
    assert one_pass.glean_prompt_id is None
    with pytest.raises(ValueError, match="no glean prompt"):
        one_pass.build_glean_request(PASSAGE, ())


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
