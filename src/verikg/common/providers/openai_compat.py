"""One adapter for the three OpenAI-compatible free tiers: Groq, OpenRouter, NVIDIA NIM (ADR-019).

Same posture as :mod:`verikg.common.providers.gemini`: raw ``httpx``, no SDK,
one POST, every parsed field auditable line by line — two of them
(``prompt_tokens``, ``completion_tokens``) are the paper's cost numbers (D-02).

They are one file rather than three because the wire format is identical; only
the base URL and the key's environment variable differ (:data:`ENDPOINTS`). Under
ADR-019 a run still uses exactly one of them — this module never falls back from
one provider to another.

**Endpoints and field names** (checked 2026-09-13 against the official API
references: ``console.groq.com/docs/api-reference`` and ``/docs/structured-outputs``,
``openrouter.ai/docs/api-reference/chat-completion``, and
``docs.api.nvidia.com/nim/reference/meta-llama-3_3-70b-instruct-infer``):

    POST {base}/chat/completions
    header: Authorization: Bearer <key>

    groq       https://api.groq.com/openai/v1
    openrouter https://openrouter.ai/api/v1
    nvidia     https://integrate.api.nvidia.com/v1

    request : model, messages[].{role,content}, temperature, max_tokens, top_p,
              seed, reasoning_effort,
              response_format.{type="json_schema", json_schema.{name,strict,schema}}
    response: choices[].message.content, choices[].finish_reason,
              usage.{prompt_tokens,completion_tokens}, model

What those pages did and did not confirm, so nobody mistakes an assumption here
for a fact:

- **Verified, all three:** URL, bearer auth, ``messages``, ``max_tokens``,
  ``top_p``, and every response field above.
- **Groq** marks ``max_tokens`` deprecated in favour of ``max_completion_tokens``
  but still accepts it; ``max_tokens`` is sent because it is the one name all
  three accept. Strict ``json_schema`` works only on some Groq models (GPT-OSS,
  some Qwen); others answer 400.
- **Groq and OpenRouter** document ``seed``, ``json_schema`` with ``strict``,
  and ``reasoning_effort`` including ``"minimal"``.
- **NVIDIA NIM** — the per-model reference checked does **not** list ``seed``,
  ``response_format`` or ``reasoning_effort``. ``seed`` and ``response_format``
  are sent anyway (NIM is OpenAI-compatible, and an unsupported field is a 400,
  which fails loudly). ``thinking_level`` is refused before any call, see
  :func:`build_request_body`. Confirm with one live call before a real NIM run.

The key travels in a header only, never in a URL (see gemini.py for why).
"""

from __future__ import annotations

import math
import os
import time
from collections.abc import Callable, Mapping
from typing import Any, Final

import httpx
from dotenv import load_dotenv

from verikg.common.cache import cache_key
from verikg.common.llm_types import LLMRequest, LLMResponse, Provider

__all__ = [
    "DEFAULT_TIMEOUT",
    "ENDPOINTS",
    "REASONING_EFFORT_PROVIDERS",
    "MissingAPIKeyError",
    "MissingUsageError",
    "OpenAICompatError",
    "OpenAICompatHTTPError",
    "OpenAICompatProvider",
    "build_request_body",
    "openapi_to_json_schema",
    "parse_response",
    "retry_after_seconds",
]

#: name -> (base URL, environment variable holding the key). The only place the
#: three providers differ.
ENDPOINTS: Final[dict[str, tuple[str, str]]] = {
    "groq": ("https://api.groq.com/openai/v1", "GROQ_API_KEY"),
    "openrouter": ("https://openrouter.ai/api/v1", "OPENROUTER_API_KEY"),
    "nvidia": ("https://integrate.api.nvidia.com/v1", "NVIDIA_API_KEY"),
    # Muse Spark Open (hackathon-provisioned key). Detector relabelling only.
    "baseten": ("https://inference.baseten.co/v1", "BASETEN_API_KEY"),
}

