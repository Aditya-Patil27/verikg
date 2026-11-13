"""``verikg run`` wiring: compose a real config, run B0 on a temp corpus with the stub."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from verikg.common.jsonl import read_rows, write_rows
from verikg.common.providers.stub import StubProvider
from verikg.common.schemas import Passage
from verikg.pipeline import REPO_ROOT, build_judges, compose_config, load_passages, run_pipeline

NOW = datetime(2026, 9, 13, 12, 0, 0, tzinfo=UTC)
B0 = REPO_ROOT / "configs" / "baselines" / "B0.yaml"
TEXTS = [
    "Metformin reduced HbA1c levels in patients with type 2 diabetes.",
    "Blood samples were collected at baseline.",
]


def make_corpus(root: Path) -> list[str]:
    passages = [
        Passage(
            passage_id=f"psg:pubmed:{i}:0",
            doc_id=f"doc:pubmed:{i}",
            start=0,
            end=len(t),
            text=t,
            segmenter_id="whole_abstract.v1",
        )
        for i, t in enumerate(TEXTS)
    ]
    root.mkdir(parents=True)
    write_rows(root / "passages.jsonl", passages, table="passages")
    ids = [p.passage_id for p in passages]
    (root / "splits.json").write_text(json.dumps({"source": "test", "smoke": ids[::-1], "dev": []}))
    return ids


def responder(req):  # type: ignore[no-untyped-def]
    if "Metformin reduced HbA1c levels in patients" in req.prompt_text.split("PASSAGE", 1)[-1]:
        return json.dumps(
            {
                "triples": [
                    {
                        "subject": {"surface": "Metformin", "type": "Drug"},
                        "predicate": {"surface": "decreases"},
                        "object": {"surface": "HbA1c", "type": "Protein"},
                        "span_text": "Metformin reduced HbA1c levels in patients with type 2 diabetes.",
                    }
                ]
            }
        )
    return '{"triples": []}'


def test_b0_config_composes_with_pinned_model_and_overrides() -> None:
    cfg = compose_config(B0, ["run.split=dev"])
    assert cfg["run"]["split"] == "dev"
    assert cfg["llm"]["model_id"] not in ("???", "", None)
    assert not cfg["retry"]["enabled"]


def test_config_outside_configs_dir_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="configs"):
        compose_config(tmp_path / "x.yaml")


def test_load_passages_follows_split_order(tmp_path: Path) -> None:
    ids = make_corpus(tmp_path / "data")
    assert [p.passage_id for p in load_passages(tmp_path / "data", "smoke")] == ids[::-1]
    with pytest.raises(ValueError, match="known"):
        load_passages(tmp_path / "data", "nope")


def test_run_b0_end_to_end_with_stub(tmp_path: Path) -> None:
    make_corpus(tmp_path / "data")
    cfg = compose_config(B0, ["llm.provider=stub"])
    results = run_pipeline(
        cfg,
        runs_root=tmp_path / "runs",
        data_root=tmp_path / "data",
        now=lambda: NOW,
        provider=StubProvider(responder=responder),
    )
    assert results["n_passages"] == 2
    assert results["n_candidates"] == 1
    assert results["n_passages_empty"] == 1
    run_dir = tmp_path / "runs" / results["run_id"]
    (cand,) = list(read_rows(run_dir / "candidates.jsonl", table="candidates"))
    assert cand.model_id == cfg["llm"]["model_id"]
    assert json.loads((run_dir / "results.json").read_text())["system"] == "B0"


ABLATIONS = REPO_ROOT / "configs" / "ablations"
STUB_JUDGES = ["llm.provider=stub", "detect.backend=stub", "verify.backend=stub"]


def run_in(tmp_path: Path, cfg: dict[str, object], provider: StubProvider) -> dict[str, object]:
    return run_pipeline(
        cfg, runs_root=tmp_path / "runs", data_root=tmp_path / "data", now=lambda: NOW, provider=provider
    )


B0_ENTITIES = REPO_ROOT / "configs" / "baselines" / "B0-entities.yaml"


def test_entities_given_b0_puts_the_entity_file_into_the_prompt(tmp_path: Path) -> None:
    """ADR-027 end to end: config -> entities.jsonl under the data root -> prompt text."""
    ids = make_corpus(tmp_path / "data")
    rows = [
        {
            "passage_id": ids[0],
            "entities": [{"type": "ChemicalEntity", "mentions": ["Metformin", "metformin"]}],
        },
        {"passage_id": ids[1], "entities": []},
    ]
    (tmp_path / "data" / "entities.jsonl").write_text("\n".join(json.dumps(r) for r in rows))
    seen: dict[str, str] = {}

    def record(req):  # type: ignore[no-untyped-def]
        seen[req.prompt_text.split("PASSAGE\n")[-1].split("\n")[0]] = req.prompt_text
        return '{"triples": []}'

    cfg = compose_config(B0_ENTITIES, ["llm.provider=stub"])
    assert cfg["llm"]["max_tokens"] == 8192
    run_in(tmp_path, cfg, StubProvider(responder=record))
    assert seen[TEXTS[0]].endswith("ENTITIES\n- ChemicalEntity: Metformin | metformin\n\nAnswer:")
    assert seen[TEXTS[1]].endswith("ENTITIES\n(none)\n\nAnswer:")


def test_entities_given_run_refuses_a_passage_without_an_entity_row(tmp_path: Path) -> None:
    ids = make_corpus(tmp_path / "data")
    (tmp_path / "data" / "entities.jsonl").write_text(json.dumps({"passage_id": ids[0], "entities": []}))
    cfg = compose_config(B0_ENTITIES, ["llm.provider=stub"])
    with pytest.raises(ValueError, match="no row in"):
        run_in(tmp_path, cfg, StubProvider(responder=responder))


B0_GLEAN = REPO_ROOT / "configs" / "baselines" / "B0-entities-glean.yaml"


def _relation(subject: str, predicate: str, obj: str) -> dict[str, object]:
    return {
        "subject": {"surface": subject, "type": "ChemicalEntity"},
        "predicate": {"surface": predicate},
        "object": {"surface": obj, "type": "DiseaseOrPhenotypicFeature"},
        "span_text": TEXTS[0],
    }


def glean_responder(req):  # type: ignore[no-untyped-def]
    """First pass finds one pair. The second pass repeats it (reversed, relabelled) and adds one."""
    tail = req.prompt_text.split("PASSAGE\n")[-1]
    if not tail.startswith(TEXTS[0]):
        return '{"triples": []}'
    if "ALREADY FOUND" not in tail:
        return json.dumps({"triples": [_relation("Metformin", "Negative_Correlation", "HbA1c")]})
    assert "ALREADY FOUND\n- Metformin | Negative_Correlation | HbA1c\n" in tail
    again = _relation("hba1c", "Association", "Metformin")
    new = _relation("Metformin", "Negative_Correlation", "type 2 diabetes")
    return json.dumps({"triples": [again, new]})


def test_glean_pass_adds_new_pairs_and_drops_repeated_ones(tmp_path: Path) -> None:
    ids = make_corpus(tmp_path / "data")
    rows = [
        {"passage_id": i, "entities": [{"type": "ChemicalEntity", "mentions": ["Metformin"]}]} for i in ids
    ]
    (tmp_path / "data" / "entities.jsonl").write_text("\n".join(json.dumps(r) for r in rows))
    cfg = compose_config(B0_GLEAN, ["llm.provider=stub"])
    results = run_in(tmp_path, cfg, StubProvider(responder=glean_responder))

    assert results["n_candidates"] == 2
    assert results["n_proposed"] == 3
    glean = results["glean"]
    assert glean["prompt_id"].startswith("glean.v1#sha256:")
    assert {k: v for k, v in glean.items() if k != "prompt_id"} == {
        "n_calls": 2,
        "n_refused": 0,
        "n_malformed": 0,
        "n_candidates_added": 1,
        "n_repeated_pairs_dropped": 1,
    }
    run_dir = tmp_path / "runs" / results["run_id"]
    first, added = list(read_rows(run_dir / "candidates.jsonl", table="candidates"))
    assert (first.object.surface, first.prompt_id.split("#")[0]) == ("HbA1c", "extract.v3")
    assert (added.object.surface, added.prompt_id.split("#")[0]) == ("type 2 diabetes", "glean.v1")
    assert added.attempt_index == 0


def test_one_pass_results_have_no_glean_block(tmp_path: Path) -> None:
    make_corpus(tmp_path / "data")
    results = run_in(tmp_path, compose_config(B0, ["llm.provider=stub"]), StubProvider(responder=responder))
    assert "glean" not in results


def test_glean_with_the_checks_on_is_refused_not_skipped(tmp_path: Path) -> None:
    make_corpus(tmp_path / "data")
    cfg = compose_config(ABLATIONS / "A4.yaml", [*STUB_JUDGES, "+extract.glean=prompts/glean.v1.md"])
    with pytest.raises(ValueError, match=r"extract\.glean is only supported"):
        run_in(tmp_path, cfg, StubProvider(responder=responder))
    assert not (tmp_path / "runs").exists()


def test_b0_results_are_research_grade(tmp_path: Path) -> None:
    make_corpus(tmp_path / "data")
    results = run_in(tmp_path, compose_config(B0, ["llm.provider=stub"]), StubProvider(responder=responder))
    assert results["research_grade"] is True
    assert results["judges"] == {"detect": None, "verify": None}


def test_an_unknown_verifier_backend_is_refused_rather_than_stubbed(tmp_path: Path) -> None:
    """Falling back to a stub here would put invented verdicts in a results table."""
    make_corpus(tmp_path / "data")
    cfg = compose_config(
        ABLATIONS / "A4.yaml", ["llm.provider=stub", "detect.backend=stub", "verify.backend=nonexistent"]
    )
    with pytest.raises(NotImplementedError, match=r"verify\.backend"):
        run_in(tmp_path, cfg, StubProvider())
    assert not (tmp_path / "runs").exists()


def test_an_unknown_detector_backend_is_refused_rather_than_stubbed(tmp_path: Path) -> None:
    """Falling back to a stub here would put invented verdicts in a results table."""
    make_corpus(tmp_path / "data")
    cfg = compose_config(
        ABLATIONS / "A4.yaml",
        ["llm.provider=stub", "detect.backend=llm_judge", "verify.backend=stub"],
    )
    with pytest.raises(NotImplementedError, match=r"detect\.backend"):
        run_in(tmp_path, cfg, StubProvider())
    assert not (tmp_path / "runs").exists()


def _finetuned_cfg(model_dir: Path) -> dict[str, Any]:
    cfg = compose_config(ABLATIONS / "A4.yaml", STUB_JUDGES)
    cfg["detect"].update(backend="encoder_finetuned", model_id=str(model_dir), threshold=0.9476)
    return cfg


def test_a_finetuned_detector_without_its_weights_is_refused(tmp_path: Path) -> None:
    """A missing checkpoint must stop the run, not fall back to the zero-shot model."""
    make_corpus(tmp_path / "data")
    with pytest.raises(FileNotFoundError, match="detector-model"):
        run_in(tmp_path, _finetuned_cfg(tmp_path / "missing"), StubProvider())
    assert not (tmp_path / "runs").exists()


def test_a_finetuned_detector_is_pinned_by_a_hash_of_its_weights(tmp_path: Path) -> None:
    """A local folder is not a version (D-01): two checkpoints must never share an id."""
    model_dir = tmp_path / "pubmedbert"
    model_dir.mkdir()
    (model_dir / "model.safetensors").write_bytes(b"weights v1")

    detectors, _ = build_judges(_finetuned_cfg(model_dir))
    (detector,) = detectors
    digest = hashlib.sha256(b"weights v1").hexdigest()[:12]
    assert detector.verifier_id == f"detect.encoder_finetuned.v1:pubmedbert@{digest}"
    assert detector.model_id == str(model_dir)
    assert detector.threshold == 0.9476

    (model_dir / "model.safetensors").write_bytes(b"weights v2")
    (retrained,) = build_judges(_finetuned_cfg(model_dir))[0]
    assert retrained.verifier_id != detector.verifier_id


def test_retry_without_judges_is_refused(tmp_path: Path) -> None:
    make_corpus(tmp_path / "data")
    cfg = compose_config(B0, ["llm.provider=stub", "retry.enabled=true"])
    with pytest.raises(ValueError, match="nothing to retry"):
        run_in(tmp_path, cfg, StubProvider())


@pytest.mark.parametrize(
    ("config", "arm"), [("A4", "targeted"), ("A4-placebo", "placebo"), ("A4-random", "random")]
)
def test_each_retry_arm_runs_end_to_end_with_stub_judges(tmp_path: Path, config: str, arm: str) -> None:
    make_corpus(tmp_path / "data")
    cfg = compose_config(ABLATIONS / f"{config}.yaml", STUB_JUDGES)
    assert cfg["retry"]["arm"] == arm
    results = run_in(tmp_path, cfg, StubProvider(responder=responder))
    assert results["arm"] == arm
    assert results["k"] == 3
    assert results["research_grade"] is False
    assert results["judges"] == {"detect": "stub", "verify": "stub"}
    saved = json.loads((tmp_path / "runs" / str(results["run_id"]) / "results.json").read_text())
    assert saved["research_grade"] is False


def test_verify_without_retry_runs_at_k0(tmp_path: Path) -> None:
    make_corpus(tmp_path / "data")
    results = run_in(
        tmp_path, compose_config(ABLATIONS / "A3.yaml", STUB_JUDGES), StubProvider(responder=responder)
    )
    assert results["k"] == 0


def test_cli_turns_provider_failures_into_exit_4(monkeypatch: pytest.MonkeyPatch) -> None:
    """A provider that keeps failing is a clean stop with a next step, not a traceback."""
    from typer.testing import CliRunner

    from verikg.cli import app
    from verikg.common.providers.gemini import GeminiHTTPError

    def refuse(*_args: object, **_kwargs: object) -> dict[str, object]:
        raise GeminiHTTPError("generateContent returned HTTP 429: quota")

    monkeypatch.setattr("verikg.pipeline.run_pipeline", refuse)
    result = CliRunner().invoke(app, ["run", "--config", str(B0)])
    assert result.exit_code == 4
    assert "re-run the same command" in result.output
