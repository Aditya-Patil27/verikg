"""Config composition and run wiring behind ``verikg run`` (ADR-014).

The CLI stays a thin shell over this module so that everything a run does —
compose one config, build the collaborators it names, create the run directory,
execute, write ``results.json`` — is callable from a test with a stub provider
and a temporary directory, through exactly the code path a real run uses.

One entry point serves every system in the results table:

* ``B0``/``A0`` — nothing enabled: one-shot extraction.
* ``A1``-``A3`` — detect and/or verify, no retry: verify-and-discard, which is
  the retry controller at ``k=0`` (bit-identical by construction, see
  ``verikg.retry.controller``).
* ``A4``, ``A4-placebo``, ``A4-random`` — the three retry arms at matched budget.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any, Final

import orjson
from hydra import compose, initialize_config_dir
from hydra.core.global_hydra import GlobalHydra
from omegaconf import OmegaConf
from omegaconf.errors import MissingMandatoryValue

from verikg.common.cache import ResponseCache
from verikg.common.cost import CostMeter
from verikg.common.jsonl import read_rows
from verikg.common.llm import CachedLLMClient, LLMProvider
from verikg.common.ratelimit import RateLimitBudget
from verikg.common.run import RunDir
from verikg.common.schemas import Passage
from verikg.extract.agent import ExtractionAgent, ExtractorConfig
from verikg.extract.entities import load_entity_blocks
from verikg.extract.prompt import load_prompt
from verikg.extract.runner import run_extraction
from verikg.retry.controller import RetryConfig, RetryController, RetryPrompts
from verikg.retry.judges import Detector, StubDetector, StubVerifier, Verifier
from verikg.retry.runner import run_retry

__all__ = [
    "NLI_BACKEND",
    "REPO_ROOT",
    "STUB_BACKEND",
    "build_judges",
    "compose_config",
    "load_passages",
    "run_pipeline",
]

REPO_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
CONFIG_DIR: Final[Path] = REPO_ROOT / "configs"

#: The only judge backend that exists today. The real detector (B-03) and schema
#: validator (B-01/B-02) are teammates' components that have not landed.
STUB_BACKEND: Final[str] = "stub"
#: ADR-004 fallback detector, real as of 2026-09-17.
NLI_BACKEND: Final[str] = "nli_zeroshot"
#: ADR-004 primary detector: an encoder fine-tuned on Kaggle, loaded from a local folder.
FINETUNED_BACKEND: Final[str] = "encoder_finetuned"


def finetuned_verifier_id(model_dir: Path) -> str:
    """``detect.encoder_finetuned.v1:<folder>@<sha256 of the weights, 12 hex>``.

    A local folder is not a version (D-01): retraining into the same folder would
    otherwise give two different detectors one id. Raises before any run starts
    when the weights are not there, rather than falling back to the zero-shot model.
    """
    weights = sorted(model_dir.glob("*.safetensors")) if model_dir.is_dir() else []
    if not weights:
        raise FileNotFoundError(
            f"no *.safetensors in {model_dir}. Download the checkpoint with `make detector-model`, "
            "then pass its folder as detect.model_id."
        )
    digest = hashlib.sha256()
    for path in weights:
        with path.open("rb") as fh:
            for block in iter(lambda: fh.read(1 << 20), b""):
                digest.update(block)
    return f"detect.encoder_finetuned.v1:{model_dir.name}@{digest.hexdigest()[:12]}"


def compose_config(config: str | Path, overrides: Sequence[str] = ()) -> dict[str, Any]:
    """Compose ``configs/<...>.yaml`` plus Hydra-style overrides into plain data.

    Resolved and missing-checked here, once: a ``???`` that survives to the LLM
    request would be sent as a literal model name, and a run with an unpinned
    model is unverifiable (D-01).
    """
    path = Path(config)
    if not path.is_absolute():
        path = (Path.cwd() / path).resolve()
    try:
        name = path.relative_to(CONFIG_DIR).with_suffix("").as_posix()
    except ValueError as exc:
        raise ValueError(f"{config}: configs must live under {CONFIG_DIR}") from exc

    GlobalHydra.instance().clear()
    with initialize_config_dir(config_dir=str(CONFIG_DIR), version_base=None):
        composed = compose(config_name=name, overrides=list(overrides))
    try:
        data = OmegaConf.to_container(composed, resolve=True, throw_on_missing=True)
    except MissingMandatoryValue as exc:
        raise ValueError(f"config {name} has an unset mandatory value: {exc}") from exc
    assert isinstance(data, dict)
    return {str(k): v for k, v in data.items()}


def load_passages(data_root: Path, split: str) -> list[Passage]:
    """Passages of ``split``, in the order ``splits.json`` lists them.

    Order is part of the run: it decides which passages a daily quota reaches
    first, so it comes from the committed split file, never from a set.
    """
    splits = orjson.loads((data_root / "splits.json").read_bytes())
    if split not in splits:
        known = sorted(k for k, v in splits.items() if isinstance(v, list))
        raise ValueError(f"split {split!r} not in {data_root / 'splits.json'}; known: {known}")
    wanted: list[str] = list(splits[split])
    by_id: dict[str, Passage] = {}
    for row in read_rows(data_root / "passages.jsonl", table="passages"):
        assert isinstance(row, Passage)
        by_id[row.passage_id] = row
    missing = [pid for pid in wanted if pid not in by_id]
    if missing:
        raise ValueError(
            f"{len(missing)} passage id(s) of split {split!r} not in passages.jsonl: {missing[:3]}"
        )
    return [by_id[pid] for pid in wanted]


def build_judges(cfg: Mapping[str, Any]) -> tuple[list[Detector], list[Verifier]]:
    """The enabled judges — stubs only, and only when asked for by name.

    Silently substituting a stub for a missing real component would put invented
    verdicts into a results table that looks real. So an unknown backend refuses
    to run, and :func:`run_pipeline` stamps any result with a stub still in the
    loop ``research_grade: false`` — including a real detector beside a stub
    verifier.
    """
    detectors: list[Detector] = []
    verifiers: list[Verifier] = []
    detect, verify = cfg["detect"], cfg["verify"]
    if detect["enabled"]:
        backend = detect.get("backend")
        if backend == STUB_BACKEND:
            detectors.append(StubDetector(fail_rate=float(detect.get("stub_fail_rate", 0.2))))
        elif backend == NLI_BACKEND:
            # Imported here, not at module scope: torch and transformers are the
            # optional `detect` extra, and extraction-only installs do without.
            from verikg.detect.nli import DEFAULT_MODEL_ID, NLIDetector

            detectors.append(
                NLIDetector(
                    threshold=float(detect.get("threshold", 0.5)),
                    model_id=str(detect.get("model_id") or DEFAULT_MODEL_ID),
                    device=str(detect.get("device") or "auto"),
                )
            )
        elif backend == FINETUNED_BACKEND:
            from verikg.detect.nli import NLIDetector

            model_dir = Path(str(detect.get("model_id") or ""))
            if not model_dir.is_absolute():
                model_dir = REPO_ROOT / model_dir
            detectors.append(
                NLIDetector(
                    threshold=float(detect.get("threshold", 0.5)),
                    model_id=str(model_dir),
                    device=str(detect.get("device") or "auto"),
                    verifier_id=finetuned_verifier_id(model_dir),
                )
            )
        else:
            raise NotImplementedError(
                f"detect.backend={backend!r} is not implemented. Use {NLI_BACKEND!r} or "
                f"{FINETUNED_BACKEND!r} for a real detector, or {STUB_BACKEND!r} for a wiring run."
            )
    if verify["enabled"]:
        backend = verify.get("backend")
        if backend == STUB_BACKEND:
            verifiers.append(StubVerifier(fail_rate=float(verify.get("stub_fail_rate", 0.2))))
        elif backend == "shacl":
            from verikg.verify.shacl import ShaclVerifier

            verifiers.append(ShaclVerifier(constraints_path=verify["constraints"]))
        else:
            raise NotImplementedError(
                f"verify.backend={backend!r} is not implemented yet. "
                "Pass verify.backend=stub for a wiring run."
            )
    return detectors, verifiers


def run_pipeline(
    cfg: Mapping[str, Any],
    *,
    runs_root: Path,
    data_root: Path,
    now: Callable[[], datetime],
    provider: LLMProvider | None = None,
) -> dict[str, Any]:
    """Execute one composed config end to end. Returns ``results.json``'s content.

    Every refusal — no judges to retry on, an unimplemented judge backend, an
    unknown split — happens before a run directory exists or a call is spent.
    ``provider`` is injectable for tests; a real run builds it from
    ``llm.provider``. Rate limiting is skipped for the stub, which touches no API.
    """
    judged = bool(cfg["detect"]["enabled"] or cfg["verify"]["enabled"])
    if cfg["retry"]["enabled"] and not judged:
        raise ValueError("retry.enabled=true needs detect or verify enabled: there is nothing to retry on")
    detectors, verifiers = build_judges(cfg)

    llm = cfg["llm"]
    if provider is None:
        from verikg.common.providers import make_provider

        provider = make_provider(llm["provider"])

    passages = load_passages(data_root, cfg["run"]["split"])
    limiter = None
    if llm["provider"] != "stub":
        limiter = RateLimitBudget(
            calls_per_minute=llm.get("calls_per_minute"), calls_per_day=llm.get("calls_per_day")
        )
    meter = CostMeter(max_cost_usd=cfg["run"].get("max_cost_usd"))
    cache = ResponseCache(runs_root / ".cache") if llm.get("cache", True) else None
    client = CachedLLMClient(provider, cache=cache, meter=meter, limiter=limiter)

    # ADR-027: an entities-given run names the entity file, relative to the data root.
    entities_file = cfg["extract"].get("entities")
    entities = (
        load_entity_blocks(data_root / entities_file, [p.passage_id for p in passages])
        if entities_file
        else None
    )
    # The second "what did you miss?" pass exists for extraction-only runs. The retry
    # loop has no place for it yet, and saying so beats silently skipping it.
    glean_file = cfg["extract"].get("glean")
    if glean_file and judged:
        raise ValueError("extract.glean is only supported with detect and verify disabled")
    agent = ExtractionAgent(
        client,
        load_prompt(REPO_ROOT / cfg["extract"]["prompt"]),
        ExtractorConfig(
            provider=llm["provider"],
            model_id=llm["model_id"],
            temperature=llm["temperature"],
            max_tokens=llm["max_tokens"],
            span_match_floor=cfg["extract"]["span_match_floor"],
            thinking_level=llm.get("thinking_level"),
        ),
        entities=entities,
        glean_prompt=load_prompt(REPO_ROOT / glean_file) if glean_file else None,
    )
    run = RunDir.create(cfg, runs_root=runs_root, now=now())

    if not judged:
        results = run_extraction(passages, agent, run, now=now, meter=meter)
    else:
        retry_block = dict(cfg["retry"])
        if not retry_block.get("enabled"):
            # A1-A3: verify-and-discard is exactly the controller at k=0.
            retry_block["budget"] = 0
        retry_cfg = RetryConfig.from_mapping(retry_block)
        controller = RetryController(
            agent,
            retry_cfg,
            prompts=RetryPrompts.load(REPO_ROOT, retry_cfg.prompt_version),
            detectors=detectors,
            verifiers=verifiers,
        )
        results = run_retry(passages, controller, run, now=now, meter=meter)

    backends = {
        stage: cfg[stage].get("backend") if cfg[stage]["enabled"] else None for stage in ("detect", "verify")
    }
    results["judges"] = backends
    results["research_grade"] = STUB_BACKEND not in backends.values()
    if limiter is not None:
        results["throughput"] = limiter.snapshot()
    # write_results replaces atomically, so re-writing with the extra blocks never
    # exposes a half-written results.json.
    run.write_results(results)
    return {"run_id": run.run_id, **results}