#: Providers whose docs list ``reasoning_effort``. NIM's do not (see module docstring).
#: Ollama's OpenAI-compatibility page lists it (docs.ollama.com, checked 2026-11-15).
REASONING_EFFORT_PROVIDERS: Final[frozenset[str]] = frozenset({"groq", "openrouter", "baseten", "ollama"})

#: Providers with no JSON mode or structured output. Muse Spark Open on Baseten
#: has neither. A ``response_format`` is refused rather than dropped, so the cache
#: never files an answer under a schema that was not applied.
NO_JSON_SCHEMA_PROVIDERS: Final[frozenset[str]] = frozenset({"baseten"})

_MAX_ERROR_BODY_CHARS: Final[int] = 500

#: Same reasoning as gemini.py: a run spans unattended days, and a hung socket is
#: a silent stall rather than a retry.
DEFAULT_TIMEOUT: Final[httpx.Timeout] = httpx.Timeout(connect=10.0, read=120.0, write=30.0, pool=10.0)

#: 429 = free-tier quota, 408/5xx = their side. Every other 4xx fails identically forever.
_RETRYABLE_STATUS: Final[frozenset[int]] = frozenset({408, 429, 500, 502, 503, 504})

#: Gemini's OpenAPI-subset keywords with no strict-JSON-Schema meaning. Dropped,
#: because strict mode rejects unknown keywords rather than ignoring them.
_GEMINI_ONLY_KEYWORDS: Final[frozenset[str]] = frozenset({"nullable", "propertyOrdering"})


class OpenAICompatError(RuntimeError):
    """Base class for every failure this adapter raises. Never carries the key."""


class MissingAPIKeyError(OpenAICompatError):
    """The provider's key variable is not set in the environment or ``.env``."""


class OpenAICompatHTTPError(OpenAICompatError):
    """The API returned an error status, an unusable body, or every retry was used up."""


class MissingUsageError(OpenAICompatError):
    """The response carried no token counts (D-02).

    Raised rather than defaulted to zero: zero tokens is a claim that the call was
    free, and it would flow into the cost meter and the paper without failing.
    """


def openapi_to_json_schema(schema: Mapping[str, Any]) -> dict[str, Any]:
    """Convert a Gemini-style OpenAPI-subset schema into strict JSON Schema.

    Our schemas (e.g. ``EXTRACTION_SCHEMA`` in :mod:`verikg.extract.agent`) are
    written once, in the dialect Gemini's ``responseSchema`` takes: UPPERCASE
    types and ``nullable: true``. Strict ``json_schema`` mode on the OpenAI-compatible
    APIs wants something different, so this translates rather than asking every
    caller to keep two copies that would drift.

    Rules, applied recursively. Pure; the input is never mutated.

    - ``type`` is lower-cased (``"OBJECT"`` -> ``"object"``).
    - ``nullable: true`` becomes ``"type": [t, "null"]`` (and ``None`` joins any ``enum``).
    - Every object gets ``additionalProperties: false`` and lists **all** its
      properties in ``required`` — strict mode rejects a schema otherwise.
    - A property that was **not** required becomes nullable. Strict mode cannot
      express "may be absent", only "may be null"; without this step the
      conversion would quietly force the model to invent a value it was allowed
      to omit. Downstream parsers already read an absent key and ``null`` alike.
    - Gemini-only keywords (``nullable``, ``propertyOrdering``) are dropped.
    """
    return _convert(schema, force_nullable=False)


def _convert(node: Mapping[str, Any], *, force_nullable: bool) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in node.items():
        if key in _GEMINI_ONLY_KEYWORDS or key in {"properties", "required", "items"}:
            continue
        if key == "type":
            out["type"] = [str(t).lower() for t in value] if isinstance(value, list) else str(value).lower()
        elif key in {"anyOf", "oneOf", "allOf"} and isinstance(value, list):
            out[key] = [_convert(sub, force_nullable=False) for sub in value]
        else:
            out[key] = value

    if isinstance(node.get("items"), Mapping):
        out["items"] = _convert(node["items"], force_nullable=False)

    properties = node.get("properties")
    if isinstance(properties, Mapping) or out.get("type") == "object":
        props = properties if isinstance(properties, Mapping) else {}
        originally_required = set(node.get("required") or [])
        out["properties"] = {
            name: _convert(sub, force_nullable=name not in originally_required) for name, sub in props.items()
        }
        out["required"] = list(props)
        out["additionalProperties"] = False

    if node.get("nullable") is True or force_nullable:
        _make_nullable(out)
    return out


