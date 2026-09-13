"""Unit tests for the LLM client layer. No network, no ``live`` marker.

The cache / cost / rate-limit collaborators are represented by local fakes
rather than the real classes. The point of these tests is the *ordering* inside
:meth:`CachedLLMClient.complete` — which collaborator is touched, and which is
deliberately not — and a fake makes "the limiter was never called" a direct
assertion instead of an inference from a counter.
"""

from __future__ import annotations

from typing import Any

import httpx
import pytest

from verikg.common.cache import cache_key
from verikg.common.llm import (
    CachedLLMClient,
    LLMProvider,
    ModelMismatchError,
    looks_like_json,
    needs_repair,
)
from verikg.common.llm_types import LLMRequest, LLMResponse
from verikg.common.providers.gemini import (
    DEFAULT_BASE_URL,
    GeminiHTTPError,
    GeminiProvider,
    MissingUsageMetadataError,
    build_request_body,
)
from verikg.common.providers.stub import StubProvider

SCHEMA: dict[str, object] = {
    "type": "object",
    "properties": {"subject": {"type": "string"}},
    "required": ["subject"],
}


def make_request(**overrides: Any) -> LLMRequest:
    fields: dict[str, Any] = {
        "provider": "stub",
        "model_id": "stub-1.0",
        "prompt_text": "Extract triples from: aspirin treats headache.",
    }
    fields.update(overrides)
    return LLMRequest(**fields)


def make_response(req: LLMRequest, **overrides: Any) -> LLMResponse:
    fields: dict[str, Any] = {
        "text": "ok",
        "input_tokens": 11,
        "output_tokens": 3,
        "model_id": req.model_id,
        "provider": req.provider,
        "finish_reason": "stop",
        "cache_ref": cache_key(req),
    }
    fields.update(overrides)
    return LLMResponse(**fields)


# --------------------------------------------------------------------------- #
# Fakes. Signatures mirror the real collaborators exactly.
# --------------------------------------------------------------------------- #
class FakeCache:
    def __init__(self, stored: LLMResponse | None = None) -> None:
        self._stored = stored
        self.hits = 0
        self.misses = 0
        self.put_calls: list[tuple[LLMRequest, LLMResponse]] = []

    def get(self, req: LLMRequest) -> LLMResponse | None:
        if self._stored is None:
            self.misses += 1
            return None
        self.hits += 1
        return self._stored.model_copy(update={"cached": True})

    def put(self, req: LLMRequest, resp: LLMResponse) -> LLMResponse:
        self.put_calls.append((req, resp))
        return resp.model_copy(update={"cache_ref": cache_key(req)})


class FakeMeter:
    def __init__(self) -> None:
        self.recorded: list[LLMResponse] = []

    def record(self, resp: LLMResponse) -> None:
        self.recorded.append(resp)


class FakeLimiter:
    def __init__(self) -> None:
        self.acquires = 0

    def acquire(self) -> None:
        self.acquires += 1


class RecordingProvider:
    name = "stub"

    def __init__(self, response: LLMResponse) -> None:
        self._response = response
        self.calls: list[LLMRequest] = []

    def complete(self, req: LLMRequest) -> LLMResponse:
        self.calls.append(req)
        return self._response


def build_client(
    provider: LLMProvider,
    cache: FakeCache | None = None,
    meter: FakeMeter | None = None,
    limiter: FakeLimiter | None = None,
) -> CachedLLMClient:
    # The fakes are structurally compatible; mypy sees the real protocol types.
    return CachedLLMClient(provider, cache, meter, limiter)  # type: ignore[arg-type]


# --------------------------------------------------------------------------- #
# CachedLLMClient ordering
# --------------------------------------------------------------------------- #
def test_cache_hit_never_touches_provider_or_limiter() -> None:
    """D-04: a cached call must not consume free-tier quota. That is the point."""
    req = make_request()
    cache = FakeCache(stored=make_response(req))
    provider = RecordingProvider(make_response(req))
    meter, limiter = FakeMeter(), FakeLimiter()

    resp = build_client(provider, cache, meter, limiter).complete(req)

    assert resp.cached is True
    assert provider.calls == []
    assert limiter.acquires == 0
    assert cache.put_calls == []
    assert [r.cached for r in meter.recorded] == [True]


