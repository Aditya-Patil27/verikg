"""Three caches over the same store, so one benchmark can compare them.

``exact``    serves a stored answer when the normalised question text is identical.
``plain``    serves the nearest stored answer when cosine similarity >= tau
             (the usual semantic cache).
``nli``      takes the plain candidates (top 3) and serves the first that a small
             cross-encoder judges equivalent in both directions (a learned check).
``key``      takes the plain candidates in similarity order and serves the first
             whose :class:`QueryKey` (read locally, no model) equals the new
             question's, and whose entities have not gained facts since it was
             stored. Anything else is a miss.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

import numpy as np

from verikg.qa.embed import Embedder
from verikg.qa.keys import QueryKey, local_key, resolve_key
from verikg.qa.kg import FactIndex, entity_key


def normalise_key(key: QueryKey, index: FactIndex) -> QueryKey:
    """Map a key's entity names onto the graph's: containment first, then abbreviations."""
    k = resolve_key(key, index.names())
    return QueryKey(index.canon(k.subject), k.relation, index.canon(k.object), k.negated)


class Mode(StrEnum):
    EXACT = "exact"
    PLAIN = "plain"
    KEY = "key"  # rule-read key must match (baseline)
    NLI = "nli"  # learned two-way equivalence check (the method)


@dataclass(frozen=True)
class Entry:
    question: str
    norm: str
    vector: list[float]
    key: QueryKey  # the key the answer was computed for (from the parser)
    answer: dict[str, Any]
    versions: tuple[int, ...]
    #: The local reader read the stored question the same way the model did. Only
    #: confirmed entries are served by the verified cache: two independent readers agree.
    confirmed: bool = False


@dataclass(frozen=True)
class Lookup:
    hit: bool
    entry: Entry | None = None
    similarity: float | None = None
    reason: str = ""


@dataclass
class SemanticCache:
    embedder: Embedder
    mode: Mode = Mode.NLI
    tau: float = 0.85
    #: Mode.NLI: (question, [cached questions]) -> two-way equivalence scores in [0, 1].
    equiv: Callable[[str, list[str]], list[float]] | None = None
    theta: float = 0.5
    top_k: int = 3
    entries: list[Entry] = field(default_factory=list)
    _mat: Any = field(default=None, repr=False)

    def lookup(self, question: str, index: FactIndex, vector: list[float] | None = None) -> Lookup:
        norm = entity_key(question)
        if self.mode is Mode.EXACT:
            for e in self.entries:
                if e.norm == norm:
                    return Lookup(True, e, 1.0, "exact text")
            return Lookup(False, reason="no identical question")

        if not self.entries:
            return Lookup(False, reason="cache empty")
        vec = vector if vector is not None else self.embedder.embed([question])[0]
        sims = self._mat @ np.asarray(vec, dtype=np.float32)
        order = np.argsort(-sims)
        best = float(sims[order[0]])
        above = [(float(sims[i]), self.entries[i]) for i in order if sims[i] >= self.tau]
        if not above:
            return Lookup(False, similarity=best, reason=f"nearest {best:.3f} < tau")
        if self.mode is Mode.PLAIN:
            s, e = above[0]
            return Lookup(True, e, s, "similar")
        if self.mode is Mode.NLI:
            assert self.equiv is not None, "Mode.NLI needs an equiv scorer"
            top = above[: self.top_k]
            scores = self.equiv(question, [e.question for _, e in top])
            for (s, e), p in zip(top, scores, strict=True):
                if p < self.theta:
                    continue
                if index.version_of(e.key.entities()) != e.versions:
                    return Lookup(False, e, s, "graph changed since cached")
                return Lookup(True, e, s, f"similar and judged equivalent ({p:.2f})")
            return Lookup(False, similarity=above[0][0], reason="similar but judged different")

        read = local_key(question, index.names())
        if read is None:
            return Lookup(False, similarity=above[0][0], reason="question not readable locally")
        new_key = normalise_key(read, index)
        for s, e in above:
            if not e.confirmed or e.key.canonical() != new_key.canonical():
                continue
            if index.version_of(e.key.entities()) != e.versions:
                return Lookup(False, e, s, "graph changed since cached")
            return Lookup(True, e, s, "similar and same key")
        return Lookup(False, similarity=above[0][0], reason="similar but different key")

    def put(self, question: str, key: QueryKey, answer: dict[str, Any], index: FactIndex,
            vector: list[float] | None = None) -> Entry:  # fmt: skip
        vec = vector if vector is not None else self.embedder.embed([question])[0]
        own = local_key(question, index.names())
        entry = Entry(
            question=question,
            norm=entity_key(question),
            vector=vec,
            key=key,
            answer=answer,
            versions=index.version_of(key.entities()),
            confirmed=own is not None and normalise_key(own, index).canonical() == key.canonical(),
        )
        self.entries.append(entry)
        row = np.asarray(vec, dtype=np.float32)[None, :]
        self._mat = row if self._mat is None else np.vstack([self._mat, row])
        return entry