def _make_nullable(out: dict[str, Any]) -> None:
    current = out.get("type")
    if isinstance(current, str) and current != "null":
        out["type"] = [current, "null"]
    elif isinstance(current, list) and "null" not in current:
        out["type"] = [*current, "null"]
    enum = out.get("enum")
    if isinstance(enum, list) and None not in enum:
        out["enum"] = [*enum, None]


def build_request_body(req: LLMRequest) -> dict[str, Any]:
    """Translate an :class:`LLMRequest` into a ``chat/completions`` body.

    Pure and public so the wire format is asserted directly in a unit test.

    ``thinking_level`` is passed through verbatim as ``reasoning_effort``: Groq's
    and OpenRouter's references both list ``minimal``/``low``/``medium``/``high``,
    so no lossy mapping is needed. Individual models accept subsets; an unsupported
    level is a non-retried 400, never a silent substitution. For NVIDIA NIM, whose
    reference does not document the field, it raises :class:`ValueError` before
    any quota is spent — a field the server might silently ignore would record a
    thinking budget in the cache key that was never actually applied.
    """
    messages: list[dict[str, str]] = []
    if req.system_prompt is not None:
        messages.append({"role": "system", "content": req.system_prompt})
    messages.append({"role": "user", "content": req.prompt_text})

    body: dict[str, Any] = {
        "model": req.model_id,
        "messages": messages,
        "temperature": req.temperature,
        "max_tokens": req.max_tokens,
    }
    if req.top_p is not None:
        body["top_p"] = req.top_p
    if req.seed is not None:
        body["seed"] = req.seed
    if req.thinking_level is not None:
        if req.provider not in REASONING_EFFORT_PROVIDERS:
            raise ValueError(
                f"thinking_level is not supported for provider={req.provider!r}: its API reference "
                f"does not document reasoning_effort. Supported: {sorted(REASONING_EFFORT_PROVIDERS)}."
            )
        body["reasoning_effort"] = req.thinking_level
    if req.response_format is not None:
        if req.provider in NO_JSON_SCHEMA_PROVIDERS:
            raise ValueError(
                f"provider={req.provider!r} has no structured output; send response_format=None "
                "and ask for JSON in the prompt"
            )
        # D-06: strict mode is constrained decoding. Non-strict is best-effort and
        # would move malformed output from "never" to "sometimes" without a trace.
        body["response_format"] = {
            "type": "json_schema",
            "json_schema": {
                "name": "response",
                "strict": True,
                "schema": openapi_to_json_schema(req.response_format),
            },
        }
    return body


def _require_int(usage: Mapping[str, Any], field: str) -> int:
    value = usage.get(field)
    if not isinstance(value, int) or isinstance(value, bool):
        raise MissingUsageError(
            f"usage.{field} missing or not an integer (got {value!r}). "
            f"Token counts are the cost unit (D-02) and must never be guessed."
        )
    return value


