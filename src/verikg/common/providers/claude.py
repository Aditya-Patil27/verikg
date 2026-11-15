"""Adapter for the Claude API, through the official ``anthropic`` SDK.

Added 2026-11-11 as a second labeller for the detector training data
(``scripts/label_detector_data.py``). Since 2026-11-13 it is also the run model:
``llm.provider=anthropic llm.model_id=claude-haiku-5-5`` (ADR-026).

Rules:

* **Approved models only.** :data:`ALLOWED_MODELS` is the list the project lead
  approved for the org credits. Any other model id is refused before a call.
  ``claude-sonnet-5-5`` was added on 2026-11-13 for the cross-model runs (ADR-026).
* **Own key variable.** The key is read from ``VERIKG_ANTHROPIC_API_KEY``, never
  ``ANTHROPIC_API_KEY``. The shell may already have an ``ANTHROPIC_API_KEY`` that
  belongs to someone else's account, and ``load_dotenv`` does not override it.
* **No sampling parameters are sent.** Sonnet 5 and Haiku 5.5 answer a non-default
  ``temperature`` or ``top_p`` with a 400, and Opus 4.6 does not allow them with
  thinking on. ``temperature`` stays in the request (and so in the cache key) but
  has no effect here: Claude samples at its API default. A ``top_p`` is refused.
* **A ``seed`` is a cache-key field only.** The Claude API has no seed. The retry
  loop sends an attempt-distinct seed so a resample is a new call, not a cache
  hit. Here it does exactly that and nothing more: it is not sent, so the
  resample is ordinary default-temperature sampling (added 2026-11-13, when the
  loop moved to Claude; see ADR-026).
* **No fallbacks.** One model per run (D-01). ``model_id`` comes from the response.
* **Token counts are real (D-02).** ``output_tokens`` already includes thinking.
  Cache-read and cache-write input tokens are added to ``input_tokens``.
* **A refusal is an answer, not a crash.** It comes back with empty text and
  ``finish_reason="refusal:<category>"``; the extractor records it and the run
  goes on. A ``max_tokens`` cut comes back flagged ``truncated`` and is treated
  as malformed, so a cut-off JSON object is never taken as whole. An empty
  answer for any other reason is a failed call.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable, Mapping, Sequence
from typing import Any, Final

from dotenv import load_dotenv

from verikg.common.cache import cache_key
from verikg.common.llm_types import REFUSAL_FINISH, LLMRequest, LLMResponse, Provider
from verikg.common.providers.openai_compat import openapi_to_json_schema

API_KEY_ENV: Final[str] = "VERIKG_ANTHROPIC_API_KEY"

ALLOWED_MODELS: Final[frozenset[str]] = frozenset(
    {"claude-opus-4-6", "claude-sonnet-5", "claude-sonnet-5-5", "claude-haiku-5-5"}
)

#: ``thinking_level`` -> (thinking config, effort). ``minimal`` turns thinking off,
#: the cheapest setting. Haiku 5.5 allows thinking off only at effort high or below.
#: Sonnet 5.5 rejects ``disabled`` with a 400; it takes ``between_tools`` instead
#: (see :data:`_THINKING_OFF`).
_THINKING: Final[dict[str, tuple[dict[str, str], str]]] = {
    "none": ({"type": "disabled"}, "low"),
    "minimal": ({"type": "disabled"}, "low"),
    "low": ({"type": "adaptive"}, "low"),
    "medium": ({"type": "adaptive"}, "medium"),
    "high": ({"type": "adaptive"}, "high"),
}

#: Models whose "thinking off" is spelled differently from ``{"type": "disabled"}``.
_THINKING_OFF: Final[dict[str, dict[str, str]]] = {"claude-sonnet-5-5": {"type": "between_tools"}}


class AnthropicProviderError(RuntimeError):
    """A failed Claude call. The message never contains the key."""


class MissingAPIKeyError(AnthropicProviderError):
    pass


def build_request_kwargs(req: LLMRequest) -> dict[str, Any]:
    """Translate an :class:`LLMRequest` into ``messages.create`` keyword arguments. Pure."""
    if req.model_id not in ALLOWED_MODELS:
        raise ValueError(f"model {req.model_id!r} is not allowed; use one of {sorted(ALLOWED_MODELS)}")
    if req.top_p is not None:
        raise ValueError("top_p is not sent to Claude (the 5.x models reject it); leave it None")
    # req.seed is deliberately not sent (no such parameter); it only keys the cache.

    kwargs: dict[str, Any] = {
        "model": req.model_id,
        "max_tokens": req.max_tokens,
        "messages": [{"role": "user", "content": req.prompt_text}],
    }
    if req.system_prompt is not None:
        kwargs["system"] = req.system_prompt

    output_config: dict[str, Any] = {}
    if req.thinking_level is not None:
        thinking, effort = _THINKING[req.thinking_level]
        if thinking["type"] == "disabled":
            thinking = _THINKING_OFF.get(req.model_id, thinking)
        kwargs["thinking"] = thinking
        output_config["effort"] = effort
    if req.response_format is not None:
        schema = openapi_to_json_schema(req.response_format)
        output_config["format"] = {"type": "json_schema", "schema": schema}
    if output_config:
        kwargs["output_config"] = output_config
    return kwargs


def _usage_int(usage: Mapping[str, Any], field: str, *, required: bool) -> int:
    value = usage.get(field)
    if value is None and not required:
        return 0
    if not isinstance(value, int) or isinstance(value, bool):
        raise AnthropicProviderError(
            f"usage.{field} missing or not an integer (got {value!r}); token counts are never guessed (D-02)"
        )
    return value


def parse_message(
    req: LLMRequest, message: Mapping[str, Any], provider: Provider = "anthropic"
) -> LLMResponse:
    """Turn a ``Message`` (as a dict, ``message.model_dump()``) into an :class:`LLMResponse`.

    A refusal comes back as an answer with empty text and ``finish_reason``
    ``refusal:<category>``; a ``max_tokens`` cut keeps its partial text and
    ``finish_reason="max_tokens"``. Both are real, paid answers, so they are
    returned (and cached) rather than raised, and the caller decides what they
    mean: :attr:`LLMResponse.refused` and :attr:`LLMResponse.truncated`.
    """
    stop_reason = message.get("stop_reason")
    finish_reason = str(stop_reason or "unknown")
    if stop_reason == REFUSAL_FINISH:
        details = message.get("stop_details")
        category = details.get("category") if isinstance(details, Mapping) else None
        if category:
            finish_reason = f"{REFUSAL_FINISH}:{category}"

    usage = message.get("usage")
    if not isinstance(usage, Mapping):
        raise AnthropicProviderError("response carried no usage block; refusing to record 0 tokens (D-02)")
    input_tokens = (
        _usage_int(usage, "input_tokens", required=True)
        + _usage_int(usage, "cache_creation_input_tokens", required=False)
        + _usage_int(usage, "cache_read_input_tokens", required=False)
    )
    output_tokens = _usage_int(usage, "output_tokens", required=True)

    blocks = message.get("content")
    texts = [
        b["text"]
        for b in (blocks if isinstance(blocks, list) else [])
        if isinstance(b, Mapping) and b.get("type") == "text" and isinstance(b.get("text"), str)
    ]
    text = "".join(texts)
    if stop_reason == REFUSAL_FINISH:
        text = ""  # whatever preceded the refusal is not an answer
    elif not text.strip() and stop_reason != "max_tokens":
        raise AnthropicProviderError(f"no text in the answer (stop_reason={stop_reason!r}); a failed call")

    model = message.get("model")
    if not isinstance(model, str) or not model:
        raise AnthropicProviderError("response carried no model; D-01 cannot be checked without it")

    return LLMResponse(
        text=text,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        model_id=model,
        provider=provider,
        finish_reason=finish_reason,
        # Provisional; ``ResponseCache.put`` re-stamps it.
        cache_ref=cache_key(req),
        cached=False,
    )


class AnthropicProvider:
    """One :meth:`complete` is one logical call. The SDK retries 408/409/429/5xx itself."""

    name: Provider = "anthropic"

    def __init__(self, *, api_key: str | None = None, client: Any = None, max_retries: int = 4) -> None:
        if client is None:
            import anthropic

            if api_key is None:
                load_dotenv()
                api_key = os.environ.get(API_KEY_ENV, "").strip()
            if not api_key:
                raise MissingAPIKeyError(f"{API_KEY_ENV} is not set. Put it in .env (never in configs/).")
            client = anthropic.Anthropic(api_key=api_key, max_retries=max_retries)
        self._client = client

    def __repr__(self) -> str:
        return f"{type(self).__name__}(name={self.name!r})"

    def complete(self, req: LLMRequest) -> LLMResponse:
        if req.provider != self.name:
            raise ValueError(f"request is for provider={req.provider!r} but this adapter is {self.name!r}")
        kwargs = build_request_kwargs(req)
        try:
            message = self._client.messages.create(**kwargs)
        except Exception as exc:
            import anthropic

            if isinstance(exc, anthropic.APIStatusError):
                raise AnthropicProviderError(f"Claude API error {exc.status_code}: {exc.message}") from None
            if isinstance(exc, anthropic.APIError):
                raise AnthropicProviderError(f"Claude API failure ({type(exc).__name__})") from None
            raise
        return parse_message(req, message.model_dump(), self.name)

    def complete_batch(
        self,
        reqs: Sequence[LLMRequest],
        *,
        batch_id: str | None = None,
        poll_seconds: float = 30.0,
        on_status: Callable[[str, Any], None] | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> list[LLMResponse | str]:
        """Send ``reqs`` as one Message Batch (half price) and wait for it to end.

        Returns one entry per request, in order: an :class:`LLMResponse`, or a
        short reason string when that request failed. ``custom_id`` is the index.
        Pass ``batch_id`` to collect a batch that was already created (after a
        crash or Ctrl-C) instead of paying for a new one. ``on_status`` gets the
        batch id and the batch object after create and after every poll.
        """
        for req in reqs:
            if req.provider != self.name:
                raise ValueError(
                    f"request is for provider={req.provider!r} but this adapter is {self.name!r}"
                )
        try:
            if batch_id is None:
                batch = self._client.messages.batches.create(
                    requests=[
                        {"custom_id": str(i), "params": build_request_kwargs(r)} for i, r in enumerate(reqs)
                    ]
                )
                batch_id = batch.id
            else:
                batch = self._client.messages.batches.retrieve(batch_id)
            while True:
                if on_status is not None:
                    on_status(batch_id, batch)
                if batch.processing_status == "ended":
                    break
                sleep(poll_seconds)
                batch = self._client.messages.batches.retrieve(batch_id)
            results = list(self._client.messages.batches.results(batch_id))
        except Exception as exc:
            import anthropic

            if isinstance(exc, anthropic.APIStatusError):
                raise AnthropicProviderError(
                    f"Claude batch API error {exc.status_code}: {exc.message}"
                ) from None
            if isinstance(exc, anthropic.APIError):
                raise AnthropicProviderError(f"Claude batch API failure ({type(exc).__name__})") from None
            raise

        out: list[LLMResponse | str] = ["no result returned"] * len(reqs)
        for item in results:
            i = int(item.custom_id)
            if not 0 <= i < len(reqs):
                continue
            result = item.result
            if result.type != "succeeded":
                out[i] = f"batch result {result.type}"
                continue
            try:
                resp = parse_message(reqs[i], result.message.model_dump(), self.name)
            except AnthropicProviderError as exc:
                out[i] = str(exc)
                continue
            # The labeller has no use for a refused or cut-off answer.
            unusable = resp.refused or resp.truncated
            out[i] = f"stopped with stop_reason={resp.finish_reason!r}" if unusable else resp
        return out
