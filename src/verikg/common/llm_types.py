"""The LLM request/response contract (ADR-009, D-03).

Every component that talks to a model goes through these two models. They exist
in their own file, imported by ``cache``, ``cost`` and ``llm`` alike, so that the
cache key and the provider adapters can never drift apart.

``LLMRequest`` is *exactly* the set of fields that go into the cache key (D-03).
Adding a field here that changes the model's answer and forgetting to key on it
is a silent wrong answer, not a crash — so the key is derived from the whole
model, never from a hand-written field list.
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from verikg.common.schemas import Base, CacheRef

#: Bump by hand to invalidate every cached response at once (D-03). One line,
#: no deleting files. Nothing else in the codebase may write to this.
CACHE_VERSION = 1

Provider = Literal[
    "gemini", "groq", "nvidia", "openrouter", "anthropic", "baseten", "modal", "ollama", "stub"
]

#: How hard a reasoning model may think before answering. Lower-case on purpose:
#: it is the spelling both Gemini's ``thinkingLevel`` and the OpenAI-compatible
#: ``reasoning_effort`` accept, so adapters pass it through untranslated.
#: ``none`` turns thinking off on models where "low" still thinks without limit
#: (Qwen3.5 on Ollama, ADR-028 amendment 1). gpt-oss cannot turn it off.
ThinkingLevel = Literal["none", "minimal", "low", "medium", "high"]


class LLMRequest(Base):
    """One call to a model, fully resolved.

    Every field is load-bearing for the cache key. ``prompt_text`` is the FINAL
    text after variable substitution — the passage is already inside it, which is
    why ``passage_id`` is deliberately absent (D-03).
    """

    provider: Provider
    model_id: str = Field(description="Exact version string, never a family alias (D-01, ADR-001).")
    prompt_text: str = Field(description="Final text sent, after variables are filled in.")
    system_prompt: str | None = None
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    max_tokens: int = Field(default=2048, gt=0)
    top_p: float | None = Field(default=None, ge=0.0, le=1.0)
    response_format: dict[str, object] | None = Field(
        default=None,
        description="Forced-JSON schema, inlined (D-06). None means free text. Part of the key.",
    )
    thinking_level: ThinkingLevel | None = Field(
        default=None,
        description=(
            "Reasoning budget. None means the provider's default. Gemini 3.x Flash cannot switch "
            "thinking fully off, and thinking tokens are billed as output tokens (D-02), so this "
            "is a cost knob as much as a quality one. Part of the key: it changes the answer."
        ),
    )
    seed: int | None = Field(
        default=None,
        description=(
            "Sampling seed. None means unseeded. Exists for the A4-random control, which resamples "
            "the SAME prompt: with an identical request every resample would be a cache hit and "
            "return the identical response, so each resample carries a distinct seed. It is "
            "deliberately part of the cache key (the key is the whole model, ADR-021)."
        ),
    )


class LLMResponse(Base):
    """What came back, plus what it cost.

    ``input_tokens``/``output_tokens`` are the real spend unit (D-02). Money is a
    shadow price computed downstream, never stored here.
    """

    text: str
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    model_id: str = Field(description="As reported by the provider. Compared against the request.")
    provider: Provider
    finish_reason: str = Field(
        description=(
            "As reported by the provider. A safety refusal is ``refusal`` or ``refusal:<category>`` "
            "with empty text: a real, paid, cacheable answer, not a failed call (see ``refused``)."
        )
    )
    cache_ref: CacheRef = Field(description="Content address of this exact request/response pair.")
    cached: bool = Field(default=False, description="True when served from disk, no API call made.")

    @property
    def refused(self) -> bool:
        """The model declined the request on safety grounds. Its text is not an answer."""
        return self.finish_reason.split(":", 1)[0] == REFUSAL_FINISH

    @property
    def truncated(self) -> bool:
        """The answer hit ``max_tokens``. Whatever text came back is cut off."""
        return self.finish_reason in TRUNCATED_FINISH


#: ``finish_reason`` of a safety refusal, optionally followed by ``:<category>``.
REFUSAL_FINISH = "refusal"
#: ``finish_reason`` values meaning the answer was cut at ``max_tokens`` (OpenAI-compatible, Claude).
TRUNCATED_FINISH = frozenset({"length", "max_tokens"})
