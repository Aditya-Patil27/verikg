"""Google AI Studio (Gemini) adapter over raw ``httpx`` (D-01, D-06).

Deliberately no ``google-genai`` SDK: the whole surface used here is one POST,
and a hand-written adapter is auditable line by line — which matters, because
two of the fields it parses (``promptTokenCount``, ``candidatesTokenCount``) are
the paper's cost numbers under D-02.

**Endpoint and field names** (verified 2026-08-20 against the live Gemini API
reference, ``ai.google.dev/api/generate-content`` and the structured-output and
thinking guides):

    POST https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent
    header: x-goog-api-key: <key>

    request : contents[].parts[].text, systemInstruction.parts[].text,
              generationConfig.{temperature,maxOutputTokens,topP,seed,
                                responseMimeType,responseSchema,
                                thinkingConfig.thinkingLevel}
    response: candidates[].content.parts[].text, candidates[].finishReason,
              usageMetadata.{promptTokenCount,candidatesTokenCount,
                             thoughtsTokenCount}, modelVersion

The key travels in a header, never in the ``?key=`` query parameter that older
examples show. A URL ends up in exception strings, connection logs and proxy
access logs; a header does not.
"""

from __future__ import annotations

import os
import re
import time
from collections.abc import Callable, Mapping
from typing import Any, Final

import httpx
from dotenv import load_dotenv

from verikg.common.cache import cache_key
from verikg.common.llm_types import LLMRequest, LLMResponse, Provider

__all__ = [
    "DEFAULT_BASE_URL",
    "DEFAULT_TIMEOUT",
    "GeminiError",
    "GeminiHTTPError",
    "GeminiProvider",
    "MissingAPIKeyError",
    "MissingUsageMetadataError",
    "build_request_body",
    "parse_response",
]

_MAX_ERROR_BODY_CHARS: Final[int] = 500

DEFAULT_BASE_URL: Final[str] = "https://generativelanguage.googleapis.com/v1beta"

API_KEY_ENV_VAR: Final[str] = "GEMINI_API_KEY"

#: Explicit connect/read timeouts. A run under D-04 spans days and is unattended
#: overnight; a socket that hangs instead of failing turns a rate-limit blip into
#: a silent stall that costs a whole day of quota that was never spent.
DEFAULT_TIMEOUT: Final[httpx.Timeout] = httpx.Timeout(connect=10.0, read=120.0, write=30.0, pool=10.0)

#: 429 = free-tier quota, 5xx = their side. Everything else in 4xx is a request
#: that will fail identically forever (bad key, bad schema, unknown model), so
#: retrying it only burns wall-clock and, for 429-adjacent codes, more quota.
_RETRYABLE_STATUS: Final[frozenset[int]] = frozenset({408, 429, 500, 502, 503, 504})


class GeminiError(RuntimeError):
    """Base class for every failure this adapter raises.

    Every subclass is constructed from fields we chose. The API key is never one
    of them, and ``httpx`` exceptions are never re-raised unwrapped, because
    their ``repr`` carries the request — see :meth:`GeminiProvider._post`.
    """


class MissingAPIKeyError(GeminiError):
    """``GEMINI_API_KEY`` is not set in the environment or ``.env``."""


class GeminiHTTPError(GeminiError):
    """The API returned an error status, or every retry was used up."""


class MissingUsageMetadataError(GeminiError):
    """The response carried no token counts (D-02).

    Raised rather than defaulted to zero. Zero tokens is a *claim* — that the
    call was free — and it would flow straight into the cost meter, into
    ``results.json`` and into the paper's cost-per-recovered-triple headline
    without anything failing.
    """


def build_request_body(req: LLMRequest) -> dict[str, Any]:
    """Translate an :class:`LLMRequest` into a ``generateContent`` body.

    Pure and public so the wire format can be asserted directly in a unit test —
    a request-shape regression is otherwise only visible as a live 400.
    """
    generation_config: dict[str, Any] = {
        "temperature": req.temperature,
        "maxOutputTokens": req.max_tokens,
    }
    if req.top_p is not None:
        generation_config["topP"] = req.top_p
    if req.seed is not None:
        generation_config["seed"] = req.seed
    if req.thinking_level is not None:
        # Lower-case value, as the thinking guide's REST examples spell it. Not
        # every model accepts every level (some Flash models bottom out at
        # "low"); an unsupported one is a 400, which is not retried and fails
        # loudly rather than silently thinking at a different budget.
        generation_config["thinkingConfig"] = {"thinkingLevel": req.thinking_level}
    if req.response_format is not None:
        # D-06: schema-constrained decoding. Both fields are required — the MIME
        # type alone yields JSON of any shape, the schema alone is ignored.
        generation_config["responseMimeType"] = "application/json"
        generation_config["responseSchema"] = req.response_format

    body: dict[str, Any] = {
        "contents": [{"role": "user", "parts": [{"text": req.prompt_text}]}],
        "generationConfig": generation_config,
    }
    if req.system_prompt is not None:
        body["systemInstruction"] = {"parts": [{"text": req.system_prompt}]}
    return body


