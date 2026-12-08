"""The structured meaning of a question, and a local reader that needs no model.

A semantic cache fails on near-duplicates: "does aspirin increase TNF" and "does
aspirin decrease TNF" sit almost on top of each other in embedding space. The
verified cache only serves a hit when both questions reduce to the same
:class:`QueryKey`. The local reader below produces that key with a gazetteer
(entity names the graph knows) and a relation lexicon, so a hit costs no model call.
When it cannot read a question with confidence it returns ``None`` and the cache
refuses the hit; a refused hit costs one parse, a wrong hit costs a wrong answer.
"""

from __future__ import annotations

import functools
import re
from dataclasses import dataclass

from verikg.qa.kg import entity_key

#: The relation vocabulary of configs/constraints/biored.v1.yaml.
RELATIONS: tuple[str, ...] = (
    "treats", "causes", "prevents", "inhibits", "activates", "interacts_with",
    "increases", "decreases", "biomarker_of", "associated_with",
)  # fmt: skip

#: Relations whose two sides can be swapped without changing the claim.
SYMMETRIC: frozenset[str] = frozenset({"interacts_with", "associated_with"})

#: Cue stems -> relation. Matched on word starts, longest cue first.
_CUES: dict[str, str] = {
    "increas": "increases", "rais": "increases", "elevat": "increases", "upregulat": "increases",
    "up regulat": "increases", "enhanc": "increases", "boost": "increases", "induc": "increases",
    "decreas": "decreases", "lower": "decreases", "reduc": "decreases", "downregulat": "decreases",
    "down regulat": "decreases", "diminish": "decreases", "attenuat": "decreases", "suppress": "decreases",
    "inhibit": "inhibits", "block": "inhibits", "antagoni": "inhibits",
    "activat": "activates", "stimulat": "activates", "agonist": "activates",
    "treat": "treats", "therap": "treats", "cure": "treats", "used for": "treats",
    "caus": "causes", "lead to": "causes", "leads to": "causes", "result in": "causes", "trigger": "causes",
    "give rise to": "causes", "gives rise to": "causes", "bring about": "causes", "brings about": "causes",
    "responsible for": "causes", "exacerbat": "increases", "worsen": "increases", "aggravat": "increases",
    "prevent": "prevents", "protect": "prevents", "avert": "prevents", "ward off": "prevents",
    "biomarker": "biomarker_of", "marker of": "biomarker_of", "marker for": "biomarker_of",
    "interact": "interacts_with", "bind": "interacts_with",
    "associat": "associated_with", "linked": "associated_with", "related to": "associated_with",
    "correlat": "associated_with",
}  # fmt: skip
_CUE_ORDER = sorted(_CUES, key=len, reverse=True)

_NEGATION = re.compile(r"\b(not|no|never|without|n't|fail(s|ed)? to|unable to)\b")


@dataclass(frozen=True)
class QueryKey:
    """What a question asks. ``None`` in a slot means "this is what is asked for"."""

    subject: str | None
    relation: str | None
    object: str | None
    negated: bool = False

    def canonical(self) -> tuple[object, ...]:
        s, o = self.subject, self.object
        if self.relation in SYMMETRIC and s is not None and o is not None and o < s:
            s, o = o, s
        return (s, self.relation, o, self.negated)

    def entities(self) -> tuple[str, ...]:
        return tuple(e for e in (self.subject, self.object) if e)

    def to_json(self) -> dict[str, object]:
        return {
            "subject": self.subject,
            "relation": self.relation,
            "object": self.object,
            "negated": self.negated,
        }


def is_negated(question: str) -> bool:
    """Negation is lexical; small models flag it unreliably, so it is never taken from a model."""
    return bool(_NEGATION.search(_norm_text(question)))


def _norm_text(question: str) -> str:
    return " " + entity_key(question.replace("n't", " not")) + " "


@functools.lru_cache(maxsize=8)
def _by_length(known: frozenset[str]) -> tuple[str, ...]:
    return tuple(sorted(known, key=lambda k: (-len(k), k)))


def find_entities(text: str, known: frozenset[str]) -> list[tuple[int, int, str]]:
    """Known entity keys in ``text`` (already normalised) as (start, end, key); longest first, no overlaps."""
    found: list[tuple[int, int, str]] = []
    for key in _by_length(known):
        if len(key) < 2:
            continue
        needle = f" {key} "
        start = text.find(needle)
        while start != -1:
            a, b = start + 1, start + 1 + len(key)
            if all(b <= x or a >= y for x, y, _ in found):
                found.append((a, b, key))
            start = text.find(needle, start + 1)
    found.sort()
    return found


