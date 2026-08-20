"""Offline, deterministic provider. Zero network, zero quota (D-04).

This is what ``make smoke`` and every non-``live`` test runs against. Its one
promise is that the same :class:`LLMRequest` always produces byte-identical
output, so a golden test that fails means the *pipeline* changed and never that
the model had a mood.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable

from verikg.common.cache import cache_key
from verikg.common.llm_types import LLMRequest, LLMResponse, Provider

__all__ = ["CHARS_PER_TOKEN_ESTIMATE", "StubProvider", "estimate_tokens"]

#: Rough characters-per-token ratio used ONLY by this fake provider.
#:
#: This is an ESTIMATE, not a token count. Real providers report real counts and
#: :class:`~verikg.common.providers.gemini.GeminiProvider` raises rather than
#: guess, because the paper's cost numbers are token counts (D-02). Numbers that
#: pass through the stub are never paper numbers.
CHARS_PER_TOKEN_ESTIMATE = 4


def estimate_tokens(text: str) -> int:
    """A plausible, deterministic, and deliberately fake token count.

    Never used for a reported cost. See :data:`CHARS_PER_TOKEN_ESTIMATE`.
    """
    return max(1, len(text) // CHARS_PER_TOKEN_ESTIMATE)


class StubProvider:
    """Deterministic fake model.

    ``responder`` lets a caller supply schema-shaped text for a specific test
    (an extraction fixture, say) without every such test having to reimplement
    the token accounting and the response plumbing. It must itself be a pure
    function of the request, or the determinism promise above is void.
    """

    name: Provider = "stub"

    def __init__(self, responder: Callable[[LLMRequest], str] | None = None) -> None:
        self._responder = responder if responder is not None else default_text

    def complete(self, req: LLMRequest) -> LLMResponse:
        text = self._responder(req)
        return LLMResponse(
            text=text,
            input_tokens=estimate_tokens(req.prompt_text + (req.system_prompt or "")),
            output_tokens=estimate_tokens(text),
            # Echoes the request: the stub is never the thing that should trip
            # the D-01 model-mismatch check, so it always "is" what was asked for.
            model_id=req.model_id,
            provider=req.provider,
            finish_reason="stop",
            cache_ref=cache_key(req),
            cached=False,
        )


def default_text(req: LLMRequest) -> str:
    """Deterministic filler derived from the request's own content address.

    Honours D-06: a request that forced a JSON schema gets a JSON *object* back,
    so ``needs_repair`` stays quiet on the smoke path. The object does not
    satisfy any real extraction schema — a test that needs valid extractions
    passes its own ``responder``.
    """
    digest = hashlib.sha256(cache_key(req).encode("utf-8")).hexdigest()[:16]
    if req.response_format is not None:
        return json.dumps({"stub": True, "digest": digest}, sort_keys=True, separators=(",", ":"))
    return f"stub response {digest}"