def test_cache_miss_acquires_once_calls_once_stores_once_records_once() -> None:
    req = make_request()
    cache = FakeCache(stored=None)
    provider = RecordingProvider(make_response(req))
    meter, limiter = FakeMeter(), FakeLimiter()

    resp = build_client(provider, cache, meter, limiter).complete(req)

    assert limiter.acquires == 1
    assert len(provider.calls) == 1
    assert len(cache.put_calls) == 1
    assert len(meter.recorded) == 1
    assert resp.cached is False
    assert resp.cache_ref == cache_key(req)


def test_client_works_with_every_collaborator_absent() -> None:
    """The ``--no-cache``, unmetered path is the same code path (ADR-009)."""
    req = make_request()
    provider = RecordingProvider(make_response(req))
    assert build_client(provider).complete(req).text == "ok"


def test_model_mismatch_raises() -> None:
    """D-01's one unbreakable rule: one run = one model."""
    req = make_request(model_id="gemini-2.5-flash-001")
    provider = RecordingProvider(make_response(req, model_id="gemini-2.5-flash-002"))
    with pytest.raises(ModelMismatchError, match="one model"):
        build_client(provider).complete(req)


def test_model_mismatch_is_not_written_to_cache() -> None:
    """A contaminated response must not survive into every later run."""
    req = make_request(model_id="gemini-2.5-flash-001")
    cache = FakeCache(stored=None)
    provider = RecordingProvider(make_response(req, model_id="gemini-2.5-flash-latest"))
    with pytest.raises(ModelMismatchError):
        build_client(provider, cache).complete(req)
    assert cache.put_calls == []


def test_mismatched_cache_entry_raises() -> None:
    """A corrupt cache breaks D-01 just as thoroughly as a live substitution."""
    req = make_request(model_id="gemini-2.5-flash-001")
    cache = FakeCache(stored=make_response(req, model_id="gemini-2.5-flash-002"))
    with pytest.raises(ModelMismatchError):
        build_client(RecordingProvider(make_response(req)), cache).complete(req)


def test_provider_mismatch_raises() -> None:
    req = make_request(provider="gemini", model_id="gemini-2.5-flash-001")
    provider = RecordingProvider(make_response(req, provider="nvidia"))
    with pytest.raises(ModelMismatchError, match="provider"):
        build_client(provider).complete(req)


# --------------------------------------------------------------------------- #
# D-06 repair seam
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ('{"a": 1}', True),
        ("  [1, 2]  ", True),
        ("Here is the JSON: {}", False),
        ("42", False),  # legal JSON, but never a schema-shaped document
        ("null", False),
        ("", False),
    ],
)
def test_looks_like_json(text: str, expected: bool) -> None:
    assert looks_like_json(text) is expected


def test_needs_repair_only_when_json_was_forced() -> None:
    forced = make_request(response_format=SCHEMA)
    free = make_request()
    assert needs_repair(forced, make_response(forced, text="not json")) is True
    assert needs_repair(forced, make_response(forced, text='{"subject": "aspirin"}')) is False
    # Free text was never promised to be JSON, so it can never be MALFORMED here.
    assert needs_repair(free, make_response(free, text="not json")) is False


# --------------------------------------------------------------------------- #
# StubProvider
# --------------------------------------------------------------------------- #
def test_stub_is_deterministic() -> None:
    req = make_request()
    provider = StubProvider()
    assert provider.complete(req).model_dump() == provider.complete(req).model_dump()


def test_stub_differs_across_requests_and_returns_json_when_forced() -> None:
    plain = StubProvider().complete(make_request())
    forced = StubProvider().complete(make_request(response_format=SCHEMA))
    assert plain.text != forced.text
    assert looks_like_json(forced.text)
    assert not looks_like_json(plain.text)


