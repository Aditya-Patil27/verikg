"""Unit tests for the OpenAI-compatible adapter (Groq, OpenRouter, NVIDIA NIM) and the factory.

No network: every HTTP exchange goes through ``httpx.MockTransport``.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import httpx
import pytest

from verikg.common.llm import CachedLLMClient, ModelMismatchError
from verikg.common.llm_types import LLMRequest
from verikg.common.providers import (
    GeminiProvider,
    OpenAICompatProvider,
    StubProvider,
    make_provider,
    openai_compat,
)
from verikg.common.providers.openai_compat import (
    ENDPOINTS,
    MissingAPIKeyError,
    MissingUsageError,
    OpenAICompatHTTPError,
    build_request_body,
    openapi_to_json_schema,
    retry_after_seconds,
)
from verikg.extract.agent import EXTRACTION_SCHEMA

KEY = "gsk_TOTALLY-NOT-A-REAL-KEY"  # nosemgrep: generic-api-key
MODEL = "openai/gpt-oss-120b"


def groq_request(**overrides: Any) -> LLMRequest:
    fields: dict[str, Any] = {
        "provider": "groq",
        "model_id": MODEL,
        "prompt_text": "Extract triples from: aspirin treats headache.",
    }
    fields.update(overrides)
    return LLMRequest(**fields)


def ok_payload(model: str = MODEL, **usage: Any) -> dict[str, Any]:
    counts: dict[str, Any] = {"prompt_tokens": 137, "completion_tokens": 42}
    counts.update(usage)
    return {
        "choices": [
            {"message": {"role": "assistant", "content": '{"triples": []}'}, "finish_reason": "stop"}
        ],
        "usage": counts,
        "model": model,
    }


def provider(handler: Any, name: Any = "groq", **kwargs: Any) -> OpenAICompatProvider:
    kwargs.setdefault("api_key", KEY)
    kwargs.setdefault("sleep", lambda _seconds: None)
    base_url, env = ENDPOINTS[name]
    return OpenAICompatProvider(
        name,
        base_url=base_url,
        api_key_env=env,
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        **kwargs,
    )


def walk(node: Any) -> Iterator[dict[str, Any]]:
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from walk(value)


# --------------------------------------------------------------------------- #
# Schema conversion
# --------------------------------------------------------------------------- #
def test_converter_makes_extraction_schema_strict() -> None:
    converted = openapi_to_json_schema(EXTRACTION_SCHEMA)
    assert converted["type"] == "object"
    objects = [n for n in walk(converted) if n.get("type") in ("object", ["object", "null"])]
    assert len(objects) == 5  # root, triple, subject, predicate, object
    for obj in objects:
        assert obj["additionalProperties"] is False
        assert obj["required"] == list(obj["properties"])
    for node in walk(converted):
        assert "nullable" not in node
        t = node.get("type")
        if isinstance(t, str):
            assert t == t.lower()
    triple = converted["properties"]["triples"]["items"]
    assert triple["properties"]["subject"]["properties"]["type"]["type"] == ["string", "null"]
    assert triple["properties"]["span_text"]["type"] == "string"


def test_converter_does_not_mutate_its_input() -> None:
    before = repr(EXTRACTION_SCHEMA)
    openapi_to_json_schema(EXTRACTION_SCHEMA)
    assert repr(EXTRACTION_SCHEMA) == before


def test_converter_turns_optional_into_nullable_and_handles_enums() -> None:
    schema = {
        "type": "OBJECT",
        "properties": {
            "must": {"type": "STRING"},
            "maybe": {"type": "INTEGER"},
            "label": {"type": "STRING", "enum": ["a", "b"], "nullable": True},
        },
        "required": ["must"],
        "propertyOrdering": ["must", "maybe", "label"],
    }
    converted = openapi_to_json_schema(schema)
    assert converted["required"] == ["must", "maybe", "label"]
    assert converted["properties"]["must"]["type"] == "string"
    assert converted["properties"]["maybe"]["type"] == ["integer", "null"]
    assert converted["properties"]["label"] == {"type": ["string", "null"], "enum": ["a", "b", None]}
    assert "propertyOrdering" not in converted


# --------------------------------------------------------------------------- #
# Request construction
# --------------------------------------------------------------------------- #
def test_body_minimal_shape() -> None:
    body = build_request_body(groq_request())
    assert body == {
        "model": MODEL,
        "messages": [{"role": "user", "content": "Extract triples from: aspirin treats headache."}],
        "temperature": 0.0,
        "max_tokens": 2048,
    }


def test_body_full_shape_with_strict_schema_seed_and_reasoning() -> None:
    body = build_request_body(
        groq_request(
            system_prompt="You extract triples.",
            top_p=0.9,
            seed=0,
            thinking_level="minimal",
            response_format=EXTRACTION_SCHEMA,
        )
    )
    assert body["messages"][0] == {"role": "system", "content": "You extract triples."}
    assert body["messages"][1]["role"] == "user"
    assert body["top_p"] == 0.9
    assert body["seed"] == 0
    assert body["reasoning_effort"] == "minimal"
    assert body["response_format"] == {
        "type": "json_schema",
        "json_schema": {
            "name": "response",
            "strict": True,
            "schema": openapi_to_json_schema(EXTRACTION_SCHEMA),
        },
    }


def test_thinking_level_on_nvidia_raises_before_any_call() -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json=ok_payload())

    req = groq_request(provider="nvidia", thinking_level="low")
    with pytest.raises(ValueError, match="thinking_level"):
        provider(handler, name="nvidia").complete(req)
    assert calls == []


def test_wrong_provider_request_is_refused_before_any_call() -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json=ok_payload())

    with pytest.raises(ValueError, match="provider"):
        provider(handler, name="openrouter").complete(groq_request())
    assert calls == []


def test_baseten_refuses_a_schema_and_sends_reasoning_effort() -> None:
    req = groq_request(provider="baseten", thinking_level="low")
    assert build_request_body(req)["reasoning_effort"] == "low"
    with pytest.raises(ValueError, match="no structured output"):
        build_request_body(groq_request(provider="baseten", response_format=EXTRACTION_SCHEMA))


def test_ollama_sends_reasoning_effort_none_and_keeps_the_schema() -> None:
    body = build_request_body(
        groq_request(provider="ollama", thinking_level="none", response_format=EXTRACTION_SCHEMA)
    )
    assert body["reasoning_effort"] == "none"
    assert body["response_format"]["type"] == "json_schema"


def test_a_400_with_a_string_error_is_reported_not_crashed() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": "Model version x is deactivated."})

    with pytest.raises(OpenAICompatHTTPError, match="deactivated"):
        provider(handler, name="baseten").complete(groq_request(provider="baseten"))


@pytest.mark.parametrize("name", sorted(ENDPOINTS))
def test_posts_to_chat_completions_with_bearer_header(name: str) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=ok_payload())

    provider(handler, name=name).complete(groq_request(provider=name))
    assert str(seen[0].url) == f"{ENDPOINTS[name][0]}/chat/completions"
    assert seen[0].headers["authorization"] == f"Bearer {KEY}"
    assert KEY not in str(seen[0].url)


# --------------------------------------------------------------------------- #
# Response parsing
# --------------------------------------------------------------------------- #
def test_parses_tokens_model_and_finish_reason() -> None:
    resp = provider(lambda r: httpx.Response(200, json=ok_payload())).complete(groq_request())
    assert (resp.input_tokens, resp.output_tokens) == (137, 42)
    assert resp.model_id == MODEL
    assert resp.provider == "groq"
    assert resp.finish_reason == "stop"
    assert resp.text == '{"triples": []}'
    assert resp.cached is False


def test_missing_usage_raises() -> None:
    payload = ok_payload()
    del payload["usage"]
    with pytest.raises(MissingUsageError):
        provider(lambda r: httpx.Response(200, json=payload)).complete(groq_request())


def test_partial_usage_raises_rather_than_defaulting_to_zero() -> None:
    payload = ok_payload()
    del payload["usage"]["completion_tokens"]
    with pytest.raises(MissingUsageError, match="completion_tokens"):
        provider(lambda r: httpx.Response(200, json=payload)).complete(groq_request())


def test_missing_model_raises() -> None:
    payload = ok_payload()
    del payload["model"]
    with pytest.raises(OpenAICompatHTTPError, match="no model"):
        provider(lambda r: httpx.Response(200, json=payload)).complete(groq_request())


def test_empty_choices_raises() -> None:
    payload = ok_payload()
    payload["choices"] = []
    with pytest.raises(OpenAICompatHTTPError, match="no choices"):
        provider(lambda r: httpx.Response(200, json=payload)).complete(groq_request())


def test_null_content_raises() -> None:
    payload = ok_payload()
    payload["choices"][0]["message"]["content"] = None
    with pytest.raises(OpenAICompatHTTPError, match="content"):
        provider(lambda r: httpx.Response(200, json=payload)).complete(groq_request())


def test_model_mismatch_surfaces_through_cached_client() -> None:
    p = provider(lambda r: httpx.Response(200, json=ok_payload(model="openai/gpt-oss-20b")))
    with pytest.raises(ModelMismatchError):
        CachedLLMClient(p).complete(groq_request())


# --------------------------------------------------------------------------- #
# Retries
# --------------------------------------------------------------------------- #
def test_429_is_retried_then_succeeds_with_exponential_backoff() -> None:
    attempts: list[int] = []
    slept: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(1)
        if len(attempts) < 3:
            return httpx.Response(429, text="rate limited")
        return httpx.Response(200, json=ok_payload())

    assert provider(handler, sleep=slept.append).complete(groq_request()).input_tokens == 137
    assert len(attempts) == 3
    assert slept == [1.0, 2.0]


def test_retry_after_is_honoured_and_capped() -> None:
    attempts: list[int] = []
    slept: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(1)
        if len(attempts) == 1:
            return httpx.Response(429, headers={"Retry-After": "7"}, text="slow down")
        if len(attempts) == 2:
            return httpx.Response(503, headers={"Retry-After": "600"}, text="busy")
        return httpx.Response(200, json=ok_payload())

    provider(handler, sleep=slept.append, max_backoff_s=32.0).complete(groq_request())
    assert slept == [7.0, 32.0]


@pytest.mark.parametrize(
    ("headers", "expected"),
    [
        ({}, None),
        ({"retry-after": "3"}, 3.0),
        ({"retry-after": "1.5"}, 1.5),
        ({"retry-after": "Wed, 21 Oct 2015 07:28:00 GMT"}, None),
        ({"retry-after": "-1"}, None),
    ],
)
def test_retry_after_seconds(headers: dict[str, str], expected: float | None) -> None:
    assert retry_after_seconds(headers) == expected


def test_401_is_not_retried() -> None:
    attempts: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(1)
        return httpx.Response(401, text="invalid api key")

    with pytest.raises(OpenAICompatHTTPError, match="HTTP 401"):
        provider(handler).complete(groq_request())
    assert len(attempts) == 1


def test_retries_are_bounded() -> None:
    attempts: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(1)
        return httpx.Response(502, text="bad gateway")

    with pytest.raises(OpenAICompatHTTPError, match="giving up after 3"):
        provider(handler, max_attempts=3).complete(groq_request())
    assert len(attempts) == 3


def test_transport_errors_are_retried_and_wrapped() -> None:
    attempts: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(1)
        raise httpx.ReadTimeout("timeout", request=request)

    with pytest.raises(OpenAICompatHTTPError, match="ReadTimeout") as excinfo:
        provider(handler, max_attempts=2).complete(groq_request())
    assert len(attempts) == 2
    assert KEY not in str(excinfo.value)


# --------------------------------------------------------------------------- #
# Several keys (GROQ_API_KEY=a,b,c)
# --------------------------------------------------------------------------- #
KEYS = ["gsk_KEY-A", "gsk_KEY-B", "gsk_KEY-C"]  # nosemgrep: generic-api-key


def bearer(request: httpx.Request) -> str:
    return request.headers["authorization"].removeprefix("Bearer ")


def test_a_rate_limited_key_hands_over_to_the_next_key_at_once() -> None:
    used: list[str] = []
    slept: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        used.append(bearer(request))
        return httpx.Response(429 if len(used) == 1 else 200, json=ok_payload())

    provider(handler, api_key=",".join(KEYS[:2]), sleep=slept.append).complete(groq_request())
    assert used == ["gsk_KEY-A", "gsk_KEY-B"]
    assert sum(slept) == 0.0


def test_the_key_that_worked_is_tried_first_on_the_next_call() -> None:
    used: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        used.append(bearer(request))
        return httpx.Response(429 if len(used) == 1 else 200, json=ok_payload())

    p = provider(handler, api_key=",".join(KEYS[:2]))
    p.complete(groq_request())
    p.complete(groq_request())
    assert used == ["gsk_KEY-A", "gsk_KEY-B", "gsk_KEY-B"]


def test_when_every_key_is_rate_limited_it_waits_before_trying_again() -> None:
    """Keys of one Groq account share one quota, so hopping between them cannot help."""
    used: list[str] = []
    slept: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        used.append(bearer(request))
        if len(used) <= len(KEYS):
            return httpx.Response(429, headers={"Retry-After": "7"}, text="rate limited")
        return httpx.Response(200, json=ok_payload())

    provider(handler, api_key=",".join(KEYS), sleep=slept.append).complete(groq_request())
    assert used == [*KEYS, "gsk_KEY-A"]
    assert slept == [7.0]


def test_same_account_keys_do_not_use_up_the_attempt_budget() -> None:
    """Found 2026-09-21: five keys on one account gave up after four zero-wait hops."""
    keys = [f"gsk_KEY-{i}" for i in range(5)]
    used: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        used.append(bearer(request))
        if len(used) <= len(keys):
            return httpx.Response(429, text="rate limited")
        return httpx.Response(200, json=ok_payload())

    assert provider(handler, api_key=",".join(keys)).complete(groq_request()).input_tokens == 137
    assert used == [*keys, keys[0]]


def test_rotation_is_still_bounded_when_every_key_stays_limited() -> None:
    used: list[str] = []
    slept: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        used.append(bearer(request))
        return httpx.Response(429, text="rate limited")

    p = provider(handler, api_key=",".join(KEYS[:2]), max_attempts=3, sleep=slept.append)
    with pytest.raises(OpenAICompatHTTPError, match="giving up after 3"):
        p.complete(groq_request())
    assert len(used) == 3 * 2  # every key, in each of the max_attempts rounds
    assert slept == [1.0, 2.0]  # one wait between rounds, none after the last


def test_server_errors_do_not_switch_keys() -> None:
    """A 5xx is the provider's trouble, not this key's quota."""
    used: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        used.append(bearer(request))
        return httpx.Response(503 if len(used) == 1 else 200, json=ok_payload())

    provider(handler, api_key=",".join(KEYS[:2])).complete(groq_request())
    assert used == ["gsk_KEY-A", "gsk_KEY-A"]


# --------------------------------------------------------------------------- #
# Secrets
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("status", [400, 401, 403, 429, 500])
def test_key_never_appears_in_errors_or_repr(status: int) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, text=f"Invalid API Key: {KEY}")

    p = provider(handler, max_attempts=2)
    with pytest.raises(OpenAICompatHTTPError) as excinfo:
        p.complete(groq_request())
    assert KEY not in str(excinfo.value)
    assert KEY not in repr(excinfo.value)
    assert KEY not in repr(p)


# --------------------------------------------------------------------------- #
# Factory
# --------------------------------------------------------------------------- #
@pytest.fixture
def no_dotenv(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep a developer's real ``.env`` out of the test."""
    from verikg.common.providers import gemini

    monkeypatch.setattr(openai_compat, "load_dotenv", lambda: False)
    monkeypatch.setattr(gemini, "load_dotenv", lambda: False)