def _require_int(usage: Mapping[str, Any], field: str) -> int:
    value = usage.get(field)
    if not isinstance(value, int) or isinstance(value, bool):
        raise MissingUsageMetadataError(
            f"usageMetadata.{field} missing or not an integer (got {value!r}). "
            f"Token counts are the cost unit (D-02) and must never be guessed."
        )
    return value


def parse_response(req: LLMRequest, payload: Mapping[str, Any]) -> LLMResponse:
    """Turn a ``generateContent`` payload into an :class:`LLMResponse`.

    ``model_id`` comes from the API's own ``modelVersion``, not from the request.
    Reporting back what we asked for would make the D-01 mismatch check in
    :class:`~verikg.common.llm.CachedLLMClient` tautologically true and hide the
    exact failure it exists to catch.
    """
    usage = payload.get("usageMetadata")
    if not isinstance(usage, Mapping):
        raise MissingUsageMetadataError(
            "response carried no usageMetadata block; refusing to record 0 tokens (D-02)"
        )
    input_tokens = _require_int(usage, "promptTokenCount")
    output_tokens = _require_int(usage, "candidatesTokenCount")
    # Thinking tokens are reported separately and billed as output tokens. Absent
    # entirely on non-thinking models, so 0 here is a fact, not a guess.
    thoughts = usage.get("thoughtsTokenCount")
    if isinstance(thoughts, int) and not isinstance(thoughts, bool):
        output_tokens += thoughts

    candidates = payload.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        raise GeminiHTTPError(
            f"response contained no candidates (promptFeedback={payload.get('promptFeedback')!r}); "
            f"a blocked or empty completion is a failed call, not an empty string"
        )
    first = candidates[0]
    if not isinstance(first, Mapping):
        raise GeminiHTTPError(f"candidates[0] is not an object: {type(first).__name__}")

    content = first.get("content")
    parts = content.get("parts", []) if isinstance(content, Mapping) else []
    text = "".join(
        str(part["text"]) for part in parts if isinstance(part, Mapping) and isinstance(part.get("text"), str)
    )

    model_version = payload.get("modelVersion")
    if not isinstance(model_version, str) or not model_version:
        raise GeminiHTTPError(
            "response carried no modelVersion; without it D-01's one-run-one-model "
            "rule cannot be checked and the run is unverifiable"
        )

    return LLMResponse(
        text=text,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        model_id=model_version,
        provider="gemini",
        finish_reason=str(first.get("finishReason", "UNKNOWN")),
        # Provisional: ``ResponseCache.put`` re-stamps this with the authoritative
        # value. Computed from the same function the cache uses, so the two agree
        # even on the ``--no-cache`` path where nothing re-stamps it.
        cache_ref=cache_key(req),
        cached=False,
    )


#: Fallback when a 429 carries no structured RetryInfo: the human message reads
#: "... Please retry in 50.019849836s."
_RETRY_IN_MESSAGE: Final[re.Pattern[str]] = re.compile(r"retry in ([0-9]+(?:\.[0-9]+)?)s", re.IGNORECASE)

#: Added to the server's stated wait. Retrying exactly at the window edge races
#: the server's own clock and earns a second 429.
_SERVER_DELAY_MARGIN_S: Final[float] = 1.0


def _retry_delay_seconds(response: httpx.Response) -> float | None:
    """How long Google asked us to wait before retrying, or ``None`` if it didn't say.

    A free-tier 429 states its window twice: a ``google.rpc.RetryInfo`` entry in
    ``error.details`` (``"retryDelay": "50s"``) and the human-readable message.
    The structured field is read first. Measured 2026-09-14: ``gemini-3.6-flash``
    allows 5 requests/minute and asked for ~50 s, which the plain exponential
    backoff (1+2+4 s) never waited out — the run died on its 7th call.
    """
    try:
        payload = response.json()
    except ValueError:
        return None
    error = payload.get("error") if isinstance(payload, Mapping) else None
    if not isinstance(error, Mapping):
        return None
    details = error.get("details")
    if isinstance(details, list):
        for item in details:
            if not (
                isinstance(item, Mapping) and str(item.get("@type", "")).endswith("google.rpc.RetryInfo")
            ):
                continue
            delay = item.get("retryDelay")
            if isinstance(delay, str) and delay.endswith("s"):
                try:
                    return max(0.0, float(delay[:-1]))
                except ValueError:
                    pass
    message = error.get("message")
    if isinstance(message, str):
        found = _RETRY_IN_MESSAGE.search(message)
        if found:
            return float(found.group(1))
    return None