#: Connectors that say "this changes that" without the direction; a direction cue after one wins.
_CAUSAL = frozenset({"lead to", "leads to", "result in", "give rise to", "gives rise to", "bring about",
                     "brings about", "responsible for", "caus"})  # fmt: skip
_DIRECTIONAL = frozenset({"increases", "decreases"})


def find_relation(text: str, inside: list[tuple[int, int]] = ()) -> tuple[int, str] | None:  # type: ignore[assignment]
    """The relation cue of ``text``, skipping cues inside entity names ("protease-activated receptor").

    The first cue by position wins, except that a causal connector ("lead to") followed
    by a direction ("a reduction in") yields the direction.
    """
    hits: list[tuple[int, int, str]] = []  # (pos, -len, cue)
    for cue in _CUE_ORDER:
        start = text.find(" " + cue)
        while start != -1:
            pos = start + 1
            if not any(a <= pos < b for a, b in inside):
                hits.append((pos, -len(cue), cue))
                break
            start = text.find(" " + cue, start + 1)
    if not hits:
        return None
    hits.sort()
    pos, _, cue = hits[0]
    if cue in _CAUSAL:
        for _, _, later in hits[1:]:
            if _CUES[later] in _DIRECTIONAL:
                return pos, _CUES[later]
    return pos, _CUES[cue]


@functools.lru_cache(maxsize=1 << 16)
def local_key(question: str, known: frozenset[str]) -> QueryKey | None:
    """Read ``question`` without a model, or ``None`` when it cannot be read with confidence.

    Confident means: one relation cue, one or two distinct known entities, and the
    subject before the cue. A question about an entity the graph has never seen
    is not confident, because the unseen name is exactly what could differ.
    """
    text = _norm_text(question)
    spans = find_entities(text, known)
    rel = find_relation(text, [(a, b) for a, b, _ in spans])
    ents = [(a, k) for a, _, k in spans]
    keys = list(dict.fromkeys(k for _, k in ents))
    if rel is None or not keys or len(keys) > 2:
        return None
    if _has_unknown_capitalised(question, keys):
        return None
    pos, relation = rel
    before = [k for p, k in ents if p < pos]
    after = [k for p, k in ents if p > pos]
    if not before:
        return None
    by = text.find(" by ", pos)
    if by == -1 and _PASSIVE_START.match(text) and _participle_at(text, pos):
        # Passive without "by": "is X raised in response to Y", "is X reduced in Y".
        by = pos
    if by != -1:
        # Passive: "is X raised by Y" means Y increases X.
        agents = [k for p, k in ents if p > by]
        if not agents:
            return None
        subject, obj = agents[0], before[0]
        if subject == obj:
            return None
        return QueryKey(subject=subject, relation=relation, object=obj, negated=bool(_NEGATION.search(text)))
    subject = before[0]
    obj = next((k for k in after if k != subject), None)
    negated = bool(_NEGATION.search(text))
    return QueryKey(subject=subject, relation=relation, object=obj, negated=negated)


_PASSIVE_START = re.compile(r"^ (is|are|was|were|has been|have been|can|could|will|would|may|might) ")


def _participle_at(text: str, pos: int) -> bool:
    """True when the word at ``pos`` is a past participle: "raised", "downregulated", "reduced"."""
    word = text[pos:].split(" ", 1)[0]
    return word.endswith("ed") or word in {"shown", "known", "seen", "driven"}


_TOKEN = re.compile(r"\b[A-Z][A-Za-z0-9-]*[0-9A-Z][A-Za-z0-9-]*\b")


def _has_unknown_capitalised(question: str, keys: list[str]) -> bool:
    """True when the question names a gene-like token (``IL6``, ``BRCA1``) the gazetteer missed."""
    joined = " ".join(keys)
    return any(entity_key(tok) not in joined for tok in _TOKEN.findall(question))


def resolve_entity(name: str | None, known: frozenset[str]) -> str | None:
    """Map a model's entity string onto the graph's name for it, when one contains the other."""
    if name is None or name in known:
        return name
    padded = f" {name} "
    inside = [k for k in known if len(k) > 2 and f" {k} " in padded]
    if inside:
        return max(inside, key=len)
    around = [k for k in known if padded in f" {k} "]
    if len(around) == 1:
        return around[0]
    return name


def resolve_key(key: QueryKey, known: frozenset[str]) -> QueryKey:
    return QueryKey(
        subject=resolve_entity(key.subject, known),
        relation=key.relation,
        object=resolve_entity(key.object, known),
        negated=key.negated,
    )