def test_stub_token_counts_are_positive_and_derived_from_text() -> None:
    short = StubProvider().complete(make_request(prompt_text="hi"))
    long = StubProvider().complete(make_request(prompt_text="hi " * 500))
    assert short.input_tokens >= 1
    assert long.input_tokens > short.input_tokens


def test_stub_accepts_a_custom_responder() -> None:
    provider = StubProvider(responder=lambda req: f"<<{req.prompt_text}>>")
    assert provider.complete(make_request(prompt_text="x")).text == "<<x>>"


# --------------------------------------------------------------------------- #
# Gemini: request construction
# --------------------------------------------------------------------------- #
def gemini_request(**overrides: Any) -> LLMRequest:
    return make_request(provider="gemini", model_id="gemini-2.5-flash-001", **overrides)


def ok_payload(model_version: str = "gemini-2.5-flash-001", **usage: int) -> dict[str, Any]:
    counts = {"promptTokenCount": 137, "candidatesTokenCount": 42}
    counts.update(usage)
    return {
        "candidates": [
            {
                "content": {"role": "model", "parts": [{"text": '{"subject": "aspirin"}'}]},
                "finishReason": "STOP",
            }
        ],
        "usageMetadata": counts,
        "modelVersion": model_version,
    }


def test_build_request_body_without_response_format() -> None:
    body = build_request_body(gemini_request(temperature=0.0, max_tokens=2048))
    assert body["contents"] == [
        {"role": "user", "parts": [{"text": "Extract triples from: aspirin treats headache."}]}
    ]
    config = body["generationConfig"]
    assert config["temperature"] == 0.0
    assert config["maxOutputTokens"] == 2048
    # D-06 off: neither field may appear, or the model is silently constrained.
    assert "responseMimeType" not in config
    assert "responseSchema" not in config
    assert "systemInstruction" not in body
    assert "topP" not in config


def test_build_request_body_with_response_format() -> None:
    body = build_request_body(
        gemini_request(response_format=SCHEMA, system_prompt="You extract triples.", top_p=0.9)
    )
    config = body["generationConfig"]
    assert config["responseMimeType"] == "application/json"
    assert config["responseSchema"] == SCHEMA
    assert config["topP"] == 0.9
    assert body["systemInstruction"] == {"parts": [{"text": "You extract triples."}]}


def test_build_request_body_omits_thinking_and_seed_by_default() -> None:
    """Unset means provider default; sending a value would silently change the budget."""
    config = build_request_body(gemini_request())["generationConfig"]
    assert "thinkingConfig" not in config
    assert "seed" not in config


def test_build_request_body_with_thinking_level_and_seed() -> None:
    config = build_request_body(gemini_request(thinking_level="minimal", seed=42))["generationConfig"]
    assert config["thinkingConfig"] == {"thinkingLevel": "minimal"}
    assert config["seed"] == 42


def test_seed_zero_is_sent_not_dropped() -> None:
    """0 is a real seed; a truthiness check would quietly drop it."""
    assert build_request_body(gemini_request(seed=0))["generationConfig"]["seed"] == 0


def test_request_targets_the_generate_content_endpoint_with_a_header_key() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=ok_payload())

    provider = GeminiProvider(api_key="SECRET", client=httpx.Client(transport=httpx.MockTransport(handler)))
    provider.complete(gemini_request())

    assert str(seen[0].url) == f"{DEFAULT_BASE_URL}/models/gemini-2.5-flash-001:generateContent"
    assert seen[0].headers["x-goog-api-key"] == "SECRET"
    # The key must never reach the URL: URLs land in logs and exception strings.
    assert "SECRET" not in str(seen[0].url)