class GeminiProvider:
    """Gemini AI Studio adapter.

    Retries only *transient* failures, and does so inside a single logical call,
    so one :meth:`complete` is one rate-limit acquisition and one cost-meter
    record regardless of how many HTTP attempts it took. A 429 retried three
    times must not appear in the cost report as three calls (D-02, ADR-010).
    """

    name: Provider = "gemini"

    def __init__(
        self,
        *,
        api_key: str | None = None,
        client: httpx.Client | None = None,
        base_url: str = DEFAULT_BASE_URL,
        max_attempts: int = 4,
        backoff_base_s: float = 1.0,
        max_backoff_s: float = 32.0,
        max_server_delay_s: float = 120.0,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._api_key = api_key if api_key is not None else _read_api_key()
        self._base_url = base_url.rstrip("/")
        self._max_attempts = max(1, max_attempts)
        self._backoff_base_s = backoff_base_s
        self._max_backoff_s = max_backoff_s
        self._max_server_delay_s = max_server_delay_s
        self._sleep = sleep
        self._client = client if client is not None else httpx.Client(timeout=DEFAULT_TIMEOUT)

    def __repr__(self) -> str:
        """Key-free by construction. A provider lands in tracebacks and log lines."""
        return f"{type(self).__name__}(base_url={self._base_url!r}, max_attempts={self._max_attempts})"

    def close(self) -> None:
        self._client.close()

    def complete(self, req: LLMRequest) -> LLMResponse:
        payload = self._post(req)
        return parse_response(req, payload)

    def _url(self, model_id: str) -> str:
        return f"{self._base_url}/models/{model_id}:generateContent"

    def _post(self, req: LLMRequest) -> Mapping[str, Any]:
        """POST with bounded backoff over transient failures only.

        When a retryable response states how long to wait, that wait (plus a small
        margin, capped at ``max_server_delay_s``) replaces the exponential backoff:
        retrying sooner only earns another 429, which may itself count as a request.
        """
        body = build_request_body(req)
        headers = {"x-goog-api-key": self._api_key, "Content-Type": "application/json"}
        last_error: GeminiHTTPError | None = None

        for attempt in range(self._max_attempts):
            server_delay: float | None = None
            try:
                response = self._client.post(self._url(req.model_id), json=body, headers=headers)
            except httpx.HTTPError as exc:
                # Wrapped, never re-raised: an httpx exception's string includes
                # the request, and future maintainers may move the key into the
                # URL. Only ``type`` and the message text escape.
                last_error = GeminiHTTPError(f"transport failure ({type(exc).__name__}): {exc}")
            else:
                if response.status_code == httpx.codes.OK:
                    decoded = response.json()
                    if not isinstance(decoded, Mapping):
                        raise GeminiHTTPError(f"expected a JSON object, got {type(decoded).__name__}")
                    return decoded
                error = GeminiHTTPError(
                    f"generateContent returned HTTP {response.status_code}: {self._safe_error_text(response)}"
                )
                if response.status_code not in _RETRYABLE_STATUS:
                    # A 400 means a malformed request, a 401/403 a bad key, a 404
                    # an unknown model. Every retry produces the identical error
                    # and, on quota-adjacent endpoints, may still be counted.
                    raise error
                last_error = error
                server_delay = _retry_delay_seconds(response)

            if attempt + 1 < self._max_attempts:
                if server_delay is not None:
                    self._sleep(min(server_delay + _SERVER_DELAY_MARGIN_S, self._max_server_delay_s))
                else:
                    self._sleep(min(self._backoff_base_s * (2**attempt), self._max_backoff_s))

        raise GeminiHTTPError(f"giving up after {self._max_attempts} attempt(s); last failure: {last_error}")

    def _safe_error_text(self, response: httpx.Response) -> str:
        """A bounded, key-redacted slice of the error body.

        Google's error bodies do not echo the key back today. Redacting anyway
        is two lines, and the alternative failure — a key pasted into a run log
        that then gets shared in a review — is not recoverable by editing the
        log afterwards. The cap also stops a stray HTML error page flooding a log.
        """
        try:
            text = response.text[:_MAX_ERROR_BODY_CHARS]
        except (UnicodeDecodeError, httpx.HTTPError):  # pragma: no cover - defensive
            return "<unreadable body>"
        return text.replace(self._api_key, "<redacted>")


def _read_api_key() -> str:
    """Read the key from the environment, loading ``.env`` first (§12.4).

    Never from a config file: configs are committed and composed into a run's
    ``config_hash``, so a key placed in one is a key published to git history.
    """
    load_dotenv()
    key = os.environ.get(API_KEY_ENV_VAR, "").strip()
    if not key:
        raise MissingAPIKeyError(
            f"{API_KEY_ENV_VAR} is not set. Copy .env.example to .env and fill it in; "
            f"never put a key in configs/ (it would be committed)."
        )
    return key
