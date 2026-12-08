"""The verified fact index: accepted triples, their evidence, and an entity gazetteer.

Only triples with no failing verdict enter. Each fact keeps the evidence span and
the model that proposed it, so an answer can quote its source and say who read it.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

import orjson

_NON_WORD = re.compile(r"[^a-z0-9α-ω]+")  # noqa: RUF001  (keeps Greek letters, as in TNF-alpha)
_ARTICLE = re.compile(r"^(the|a|an) ")


def entity_key(surface: str) -> str:
    """Lower case, punctuation folded to single spaces. ``TNF-alpha`` and ``tnf alpha`` meet."""
    key = _NON_WORD.sub(" ", surface.lower()).strip()
    return _ARTICLE.sub("", key)


@dataclass(frozen=True)
class Fact:
    fact_id: str
    subject: str
    subject_type: str | None
    predicate: str
    object: str
    object_type: str | None
    evidence: str
    passage_id: str
    model_id: str

    @property
    def subject_key(self) -> str:
        return entity_key(self.subject)

    @property
    def object_key(self) -> str:
        return entity_key(self.object)

    def to_json(self) -> dict[str, str | None]:
        return {
            "fact_id": self.fact_id,
            "subject": self.subject,
            "subject_type": self.subject_type,
            "predicate": self.predicate,
            "object": self.object,
            "object_type": self.object_type,
            "evidence": self.evidence,
            "passage_id": self.passage_id,
            "model_id": self.model_id,
        }


@dataclass
class FactIndex:
    """Facts by entity, plus a version counter per entity for cache freshness."""

    facts: dict[str, Fact] = field(default_factory=dict)
    by_entity: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))
    surfaces: dict[str, str] = field(default_factory=dict)  # key -> a display surface
    entity_version: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    #: Abbreviation key -> entity key, read from "Long Name (ABBR)" in the evidence.
    aliases: dict[str, str] = field(default_factory=dict)
    _names: frozenset[str] | None = field(default=None, repr=False)

    def add(self, fact: Fact) -> bool:
        """Add one fact. False when an identical (s, p, o) is already present."""
        if fact.fact_id in self.facts:
            return False
        self.facts[fact.fact_id] = fact
        self._names = None
        for surface in (fact.subject, fact.object):
            key = entity_key(surface)
            if not key:
                continue
            self.by_entity[key].add(fact.fact_id)
            self.surfaces.setdefault(key, surface)
            self.entity_version[key] += 1
            for abbr in abbreviations(surface, fact.evidence):
                if abbr not in self.by_entity:
                    self.aliases.setdefault(abbr, key)
        return True

    def names(self) -> frozenset[str]:
        """Every name a question may use: entity keys and their abbreviations. Cached until the next add."""
        if self._names is None:
            self._names = frozenset(self.by_entity) | frozenset(self.aliases)
        return self._names

    def canon(self, name: str | None) -> str | None:
        if name is None or name in self.by_entity:
            return name
        return self.aliases.get(name, name)

    def about(self, key: str) -> list[Fact]:
        return [self.facts[f] for f in sorted(self.by_entity.get(key, ()))]

    def version_of(self, keys: Iterable[str]) -> tuple[int, ...]:
        return tuple(self.entity_version.get(k, 0) for k in keys)

    def __len__(self) -> int:
        return len(self.facts)


_ABBR = re.compile(r"\(\s*([A-Za-z][A-Za-z0-9α-ω-]{1,11})\s*\)")  # noqa: RUF001


def abbreviations(surface: str, evidence: str) -> list[str]:
    """Keys of abbreviations defined right after ``surface`` in ``evidence``: "... kinase (AMPK)"."""
    out = []
    low = evidence.lower()
    start = low.find(surface.lower())
    while start != -1:
        m = _ABBR.match(evidence, start + len(surface)) or _ABBR.match(evidence, start + len(surface) + 1)
        if m:
            key = entity_key(m.group(1))
            if key and key != entity_key(surface):
                out.append(key)
        start = low.find(surface.lower(), start + 1)
    return out


def fact_id(subject: str, predicate: str, obj: str) -> str:
    import hashlib

    raw = f"{entity_key(subject)}\x00{predicate}\x00{entity_key(obj)}"
    return "fact:" + hashlib.sha256(raw.encode()).hexdigest()[:16]


def load_run(index: FactIndex, run_dir: Path) -> int:
    """Add every accepted candidate of one run directory. Returns how many were new.

    Accepted = at least one verdict and none of them ``fail``. A candidate judged by
    nobody is not verified, so it does not count.
    """
    decisions: dict[str, list[str]] = defaultdict(list)
    for line in (run_dir / "verdicts.jsonl").read_bytes().splitlines():
        if line.strip():
            row = orjson.loads(line)
            decisions[row["cand_id"]].append(row["decision"])
    added = 0
    for line in (run_dir / "candidates.jsonl").read_bytes().splitlines():
        if not line.strip():
            continue
        row = orjson.loads(line)
        got = decisions.get(row["cand_id"])
        if not got or "fail" in got:
            continue
        s, p, o = row["subject"], row["predicate"], row["object"]
        added += index.add(
            Fact(
                fact_id=fact_id(s["surface"], p["surface"], o["surface"]),
                subject=s["surface"],
                subject_type=s.get("type"),
                predicate=p["surface"],
                object=o["surface"],
                object_type=o.get("type"),
                evidence=row["span_text"],
                passage_id=row["passage_id"],
                model_id=row["model_id"],
            )
        )
    return added