# --------------------------------------------------------------------------- #
# Gemini: response parsing
# --------------------------------------------------------------------------- #
def gemini_provider(handler: Any, **kwargs: Any) -> GeminiProvider:
    kwargs.setdefault("api_key", "SECRET")
    kwargs.setdefault("sleep", lambda _seconds: None)
    return GeminiProvider(client=httpx.Client(transport=httpx.MockTransport(handler)), **kwargs)


def test_parses_real_token_counts_and_reported_model() -> None:
    provider = gemini_provider(lambda request: httpx.Response(200, json=ok_payload()))
    resp = provider.complete(gemini_request())
    assert (resp.input_tokens, resp.output_tokens) == (137, 42)
    assert resp.model_id == "gemini-2.5-flash-001"
    assert resp.provider == "gemini"
    assert resp.finish_reason == "STOP"
    assert resp.cached is False


def test_thinking_tokens_are_added_to_output_tokens() -> None:
    """They are reported separately by the API and billed as output tokens (D-02)."""
    payload = ok_payload(thoughtsTokenCount=100)
    provider = gemini_provider(lambda request: httpx.Response(200, json=payload))
    assert provider.complete(gemini_request()).output_tokens == 142


def test_missing_usage_metadata_raises() -> None:
    payload = ok_payload()
    del payload["usageMetadata"]
    provider = gemini_provider(lambda request: httpx.Response(200, json=payload))
    with pytest.raises(MissingUsageMetadataError):
        provider.complete(gemini_request())


def test_partial_usage_metadata_raises_rather_than_defaulting_to_zero() -> None:
    payload = ok_payload()
    del payload["usageMetadata"]["candidatesTokenCount"]
    provider = gemini_provider(lambda request: httpx.Response(200, json=payload))
    with pytest.raises(MissingUsageMetadataError, match="candidatesTokenCount"):
        provider.complete(gemini_request())


def test_missing_model_version_raises() -> None:
    payload = ok_payload()
    del payload["modelVersion"]
    provider = gemini_provider(lambda request: httpx.Response(200, json=payload))
    with pytest.raises(GeminiHTTPError, match="modelVersion"):
        provider.complete(gemini_request())


def test_blocked_completion_with_no_candidates_raises() -> None:
    payload = ok_payload()
    payload["candidates"] = []
    provider = gemini_provider(lambda request: httpx.Response(200, json=payload))
    with pytest.raises(GeminiHTTPError, match="no candidates"):
        provider.complete(gemini_request())


def test_reported_model_flows_through_to_the_mismatch_check() -> None:
    """An aliased snapshot is exactly how "one run = one model" breaks quietly."""
    provider = gemini_provider(
        lambda request: httpx.Response(200, json=ok_payload(model_version="gemini-2.5-flash-002"))
    )
    with pytest.raises(ModelMismatchError):
        CachedLLMClient(provider).complete(gemini_request())


# --------------------------------------------------------------------------- #
# Gemini: retries
# --------------------------------------------------------------------------- #
def test_429_is_retried_then_succeeds() -> None:
    attempts: list[int] = []
    slept: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(1)
        if len(attempts) < 3:
            return httpx.Response(429, text="quota exhausted")
        return httpx.Response(200, json=ok_payload())

    provider = gemini_provider(handler, sleep=slept.append, backoff_base_s=1.0)
    assert provider.complete(gemini_request()).input_tokens == 137
    assert len(attempts) == 3
    assert slept == [1.0, 2.0]  # bounded exponential backoff


def google_429(**error: Any) -> httpx.Response:
    """A free-tier quota error shaped like the one measured on 2026-09-14."""
    return httpx.Response(429, json={"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", **error}})


RETRY_INFO = "type.googleapis.com/google.rpc.RetryInfo"


def test_429_waits_as_long_as_google_asks() -> None:
    """Exponential 1+2+4 s never outlasts a ~50 s free-tier window; the stated delay does."""
    slept: list[float] = []
    responses = iter(
        [
            google_429(message="Quota exceeded.", details=[{"@type": RETRY_INFO, "retryDelay": "50s"}]),
            httpx.Response(200, json=ok_payload()),
        ]
    )
    provider = gemini_provider(lambda request: next(responses), sleep=slept.append)
    assert provider.complete(gemini_request()).input_tokens == 137
    assert slept == [51.0]  # stated delay plus the 1 s margin


