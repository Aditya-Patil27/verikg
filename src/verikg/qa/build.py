"""Wiring for the live demo and the benchmark: clients, judges, extractors, the seed graph."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import orjson

from verikg.common.cache import ResponseCache
from verikg.common.cost import CostMeter
from verikg.common.llm import CachedLLMClient
from verikg.common.llm_types import ThinkingLevel
from verikg.common.ratelimit import RateLimitBudget
from verikg.qa.embed import Embedder, MiniLMEmbedder
from verikg.qa.equiv import NLIEquivalence
from verikg.qa.kg import FactIndex, load_run
from verikg.qa.parse import ParserModel, QuestionParser
from verikg.qa.semcache import Mode, SemanticCache
from verikg.qa.service import Extractor, QAService

#: Small open model on this machine (Ollama), the paper's ADR-028 model.
QWEN_4B = ParserModel("ollama", "qwen3.5:4b", thinking_level="none")
#: Small hosted model (Groq), the paper's gpt-oss-20b runs.
OSS_20B = ParserModel("groq", "openai/gpt-oss-20b", thinking_level="low")
#: The fallback: only reached when the small model fails.
HAIKU = ParserModel("anthropic", "claude-haiku-5-5")
#: The extraction fallback for triples the small model could not get past the judges.
SONNET = ParserModel("anthropic", "claude-sonnet-5-5", max_tokens=2048)
#: The trained question-equivalence verifier (scripts/train_equiv.py).
EQUIV_MODEL = Path("data/equiv_out/xsmall-ft")
SMALL_MODELS: dict[str, ParserModel] = {"qwen4b": QWEN_4B, "oss20b": OSS_20B}


def research_grade_runs(runs_root: Path, split: str = "dev") -> list[Path]:
    """Finished runs on ``split`` judged by real (non-stub) verifiers."""
    out = []
    for cfg_path in sorted(runs_root.glob("run_*/config.json")):
        run = cfg_path.parent
        if not (run / "verdicts.jsonl").exists() or not (run / "results.json").exists():
            continue
        cfg = orjson.loads(cfg_path.read_bytes()).get("config", {})
        verify = cfg.get("verify", {})
        if cfg.get("run", {}).get("split") != split:
            continue
        if not verify.get("enabled") or verify.get("backend") != "shacl":
            continue
        if cfg.get("detect", {}).get("backend") == "stub":
            continue
        out.append(run)
    return out


def seed_index(runs: list[Path]) -> FactIndex:
    index = FactIndex()
    for run in runs:
        load_run(index, run)
    return index


@dataclass
class Clients:
    by_provider: dict[str, CachedLLMClient]
    meter: CostMeter


def make_clients(providers: set[str], runs_root: Path, max_cost_usd: float = 5.0) -> Clients:
    from dotenv import load_dotenv

    from verikg.common.providers import make_provider

    load_dotenv()
    cache = ResponseCache(runs_root / ".cache")
    meter = CostMeter(max_cost_usd=max_cost_usd)
    per_minute = {"groq": 18, "anthropic": 50, "ollama": None}
    clients = {
        p: CachedLLMClient(
            make_provider(p),
            cache=cache,
            meter=meter,
            limiter=RateLimitBudget(calls_per_minute=per_minute.get(p), calls_per_day=None),
        )
        for p in providers
    }
    return Clients(clients, meter)


def make_extractor(
    model: ParserModel, client: CachedLLMClient, *, repo_root: Path, max_tokens: int = 2048
) -> Extractor:
    """The paper's A4 system (judges + targeted retry, type guard on) for one model."""
    from verikg.extract.agent import ExtractionAgent, ExtractorConfig
    from verikg.extract.prompt import load_prompt
    from verikg.pipeline import build_judges, compose_config
    from verikg.retry.controller import RetryConfig, RetryController, RetryPrompts

    cfg = compose_config(repo_root / "configs/ablations/A4.yaml", ["+retry.forbid_type_drop=true"])
    detectors, verifiers = build_judges(cfg)
    thinking: ThinkingLevel | None = model.thinking_level
    agent = ExtractionAgent(
        client,
        load_prompt(repo_root / cfg["extract"]["prompt"]),
        ExtractorConfig(
            provider=model.provider,  # type: ignore[arg-type]
            model_id=model.model_id,
            temperature=0.0,
            max_tokens=max_tokens,
            span_match_floor=cfg["extract"]["span_match_floor"],
            thinking_level=thinking,
        ),
    )
    retry_cfg = RetryConfig.from_mapping(dict(cfg["retry"]))
    controller = RetryController(
        agent,
        retry_cfg,
        prompts=RetryPrompts.load(repo_root, retry_cfg.prompt_version),
        detectors=detectors,
        verifiers=verifiers,
    )

    def process(passage: Any) -> Any:
        return controller.process(
            passage, run_id="run_0000_00_00_000000", config_hash="cfg:000000", now=lambda: datetime.now(UTC)
        )

    return Extractor(model.model_id, process)


def make_service(
    *,
    small: ParserModel,
    fallback: ParserModel | None,
    clients: Clients,
    index: FactIndex,
    mode: Mode = Mode.NLI,
    tau: float = 0.85,
    theta: float = 0.5,
    equiv_model: Path = EQUIV_MODEL,
    embedder: Embedder | None = None,
) -> QAService:
    """``Mode.NLI`` needs the trained verifier (scripts/train_equiv.py); without it, ``Mode.KEY``."""
    emb = embedder or MiniLMEmbedder()
    models = [small] + ([fallback] if fallback else [])
    parser = QuestionParser(clients.by_provider, models)
    equiv = None
    if mode is Mode.NLI:
        if (equiv_model / "config.json").is_file():
            equiv = NLIEquivalence(str(equiv_model)).mutual
        else:
            mode = Mode.KEY
    cache = SemanticCache(emb, mode, tau, equiv=equiv, theta=theta)
    return QAService(index=index, cache=cache, parser=parser, embedder=emb)