def parse_response(req: LLMRequest, payload: Mapping[str, Any], provider: Provider) -> LLMResponse:
    """Turn a ``chat/completions`` payload into an :class:`LLMResponse`.

    ``model_id`` comes from the response's own ``model`` field, never the request,
    so D-01's mismatch check in :class:`~verikg.common.llm.CachedLLMClient` stays
    meaningful. ``completion_tokens`` already includes reasoning tokens on these
    APIs, so nothing is added to it (unlike Gemini's separate ``thoughtsTokenCount``).
    """
    usage = payload.get("usage")
    if not isinstance(usage, Mapping):
        raise MissingUsageError("response carried no usage block; refusing to record 0 tokens (D-02)")
    input_tokens = _require_int(usage, "prompt_tokens")
    output_tokens = _require_int(usage, "completion_tokens")

    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices:
        raise OpenAICompatHTTPError(
            "response contained no choices; an empty completion is a failed call, not an empty string"
        )
    first = choices[0]
    if not isinstance(first, Mapping):
        raise OpenAICompatHTTPError(f"choices[0] is not an object: {type(first).__name__}")
    message = first.get("message")
    content = message.get("content") if isinstance(message, Mapping) else None
    if not isinstance(content, str):
        raise OpenAICompatHTTPError(
            f"choices[0].message.content is not a string (got {type(content).__name__}, "
            f"finish_reason={first.get('finish_reason')!r}); a refusal or tool call is a failed call"
        )

    model = payload.get("model")
    if not isinstance(model, str) or not model:
        raise OpenAICompatHTTPError(
            "response carried no model; without it D-01's one-run-one-model rule cannot be checked"
        )

    return LLMResponse(
        text=content,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        model_id=model,
        provider=provider,
        finish_reason=str(first.get("finish_reason") or "unknown"),
        # Provisional; ``ResponseCache.put`` re-stamps it (same function, same value).
        cache_ref=cache_key(req),
        cached=False,
    )


def retry_after_seconds(headers: Mapping[str, str]) -> float | None:
    """A numeric ``Retry-After`` in seconds, or ``None``.

    Only the delta-seconds form is honoured. The HTTP-date form is ignored (the
    caller falls back to exponential backoff): parsing a server's clock against
    ours adds a skew bug for no gain on these APIs.
    """
    raw = headers.get("retry-after")
    if raw is None:
        return None
    try:
        value = float(raw.strip())
    except ValueError:
        return None
    if not math.isfinite(value) or value < 0:
        return None
    return value


