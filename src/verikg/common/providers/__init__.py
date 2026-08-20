"""Provider adapters — one file per model API (D-01).

Each adapter is a plain object satisfying
:class:`~verikg.common.llm.LLMProvider`. Nothing in the pipeline imports one
directly: they are handed to :class:`~verikg.common.llm.CachedLLMClient`, which
owns the cache, quota and budget layers.

Which provider a run uses is a config decision (D-01 is still open as of
2026-08-20), so this package deliberately declares no default.
"""

from __future__ import annotations

from verikg.common.providers.gemini import GeminiProvider
from verikg.common.providers.stub import StubProvider

__all__ = ["GeminiProvider", "StubProvider"]
