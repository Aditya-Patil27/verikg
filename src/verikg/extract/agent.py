"""The extraction agent: one passage in, span-grounded candidate triples out (FR-2, P1.2).

This is the ``B0`` extractor and, unchanged, attempt 0 of the retry loop. It does
three things and nothing else:

1. render the versioned prompt and send ONE forced-JSON request through
   :class:`~verikg.common.llm.CachedLLMClient` (the only path to a model);
2. parse the response against :data:`EXTRACTION_SCHEMA`;
3. re-anchor every quoted span to real passage offsets and drop the triples whose
   evidence cannot be found (ADR-002, FR-2.1).

What it deliberately does **not** do is repair or retry. A malformed response is
reported as ``malformed=True`` (``ReasonCode.MALFORMED``) and the repair attempt,
if any, belongs to the retry controller — so every extra call is a visible
``Candidate`` row with its own ``attempt_index``, never a hidden one (see
``verikg.common.llm.needs_repair``).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Final

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from verikg.common.llm import CachedLLMClient
from verikg.common.llm_types import LLMRequest, LLMResponse, Provider, ThinkingLevel
from verikg.common.reasons import ReasonCode
from verikg.common.schemas import Candidate, Passage, Term
from verikg.extract.prompt import PromptTemplate
from verikg.extract.spans import DEFAULT_SPAN_MATCH_FLOOR, resolve_span

__all__ = [
    "EXTRACTION_SCHEMA",
    "ExtractionAgent",
    "ExtractionResult",
    "ExtractorConfig",
    "make_cand_id",
    "pair_key",
    "render_found",
]

_TYPED_TERM: Final[dict[str, Any]] = {
    "type": "OBJECT",
    "properties": {"surface": {"type": "STRING"}, "type": {"type": "STRING", "nullable": True}},
    "required": ["surface"],
}

#: Forced-JSON schema (D-06), in the OpenAPI subset Gemini's ``responseSchema``
#: accepts. It is part of the cache key via ``LLMRequest.response_format``, so
#: changing it invalidates cached extractions — correctly.
EXTRACTION_SCHEMA: Final[dict[str, Any]] = {
    "type": "OBJECT",
    "properties": {
        "triples": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "subject": _TYPED_TERM,
                    "predicate": {
                        "type": "OBJECT",
                        "properties": {"surface": {"type": "STRING"}},
                        "required": ["surface"],
                    },
                    "object": _TYPED_TERM,
                    "span_text": {"type": "STRING"},
                },
                "required": ["subject", "predicate", "object", "span_text"],
            },
        }
    },
    "required": ["triples"],
}


class _RawTerm(BaseModel):
    """Lenient on extra keys, strict on content: an empty surface is no entity."""

    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)
    surface: str = Field(min_length=1)
    type: str | None = None


class _RawTriple(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)
    subject: _RawTerm
    predicate: _RawTerm
    object: _RawTerm
    span_text: str = Field(min_length=1)


@dataclass(frozen=True)
class ExtractorConfig:
    """The ``llm`` and ``extract`` config values the agent needs. All enter the config hash."""

    provider: Provider
    model_id: str
    temperature: float = 0.0
    max_tokens: int = 2048
    span_match_floor: float = DEFAULT_SPAN_MATCH_FLOOR
    thinking_level: ThinkingLevel | None = None


@dataclass(frozen=True)
class ExtractionResult:
    """Everything one extraction produced, kept and dropped alike.

    The dropped counts are not debugging noise: parse-failure rate and
    unresolvable-span rate are both reported numbers for ``B0``.
    """

    passage_id: str
    response: LLMResponse
    candidates: tuple[Candidate, ...] = ()
    malformed: bool = False
    refused: bool = False
    """The model declined on safety grounds (``LLMResponse.refused``). No triples, not malformed."""
    n_proposed: int = 0
    n_invalid: int = 0
    n_duplicate: int = 0
    unresolved_spans: tuple[str, ...] = field(default_factory=tuple)


def make_cand_id(
    *,
    passage_id: str,
    run_id: str,
    attempt_index: int,
    subject: Term,
    predicate: Term,
    obj: Term,
    span_start: int,
    span_end: int,
) -> str:
    """sha256 over (passage_id, triple, run_id, attempt_index).

    The span offsets count as part of "the triple": the same relation stated in
    two different sentences is two pieces of evidence and must stay two rows.
    """
    payload = {
        "passage_id": passage_id,
        "run_id": run_id,
        "attempt_index": attempt_index,
        "subject": subject.model_dump(mode="json"),
        "predicate": predicate.model_dump(mode="json"),
        "object": obj.model_dump(mode="json"),
        "span": [span_start, span_end],
    }
    blob = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "cand:" + hashlib.sha256(blob.encode("utf-8")).hexdigest()


class ExtractionAgent:
    """Attempt-0 extractor. Stateless apart from its collaborators."""

    def __init__(
        self,
        client: CachedLLMClient,
        prompt: PromptTemplate,
        config: ExtractorConfig,
        *,
        entities: Mapping[str, str] | None = None,
        glean_prompt: PromptTemplate | None = None,
    ) -> None:
        """``entities`` maps a passage id to its rendered entity list (ADR-027).

        Needed exactly when the prompt has an ``{{entities}}`` placeholder. Both
        mismatches raise here, before a call is spent: a list the prompt never
        shows, or a placeholder nothing fills.

        ``glean_prompt`` turns on the second pass (:meth:`glean`). It must show
        the passage, the relations already found, and the entity list exactly
        when the first prompt shows one.
        """
        if ("entities" in prompt.variables) != (entities is not None):
            raise ValueError(
                f"prompt {prompt.name} {'needs' if entities is None else 'has no place for'} an entity list"
            )
        if glean_prompt is not None:
            expected = {"passage", "found"} | ({"entities"} if entities is not None else set())
            if glean_prompt.variables != expected:
                raise ValueError(
                    f"prompt {glean_prompt.name} must have exactly the placeholders {sorted(expected)}, "
                    f"has {sorted(glean_prompt.variables)}"
                )
        self._client = client
        self._prompt = prompt
        self._config = config
        self._entities = entities
        self._glean_prompt = glean_prompt

    @property
    def prompt_id(self) -> str:
        return self._prompt.prompt_id

    @property
    def config(self) -> ExtractorConfig:
        return self._config

    @property
    def glean_prompt_id(self) -> str | None:
        """The second-pass prompt's id, or ``None`` when the agent makes one pass only."""
        return self._glean_prompt.prompt_id if self._glean_prompt is not None else None

    def _values(self, passage: Passage) -> dict[str, str]:
        values = {"passage": passage.text}
        if self._entities is not None:
            if passage.passage_id not in self._entities:
                raise KeyError(f"no entity list for passage {passage.passage_id}")
            values["entities"] = self._entities[passage.passage_id]
        return values

    def _request(self, prompt_text: str) -> LLMRequest:
        return LLMRequest(
            provider=self._config.provider,
            model_id=self._config.model_id,
            prompt_text=prompt_text,
            temperature=self._config.temperature,
            max_tokens=self._config.max_tokens,
            response_format=EXTRACTION_SCHEMA,
            thinking_level=self._config.thinking_level,
        )

    def build_request(self, passage: Passage) -> LLMRequest:
        """The exact request for ``passage``. Public so a test can assert the cache key inputs."""
        return self._request(self._prompt.render(**self._values(passage)))

    def build_glean_request(self, passage: Passage, found: Sequence[Candidate]) -> LLMRequest:
        """The second-pass request: the same passage plus what the first pass found."""
        if self._glean_prompt is None:
            raise ValueError("this agent has no glean prompt")
        return self._request(self._glean_prompt.render(**self._values(passage), found=render_found(found)))

    def glean(
        self, passage: Passage, found: Sequence[Candidate], *, run_id: str, config_hash: str, now: datetime
    ) -> ExtractionResult:
        """Second pass: ask for the relations the first pass missed (ADR-027).

        The answer is parsed exactly as a first-pass answer. The rows keep
        ``attempt_index`` 0, because this is still the first extraction and not a
        retry of a failed triple; they are told apart by ``prompt_id``. The
        result can repeat a pair that is in ``found``: merging is the caller's job.
        """
        if self._glean_prompt is None:
            raise ValueError("this agent has no glean prompt")
        return self.extract_request(
            passage,
            self.build_glean_request(passage, found),
            run_id=run_id,
            config_hash=config_hash,
            now=now,
            prompt_id=self._glean_prompt.prompt_id,
        )

    def extract(self, passage: Passage, *, run_id: str, config_hash: str, now: datetime) -> ExtractionResult:
        """Extract from one passage. ``now`` is injected, as everywhere in this repo."""
        return self.extract_request(
            passage, self.build_request(passage), run_id=run_id, config_hash=config_hash, now=now
        )

    def extract_request(
        self,
        passage: Passage,
        request: LLMRequest,
        *,
        run_id: str,
        config_hash: str,
        now: datetime,
        attempt_index: int = 0,
        prompt_id: str | None = None,
        retry_of: str | None = None,
        triggering_reason: ReasonCode | None = None,
    ) -> ExtractionResult:
        """Send an already-built ``request`` and parse it exactly as attempt 0 would.

        The seam the retry controller uses (FR-6): the controller decides *what*
        to ask, this method alone decides how an answer becomes candidates. So a
        retry's parsing, span re-anchoring and dedupe can never drift from B0's.
        ``request.response_format`` must be :data:`EXTRACTION_SCHEMA`.
        """
        response = self._client.complete(request)
        if response.refused:
            # Not malformed: a format repair would be the wrong next step.
            return ExtractionResult(passage_id=passage.passage_id, response=response, refused=True)

        # A cut-off answer is never parsed, even if the cut happened to leave valid JSON.
        raw_items = None if response.truncated else _parse_triples(response.text)
        if raw_items is None:
            return ExtractionResult(passage_id=passage.passage_id, response=response, malformed=True)

        candidates: list[Candidate] = []
        seen: set[str] = set()
        unresolved: list[str] = []
        n_invalid = 0
        n_duplicate = 0

        for item in raw_items:
            try:
                raw = _RawTriple.model_validate(item)
            except ValidationError:
                n_invalid += 1
                continue

            match = resolve_span(raw.span_text, passage.text, floor=self._config.span_match_floor)
            if match is None:
                unresolved.append(raw.span_text)
                continue

            subject = Term(surface=raw.subject.surface, type=raw.subject.type)
            predicate = Term(surface=raw.predicate.surface)
            obj = Term(surface=raw.object.surface, type=raw.object.type)
            cand_id = make_cand_id(
                passage_id=passage.passage_id,
                run_id=run_id,
                attempt_index=attempt_index,
                subject=subject,
                predicate=predicate,
                obj=obj,
                span_start=match.start,
                span_end=match.end,
            )
            if cand_id in seen:
                n_duplicate += 1
                continue
            seen.add(cand_id)

            candidates.append(
                Candidate(
                    cand_id=cand_id,
                    passage_id=passage.passage_id,
                    run_id=run_id,
                    config_hash=config_hash,
                    attempt_index=attempt_index,
                    subject=subject,
                    predicate=predicate,
                    object=obj,
                    span_start=match.start,
                    span_end=match.end,
                    span_text=match.text,
                    span_match_score=match.score,
                    model_id=response.model_id,
                    prompt_id=prompt_id if prompt_id is not None else self._prompt.prompt_id,
                    raw_response_ref=response.cache_ref,
                    retry_of=retry_of,
                    triggering_reason=triggering_reason,
                    created_at=now,
                )
            )

        return ExtractionResult(
            passage_id=passage.passage_id,
            response=response,
            candidates=tuple(candidates),
            n_proposed=len(raw_items),
            n_invalid=n_invalid,
            n_duplicate=n_duplicate,
            unresolved_spans=tuple(unresolved),
        )


def render_found(found: Sequence[Candidate]) -> str:
    """One line per relation already found: ``- <subject> | <predicate> | <object>``."""
    lines = [f"- {c.subject.surface} | {c.predicate.surface} | {c.object.surface}" for c in found]
    return "\n".join(lines) if lines else "(none)"


def pair_key(cand: Candidate) -> frozenset[str]:
    """The unordered pair of names a candidate relates, casefolded. Direction is not kept."""
    return frozenset((cand.subject.surface.casefold(), cand.object.surface.casefold()))


def _parse_triples(text: str) -> list[Any] | None:
    """The ``triples`` list, or ``None`` when the response is malformed as a whole.

    Tolerates one thing only: a Markdown code fence around the JSON, which some
    models emit even under forced JSON. Anything more forgiving is a repair step,
    and repair belongs to the retry controller (FR-2.2).
    """
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = stripped.strip("`").removeprefix("json").strip()
    try:
        parsed = json.loads(stripped)
    except ValueError:
        return None
    if not isinstance(parsed, dict):
        return None
    triples = parsed.get("triples")
    return triples if isinstance(triples, list) else None
