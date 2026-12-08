"""Question -> :class:`QueryKey` with a model: the small model first, a larger one if it fails.

The model only reads the question. It never sees the graph and never writes the
answer, so a wrong parse can lead to "not found", never to an invented fact.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, replace

from verikg.common.llm import CachedLLMClient
from verikg.common.llm_types import LLMRequest, ThinkingLevel
from verikg.qa.keys import RELATIONS, QueryKey, is_negated
from verikg.qa.kg import entity_key

PROMPT = """Read a biomedical question and return what it asks as JSON, nothing else.

Fields:
- "subject": the entity doing something, exactly as written in the question, or null if the question asks for it ("what treats X?").
- "relation": one of {relations}, or null if the question asks how two entities are related.
- "object": the entity acted on, exactly as written, or null if the question asks for it ("what does X inhibit?").

Map verbs to the list: raise/elevate/upregulate/induce -> increases; lower/reduce/downregulate/suppress -> decreases; block -> inhibits; stimulate -> activates; bind -> interacts_with; linked/correlated -> associated_with.

Question: {question}
JSON:"""

_JSON = re.compile(r"\{.*\}", re.S)


@dataclass(frozen=True)
class ParserModel:
    provider: str
    model_id: str
    thinking_level: ThinkingLevel | None = None
    max_tokens: int = 1024


@dataclass(frozen=True)
class Parsed:
    key: QueryKey | None
    model_id: str
    api_call: bool
    raw: str


def _clean(value: object) -> str | None:
    if not isinstance(value, str) or not value.strip() or value.strip().lower() in {"null", "none", "?"}:
        return None
    return entity_key(value) or None


def read_key(text: str) -> QueryKey | None:
    """The key in a model reply, or ``None`` when the reply is not a usable key."""
    match = _JSON.search(text)
    if match is None:
        return None
    try:
        data = json.loads(match.group(0))
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    relation = data.get("relation")
    if isinstance(relation, str):
        relation = relation.strip().lower().replace(" ", "_") or None
    if relation in (None, "null", "none"):
        relation = None
    elif relation not in RELATIONS:
        return None
    key = QueryKey(
        subject=_clean(data.get("subject")),
        relation=relation,
        object=_clean(data.get("object")),
    )
    if key.subject is None and key.object is None:
        return None
    return key


class QuestionParser:
    """Tries each model in order; the first readable key wins."""

    def __init__(self, client_for: dict[str, CachedLLMClient], models: list[ParserModel]) -> None:
        self._client_for = client_for
        self._models = models

    def parse(self, question: str) -> list[Parsed]:
        """Every attempt, in order. The last one holds the key (or ``None`` if all failed)."""
        attempts: list[Parsed] = []
        for m in self._models:
            req = LLMRequest(
                provider=m.provider,  # type: ignore[arg-type]
                model_id=m.model_id,
                prompt_text=PROMPT.format(relations=", ".join(RELATIONS), question=question.strip()),
                temperature=0.0,
                max_tokens=m.max_tokens,
                thinking_level=m.thinking_level,
            )
            resp = self._client_for[m.provider].complete(req)
            key = read_key(resp.text)
            if key is not None:
                key = replace(key, negated=is_negated(question))
            attempts.append(Parsed(key, m.model_id, not resp.cached, resp.text))
            if key is not None:
                break
        return attempts
