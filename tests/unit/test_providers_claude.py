"""Unit tests for the Claude adapter. No network, no key: the SDK client is a fake."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import anthropic
import httpx
import pytest

from verikg.common.llm_types import LLMRequest
from verikg.common.providers import AnthropicProvider, make_provider
from verikg.common.providers.claude import (
    ALLOWED_MODELS,
    API_KEY_ENV,
    AnthropicProviderError,
    MissingAPIKeyError,
    build_request_kwargs,
    parse_message,
)

SCHEMA = {
    "type": "OBJECT",
    "properties": {"labels": {"type": "ARRAY", "items": {"type": "STRING"}}},
    "required": ["labels"],
}


def claude_request(**overrides: Any) -> LLMRequest:
    fields: dict[str, Any] = {
        "provider": "anthropic",
        "model_id": "claude-haiku-5-5",
        "prompt_text": "PREMISE: x",
        "system_prompt": "You label pairs.",
        "max_tokens": 512,
    }
    fields.update(overrides)
    return LLMRequest(**fields)


def message(**overrides: Any) -> dict[str, Any]:
    msg: dict[str, Any] = {
        "model": "claude-haiku-5-5",
        "stop_reason": "end_turn",
        "content": [{"type": "thinking", "thinking": "hm"}, {"type": "text", "text": '{"labels": []}'}],
        "usage": {"input_tokens": 100, "output_tokens": 20, "cache_read_input_tokens": None},
    }
    msg.update(overrides)
    return msg


def test_request_has_no_sampling_params_and_maps_thinking_and_schema() -> None:
    kwargs = build_request_kwargs(claude_request(thinking_level="low", response_format=SCHEMA))
    assert kwargs["model"] == "claude-haiku-5-5"
    assert kwargs["system"] == "You label pairs."
    assert kwargs["messages"] == [{"role": "user", "content": "PREMISE: x"}]
    assert "temperature" not in kwargs and "top_p" not in kwargs
    assert kwargs["thinking"] == {"type": "adaptive"}
    assert kwargs["output_config"]["effort"] == "low"
    fmt = kwargs["output_config"]["format"]
    assert fmt["type"] == "json_schema"
    assert fmt["schema"]["additionalProperties"] is False


def test_minimal_turns_thinking_off_and_none_sends_nothing() -> None:
    assert build_request_kwargs(claude_request(thinking_level="minimal"))["thinking"] == {"type": "disabled"}
    plain = build_request_kwargs(claude_request())
    assert "thinking" not in plain and "output_config" not in plain


def test_sonnet_5_5_turns_thinking_off_with_between_tools() -> None:
    off = build_request_kwargs(claude_request(model_id="claude-sonnet-5-5", thinking_level="minimal"))
    assert off["thinking"] == {"type": "between_tools"}
    assert off["output_config"]["effort"] == "low"
    on = build_request_kwargs(claude_request(model_id="claude-sonnet-5-5", thinking_level="low"))
    assert on["thinking"] == {"type": "adaptive"}


@pytest.mark.parametrize(
    "overrides",
    [{"model_id": "claude-opus-5-5"}, {"model_id": "claude-sonnet-4-6"}, {"top_p": 0.9}],
)
def test_refuses_unapproved_models_and_unsent_settings(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        build_request_kwargs(claude_request(**overrides))


def test_seed_keys_the_cache_but_is_not_sent() -> None:
    from verikg.common.cache import cache_key

    a, b = claude_request(seed=3), claude_request(seed=4)
    assert "seed" not in build_request_kwargs(a)
    assert build_request_kwargs(a) == build_request_kwargs(b)
    assert cache_key(a) != cache_key(b)


def test_allowed_models_are_the_approved_four() -> None:
    assert {"claude-opus-4-6", "claude-sonnet-5", "claude-sonnet-5-5", "claude-haiku-5-5"} == ALLOWED_MODELS


def test_parse_takes_text_model_and_real_tokens() -> None:
    usage = {
        "input_tokens": 100,
        "output_tokens": 20,
        "cache_creation_input_tokens": 5,
        "cache_read_input_tokens": 7,
    }
    resp = parse_message(claude_request(), message(usage=usage))
    assert resp.text == '{"labels": []}'
    assert (resp.input_tokens, resp.output_tokens) == (112, 20)
    assert resp.model_id == "claude-haiku-5-5"
    assert resp.provider == "anthropic"
    assert resp.finish_reason == "end_turn"


def test_refusal_is_an_empty_answer_carrying_its_category() -> None:
    msg = message(stop_reason="refusal", stop_details={"category": "bio", "explanation": "x"})
    resp = parse_message(claude_request(), msg)
    assert resp.refused and not resp.truncated
    assert (resp.text, resp.finish_reason) == ("", "refusal:bio")
    assert resp.output_tokens == 20  # paid for, so counted (D-02)
    bare = parse_message(claude_request(), message(stop_reason="refusal", content=[]))
    assert bare.refused and bare.finish_reason == "refusal"


def test_max_tokens_cut_is_flagged_truncated_with_its_partial_text() -> None:
    cut = [{"type": "text", "text": '{"labels": ['}]
    resp = parse_message(claude_request(), message(stop_reason="max_tokens", content=cut))
    assert resp.truncated and not resp.refused and resp.text == '{"labels": ['


@pytest.mark.parametrize(
    "overrides",
    [
        {"content": [{"type": "thinking", "thinking": "hm"}]},
        {"usage": None},
        {"usage": {"input_tokens": 1}},
        {"model": ""},
    ],
)
def test_parse_treats_bad_answers_as_failed_calls(overrides: dict[str, Any]) -> None:
    with pytest.raises(AnthropicProviderError):
        parse_message(claude_request(), message(**overrides))


class FakeMessages:
    def __init__(self, result: Any) -> None:
        self.result = result
        self.calls: list[dict[str, Any]] = []

    def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        if isinstance(self.result, Exception):
            raise self.result
        return SimpleNamespace(model_dump=lambda: self.result)


def test_complete_goes_through_the_client() -> None:
    fake = FakeMessages(message())
    provider = AnthropicProvider(client=SimpleNamespace(messages=fake))
    resp = provider.complete(claude_request())
    assert resp.output_tokens == 20
    assert fake.calls[0]["model"] == "claude-haiku-5-5"


def test_complete_refuses_another_providers_request_before_calling() -> None:
    fake = FakeMessages(message())
    provider = AnthropicProvider(client=SimpleNamespace(messages=fake))
    with pytest.raises(ValueError):
        provider.complete(claude_request(provider="groq"))
    assert fake.calls == []


def test_api_errors_are_wrapped_without_the_request() -> None:
    req = httpx.Request("POST", "https://api.anthropic.com/v1/messages", headers={"x-api-key": "sk-SECRET"})
    err = anthropic.RateLimitError("rate limited", response=httpx.Response(429, request=req), body=None)
    provider = AnthropicProvider(client=SimpleNamespace(messages=FakeMessages(err)))
    with pytest.raises(AnthropicProviderError, match="429") as info:
        provider.complete(claude_request())
    assert "sk-SECRET" not in str(info.value)
    assert info.value.__cause__ is None


def test_key_comes_from_its_own_variable_only(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("verikg.common.providers.claude.load_dotenv", lambda: None)
    monkeypatch.delenv(API_KEY_ENV, raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-someone-else")
    with pytest.raises(MissingAPIKeyError):
        AnthropicProvider()
    monkeypatch.setenv(API_KEY_ENV, "sk-ours")
    assert "sk-ours" not in repr(make_provider("anthropic"))


class FakeBatches:
    """Created -> in_progress once -> ended. Request 1 errors."""

    def __init__(self) -> None:
        self.created: list[dict[str, Any]] = []
        self.polls = 0

    def _batch(self, status: str) -> Any:
        counts = SimpleNamespace(processing=0, succeeded=1, errored=1)
        return SimpleNamespace(id="msgbatch_1", processing_status=status, request_counts=counts)

    def create(self, requests: list[dict[str, Any]]) -> Any:
        self.created = requests
        return self._batch("in_progress")

    def retrieve(self, batch_id: str) -> Any:
        self.polls += 1
        return self._batch("ended")

    def results(self, batch_id: str) -> Any:
        ok = SimpleNamespace(type="succeeded", message=SimpleNamespace(model_dump=lambda: message()))
        return [
            SimpleNamespace(custom_id="1", result=SimpleNamespace(type="errored")),
            SimpleNamespace(custom_id="0", result=ok),
        ]


def test_batch_sends_all_requests_and_returns_answers_in_order() -> None:
    fake = FakeBatches()
    provider = AnthropicProvider(client=SimpleNamespace(messages=SimpleNamespace(batches=fake)))
    seen: list[str] = []
    out = provider.complete_batch(
        [claude_request(), claude_request(prompt_text="PREMISE: y")],
        on_status=lambda bid, b: seen.append(b.processing_status),
        sleep=lambda s: None,
    )
    assert [r["custom_id"] for r in fake.created] == ["0", "1"]
    assert fake.created[1]["params"]["messages"][0]["content"] == "PREMISE: y"
    assert not isinstance(out[0], str) and out[0].output_tokens == 20
    assert out[1] == "batch result errored"
    assert seen == ["in_progress", "ended"]


def test_batch_id_collects_without_creating() -> None:
    fake = FakeBatches()
    provider = AnthropicProvider(client=SimpleNamespace(messages=SimpleNamespace(batches=fake)))
    provider.complete_batch([claude_request(), claude_request()], batch_id="msgbatch_1", sleep=lambda s: None)
    assert fake.created == [] and fake.polls == 1


def test_batch_refuses_unapproved_model_before_sending() -> None:
    fake = FakeBatches()
    provider = AnthropicProvider(client=SimpleNamespace(messages=SimpleNamespace(batches=fake)))
    with pytest.raises(ValueError):
        provider.complete_batch([claude_request(model_id="claude-opus-5-5")], sleep=lambda s: None)
    assert fake.created == []