def test_make_provider_stub() -> None:
    assert isinstance(make_provider("stub"), StubProvider)


def test_make_provider_gemini(monkeypatch: pytest.MonkeyPatch, no_dotenv: None) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", KEY)
    assert isinstance(make_provider("gemini"), GeminiProvider)


@pytest.mark.parametrize("name", sorted(ENDPOINTS))
def test_make_provider_openai_compat(name: str, monkeypatch: pytest.MonkeyPatch, no_dotenv: None) -> None:
    monkeypatch.setenv(ENDPOINTS[name][1], KEY)
    built = make_provider(name)
    assert isinstance(built, OpenAICompatProvider)
    assert built.name == name
    assert ENDPOINTS[name][0] in repr(built)
    assert KEY not in repr(built)


@pytest.mark.parametrize("name", sorted(ENDPOINTS))
def test_make_provider_missing_key_raises(
    name: str, monkeypatch: pytest.MonkeyPatch, no_dotenv: None
) -> None:
    monkeypatch.delenv(ENDPOINTS[name][1], raising=False)
    with pytest.raises(MissingAPIKeyError, match=ENDPOINTS[name][1]):
        make_provider(name)


def test_make_provider_unknown_name_lists_known() -> None:
    with pytest.raises(
        ValueError, match="anthropic, baseten, gemini, groq, modal, nvidia, ollama, openrouter, stub"
    ):
        make_provider("claude")


def test_modal_reads_its_url_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    from verikg.common.providers import make_provider

    monkeypatch.delenv("MODAL_VLLM_BASE_URL", raising=False)
    with pytest.raises(ValueError, match="MODAL_VLLM_BASE_URL"):
        make_provider("modal")
    monkeypatch.setenv("MODAL_VLLM_BASE_URL", "https://example--verikg-vllm-serve.modal.run/v1")
    monkeypatch.setenv("MODAL_VLLM_API_KEY", "k")
    assert make_provider("modal").name == "modal"


def test_ollama_defaults_to_localhost_and_needs_no_key(
    monkeypatch: pytest.MonkeyPatch, no_dotenv: None
) -> None:
    monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
    monkeypatch.delenv("OLLAMA_API_KEY", raising=False)
    built = make_provider("ollama")
    assert isinstance(built, OpenAICompatProvider)
    assert built.name == "ollama"
    assert "http://localhost:11434/v1" in repr(built)


def test_ollama_reads_its_url_from_the_environment(monkeypatch: pytest.MonkeyPatch, no_dotenv: None) -> None:
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://gpu-box:11434/v1")
    assert "http://gpu-box:11434/v1" in repr(make_provider("ollama"))