def test_retry_delay_falls_back_to_the_error_message() -> None:
    slept: list[float] = []
    responses = iter(
        [
            google_429(
                message="Quota exceeded for metric: free_tier_requests, limit: 5. Please retry in 12.5s."
            ),
            httpx.Response(200, json=ok_payload()),
        ]
    )
    provider = gemini_provider(lambda request: next(responses), sleep=slept.append)
    provider.complete(gemini_request())
    assert slept == [13.5]


def test_server_retry_delay_is_capped() -> None:
    """A pathological hint must not stall an unattended run for an hour."""
    slept: list[float] = []
    responses = iter(
        [
            google_429(details=[{"@type": RETRY_INFO, "retryDelay": "3600s"}]),
            httpx.Response(200, json=ok_payload()),
        ]
    )
    provider = gemini_provider(lambda request: next(responses), sleep=slept.append, max_server_delay_s=90.0)
    provider.complete(gemini_request())
    assert slept == [90.0]


def test_400_is_not_retried() -> None:
    attempts: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(1)
        return httpx.Response(400, text="invalid responseSchema")

    with pytest.raises(GeminiHTTPError, match="HTTP 400"):
        gemini_provider(handler).complete(gemini_request())
    assert len(attempts) == 1


def test_retries_are_bounded_and_then_give_up() -> None:
    attempts: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(1)
        return httpx.Response(503, text="unavailable")

    with pytest.raises(GeminiHTTPError, match="giving up after 3"):
        gemini_provider(handler, max_attempts=3).complete(gemini_request())
    assert len(attempts) == 3


def test_transport_errors_are_retried_and_wrapped() -> None:
    attempts: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(1)
        raise httpx.ConnectTimeout("read timed out")

    with pytest.raises(GeminiHTTPError, match="ConnectTimeout"):
        gemini_provider(handler, max_attempts=2).complete(gemini_request())
    assert len(attempts) == 2


def test_a_retried_429_costs_the_meter_exactly_one_call() -> None:
    """ADR-010: HTTP attempts are not calls. Three 429s are not three calls."""
    attempts: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(1)
        return httpx.Response(429 if len(attempts) < 3 else 200, json=ok_payload())

    meter, limiter = FakeMeter(), FakeLimiter()
    client = build_client(gemini_provider(handler), None, meter, limiter)
    client.complete(gemini_request())

    assert len(attempts) == 3
    assert len(meter.recorded) == 1
    assert limiter.acquires == 1


# --------------------------------------------------------------------------- #
# Secrets
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("status", [400, 401, 403, 429, 500])
def test_api_key_never_appears_in_a_raised_exception(status: int) -> None:
    key = "AIzaSyTOTALLY-NOT-A-REAL-KEY"

    def handler(request: httpx.Request) -> httpx.Response:
        # Worst case, and the reason the redaction exists: the server echoes the
        # key straight back inside its error body.
        return httpx.Response(status, text=f"PERMISSION_DENIED for API key {key}")

    provider = GeminiProvider(
        api_key=key,
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        max_attempts=2,
        sleep=lambda _seconds: None,
    )
    with pytest.raises(GeminiHTTPError) as excinfo:
        provider.complete(gemini_request())
    assert key not in str(excinfo.value)
    assert key not in repr(excinfo.value)
    assert key not in repr(provider)


def test_transport_exception_string_does_not_carry_the_key() -> None:
    key = "AIzaSyTOTALLY-NOT-A-REAL-KEY"

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout", request=request)

    provider = GeminiProvider(
        api_key=key,
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        max_attempts=1,
    )
    with pytest.raises(GeminiHTTPError) as excinfo:
        provider.complete(gemini_request())
    assert key not in str(excinfo.value)