class OpenAICompatProvider:
    """Adapter for one OpenAI-compatible provider.

    Retries only transient failures, inside one logical call, so one
    :meth:`complete` is one rate-limit acquisition and one cost-meter record no
    matter how many HTTP attempts it took (D-02, ADR-010).
    """

    def __init__(
        self,
        name: Provider,
        *,
        base_url: str,
        api_key_env: str,
        api_key: str | None = None,
        client: httpx.Client | None = None,
        max_attempts: int = 4,
        backoff_base_s: float = 1.0,
        max_backoff_s: float = 32.0,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.name: Provider = name
        self._api_keys = (
            [k.strip() for k in api_key.split(",") if k.strip()]
            if api_key is not None
            else _read_api_keys(api_key_env)
        )
        self._current_key_idx = 0
        self._base_url = base_url.rstrip("/")
        self._max_attempts = max(1, max_attempts)
        self._backoff_base_s = backoff_base_s
        self._max_backoff_s = max_backoff_s
        self._sleep = sleep
        self._client = client if client is not None else httpx.Client(timeout=DEFAULT_TIMEOUT)

    def __repr__(self) -> str:
        """Key-free by construction. A provider lands in tracebacks and log lines."""
        return (
            f"{type(self).__name__}(name={self.name!r}, base_url={self._base_url!r}, "
            f"max_attempts={self._max_attempts})"
        )

    def close(self) -> None:
        self._client.close()

    def complete(self, req: LLMRequest) -> LLMResponse:
        if req.provider != self.name:
            # Caught here, before the call, rather than by the client's D-01 check
            # after it: that check would fire correctly but only once quota was spent.
            raise ValueError(f"request is for provider={req.provider!r} but this adapter is {self.name!r}")
        body = build_request_body(req)
        return parse_response(req, self._post(body), self.name)

    def _post(self, body: Mapping[str, Any]) -> Mapping[str, Any]:
        """POST with bounded exponential backoff over transient failures only.

        With several keys, a 429 hands the call to the next key at once. Only when
        every key has answered 429 in a row does the call wait: keys of one account
        share one quota (checked live 2026-09-21), so hopping on would only spend
        the attempt budget without waiting. Hops are free; each wait uses one of
        ``max_attempts`` rounds.
        """
        url = f"{self._base_url}/chat/completions"
        last_error: OpenAICompatHTTPError | None = None
        attempt = 0
        limited_keys = 0  # keys that answered 429 in a row since the last wait

        while True:
            current_key = self._api_keys[self._current_key_idx]
            headers = {"Authorization": f"Bearer {current_key}", "Content-Type": "application/json"}
            retry_after: float | None = None
            try:
                response = self._client.post(url, json=body, headers=headers)
            except httpx.HTTPError as exc:
                # Wrapped, never re-raised: the httpx exception carries the request,
                # whose headers carry the key.
                last_error = OpenAICompatHTTPError(f"transport failure ({type(exc).__name__}): {exc}")
            else:
                if response.status_code == httpx.codes.OK:
                    try:
                        decoded = response.json()
                    except ValueError as exc:
                        raise OpenAICompatHTTPError(f"{self.name} returned a non-JSON 200 body") from exc
                    if not isinstance(decoded, Mapping):
                        raise OpenAICompatHTTPError(f"expected a JSON object, got {type(decoded).__name__}")
                    return decoded
                if response.status_code == 400:
                    # Groq rejects its own truncated JSON with 400 json_validate_failed but
                    # still hands back the generation. Recover it so the caller sees the same
                    # malformed text a 200 would have carried, and counts one parse failure
                    # rather than one transport error.
                    try:
                        payload = response.json()
                    except ValueError:
                        payload = None
                    err_obj = payload.get("error", {}) if isinstance(payload, Mapping) else {}
                    # Baseten sends ``"error": "<text>"``, not an object.
                    if (
                        isinstance(err_obj, Mapping)
                        and err_obj.get("code") == "json_validate_failed"
                        and "failed_generation" in err_obj
                    ):
                        budget = body.get("max_completion_tokens", body.get("max_tokens", 2048))
                        return {
                            "model": body.get("model", "unknown"),
                            "usage": {"prompt_tokens": 0, "completion_tokens": budget},
                            "choices": [
                                {
                                    "message": {"content": err_obj["failed_generation"]},
                                    "finish_reason": "length",
                                }
                            ],
                        }

                error = OpenAICompatHTTPError(
                    f"{self.name} chat/completions returned HTTP {response.status_code}: "
                    f"{self._safe_error_text(response)}"
                )
                if response.status_code not in _RETRYABLE_STATUS:
                    raise error
                last_error = error
                retry_after = retry_after_seconds(response.headers)

                if response.status_code == 429 and len(self._api_keys) > 1:
                    # After a full cycle this lands back on the key limited first,
                    # which has had the longest to recover.
                    self._current_key_idx = (self._current_key_idx + 1) % len(self._api_keys)
                    limited_keys += 1
                    if limited_keys < len(self._api_keys):
                        continue

            limited_keys = 0
            attempt += 1
            if attempt >= self._max_attempts:
                break
            delay = retry_after if retry_after is not None else self._backoff_base_s * (2 ** (attempt - 1))
            self._sleep(min(delay, self._max_backoff_s))

        raise OpenAICompatHTTPError(
            f"giving up after {self._max_attempts} attempt(s); last failure: {last_error}"
        )

    def _safe_error_text(self, response: httpx.Response) -> str:
        """A bounded, key-redacted slice of the error body."""
        try:
            text = response.text[:_MAX_ERROR_BODY_CHARS]
        except (UnicodeDecodeError, httpx.HTTPError):  # pragma: no cover - defensive
            return "<unreadable body>"
        for key in self._api_keys:
            text = text.replace(key, "<redacted>")
        return text


def _read_api_keys(env_var: str) -> list[str]:
    """Read keys from the environment (comma-separated), loading ``.env`` first. Never from config (§12.4)."""
    load_dotenv()
    keys_str = os.environ.get(env_var, "").strip()
    if not keys_str:
        raise MissingAPIKeyError(
            f"{env_var} is not set. Copy .env.example to .env and fill it in; "
            f"never put a key in configs/ (it would be committed)."
        )
    return [k.strip() for k in keys_str.split(",") if k.strip()]
