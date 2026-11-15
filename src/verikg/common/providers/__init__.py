"""Provider adapters — one file per model API (D-01).

Each adapter is a plain object satisfying
:class:`~verikg.common.llm.LLMProvider`. Nothing in the pipeline imports one
directly: they are handed to :class:`~verikg.common.llm.CachedLLMClient`, which
owns the cache, quota and budget layers.

Which provider a run uses is a config decision (D-01 is still open as of
2026-08-20), so this package deliberately declares no default: :func:`make_provider`
takes the name from ``cfg.llm.provider`` and has no fallback.
"""

from __future__ import annotations

import os

from verikg.common.llm import LLMProvider
from verikg.common.providers.claude import AnthropicProvider
from verikg.common.providers.gemini import GeminiProvider
from verikg.common.providers.openai_compat import ENDPOINTS, OpenAICompatProvider
from verikg.common.providers.stub import StubProvider

MODAL_BASE_URL_ENV = "MODAL_VLLM_BASE_URL"
OLLAMA_BASE_URL_ENV = "OLLAMA_BASE_URL"
OLLAMA_DEFAULT_BASE_URL = "http://localhost:11434/v1"

__all__ = ["AnthropicProvider", "GeminiProvider", "OpenAICompatProvider", "StubProvider", "make_provider"]


def make_provider(name: str) -> LLMProvider:
    """Build the adapter for provider ``name``, reading its key from the environment.

    Raises :class:`ValueError` for an unknown name rather than guessing: a typo in
    config silently landing on a different provider would break ADR-019's
    one-run-one-provider rule on the very first call.
    """
    if name == "stub":
        return StubProvider()
    if name == "gemini":
        return GeminiProvider()
    if name == "anthropic":
        return AnthropicProvider()
    if name == "modal":
        # Self-hosted vLLM on Modal (scripts/modal_vllm.py). The URL is per Modal
        # workspace, so it comes from the environment, not this file.
        base_url = os.environ.get(MODAL_BASE_URL_ENV, "").strip()
        if not base_url:
            raise ValueError(
                f"{MODAL_BASE_URL_ENV} is not set; deploy scripts/modal_vllm.py and put <URL>/v1 in .env"
            )
        return OpenAICompatProvider("modal", base_url=base_url, api_key_env="MODAL_VLLM_API_KEY")
    if name == "ollama":
        # A local model served by Ollama (ADR-028). Ollama ignores the key, but the
        # OpenAI-compatible route still wants a bearer header, so a fixed dummy is sent.
        base_url = os.environ.get(OLLAMA_BASE_URL_ENV, "").strip() or OLLAMA_DEFAULT_BASE_URL
        return OpenAICompatProvider(
            "ollama", base_url=base_url, api_key_env="OLLAMA_API_KEY", api_key="ollama"
        )
    if name in ENDPOINTS:
        base_url, api_key_env = ENDPOINTS[name]
        # ``name`` is one of ENDPOINTS' keys, each a member of ``Provider``.
        return OpenAICompatProvider(name, base_url=base_url, api_key_env=api_key_env)  # type: ignore[arg-type]
    known = sorted({"stub", "gemini", "anthropic", "modal", "ollama", *ENDPOINTS})
    raise ValueError(f"unknown LLM provider {name!r}; known providers: {', '.join(known)}")
