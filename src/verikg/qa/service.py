"""Ask and ingest: the two live paths of the demo.

``ask``    question -> cache -> (on a miss) parse -> graph lookup -> templated answer.
``ingest`` abstract -> small-model extraction with the judges and targeted retry ->
           Claude for the triples the small model could not get past the judges ->
           new facts in the graph (which retires cached answers about those entities).
"""

from __future__ import annotations

import hashlib
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from verikg.common.schemas import Passage
from verikg.qa.embed import Embedder
from verikg.qa.keys import SYMMETRIC, QueryKey
from verikg.qa.kg import Fact, FactIndex, entity_key, fact_id
from verikg.qa.parse import QuestionParser
from verikg.qa.semcache import SemanticCache, normalise_key

OPPOSITE: Mapping[str, str] = {
    "increases": "decreases", "decreases": "increases",
    "activates": "inhibits", "inhibits": "activates",
    "causes": "prevents", "prevents": "causes",
}  # fmt: skip


def _matches(fact: Fact, key: QueryKey, relation: str | None) -> bool:
    s, o = fact.subject_key, fact.object_key
    pairs = [(s, o)]
    if (relation or fact.predicate) in SYMMETRIC:
        pairs.append((o, s))
    for a, b in pairs:
        if key.subject is not None and a != key.subject:
            continue
        if key.object is not None and b != key.object:
            continue
        if relation is not None and fact.predicate != relation:
            continue
        return True
    return False


def answer_for(key: QueryKey, index: FactIndex) -> dict[str, Any]:
    """The graph's answer to ``key``. Templated from facts only; never generated text."""
    known = [e for e in key.entities() if e in index.by_entity]
    missing = [e for e in key.entities() if e not in index.by_entity]
    if missing:
        return {
            "verdict": "not_found",
            "text": f"The verified graph has no facts about {', '.join(missing)}.",
            "facts": [],
        }
    pool = {f.fact_id: f for e in known for f in index.about(e)}.values()

    def pick(relation: str | None) -> list[Fact]:
        return [f for f in pool if _matches(f, key, relation)]

    asks_yes_no = key.subject is not None and key.object is not None and key.relation is not None
    if asks_yes_no:
        assert key.relation is not None
        support = pick(key.relation)
        opposite = OPPOSITE.get(key.relation)
        against = pick(opposite) if opposite else []
        other = [f for f in pick(None) if f not in support and f not in against]
        if support and not against:
            verdict, head = "supported", "Yes, according to the verified graph."
        elif against and not support:
            verdict, head = "contradicted", f"No: the verified graph says it {opposite} it."
        elif support and against:
            verdict, head = "conflicting", "The sources disagree; both directions are reported."
        elif other:
            verdict, head = "related", "The graph links them, but not by that relation."
        else:
            verdict, head = "not_found", "The verified graph has no fact linking them."
        facts = support + against + other
        if key.negated and verdict in ("supported", "contradicted"):
            head += " (The question was phrased as a negation; the facts are given as stated.)"
    else:
        facts = pick(key.relation)
        verdict = "listed" if facts else "not_found"
        head = f"{len(facts)} verified fact(s)." if facts else "The verified graph has no matching fact."

    lines = [f'{f.subject} {f.predicate.replace("_", " ")} {f.object} — "{f.evidence}"' for f in facts[:10]]
    return {"verdict": verdict, "text": "\n".join([head, *lines]), "facts": [f.to_json() for f in facts]}


@dataclass
class QAService:
    index: FactIndex
    cache: SemanticCache
    parser: QuestionParser
    embedder: Embedder
    log: list[dict[str, Any]] = field(default_factory=list)

    def ask(self, question: str) -> dict[str, Any]:
        t0 = time.perf_counter()
        vec = self.embedder.embed([question])[0]
        look = self.cache.lookup(question, self.index, vector=vec)
        if look.hit and look.entry is not None:
            out = {
                **look.entry.answer,
                "cached": True,
                "cache_reason": look.reason,
                "similar_to": look.entry.question,
                "similarity": look.similarity,
                "key": look.entry.key.to_json(),
                "model_calls": [],
            }
        else:
            attempts = self.parser.parse(question)
            key = attempts[-1].key if attempts else None
            if key is not None:
                key = normalise_key(key, self.index)
            calls = [{"model_id": a.model_id, "ok": a.key is not None, "api": a.api_call} for a in attempts]
            if key is None:
                answer = {"verdict": "unparsed", "text": "I could not read that question.", "facts": []}
            else:
                answer = answer_for(key, self.index)
                self.cache.put(question, key, answer, self.index, vector=vec)
            out = {
                **answer,
                "cached": False,
                "cache_reason": look.reason,
                "similarity": look.similarity,
                "key": key.to_json() if key else None,
                "model_calls": calls,
            }
        out["ms"] = round((time.perf_counter() - t0) * 1000, 1)
        self.log.append({"question": question, **{k: out[k] for k in ("verdict", "cached", "ms")}})
        return out


def passage_from_text(text: str) -> Passage:
    digest = hashlib.sha256(text.encode()).hexdigest()[:16]
    return Passage(
        passage_id=f"psg:live:{digest}:0",
        doc_id=f"doc:live:{digest}",
        start=0,
        end=len(text),
        text=text,
        segmenter_id="live.whole.v1",
    )


@dataclass(frozen=True)
class Extractor:
    """One model's retry controller, built by the caller (see ``verikg.qa.build``)."""

    model_id: str
    process: Callable[[Passage], Any]  # -> verikg.retry.controller.PassageOutcome


def ingest(text: str, index: FactIndex, extractors: list[Extractor]) -> dict[str, Any]:
    """Extract, judge and retry with each model in turn; later models only add what earlier ones missed."""
    passage = passage_from_text(text.strip())
    report: list[dict[str, Any]] = []
    for ex in extractors:
        out = ex.process(passage)
        by_id = {c.cand_id: c for c in out.candidates}
        accepted = [by_id[c] for c in out.accepted_cand_ids]
        added: list[dict[str, Any]] = []
        for c in accepted:
            fact = Fact(
                fact_id=fact_id(c.subject.surface, c.predicate.surface, c.object.surface),
                subject=c.subject.surface,
                subject_type=c.subject.type,
                predicate=c.predicate.surface,
                object=c.object.surface,
                object_type=c.object.type,
                evidence=c.span_text,
                passage_id=passage.passage_id,
                model_id=c.model_id,
            )
            if index.add(fact):
                added.append(fact.to_json() | {"attempt": c.attempt_index})
        rejected = [
            {
                "triple": f"{c.subject.surface} {c.predicate.surface} {c.object.surface}",
                "attempt": c.attempt_index,
            }
            for c in out.candidates
            if c.cand_id not in set(out.accepted_cand_ids)
        ]
        report.append(
            {
                "model_id": ex.model_id,
                "proposed": out.n_candidates_attempt0,
                "failed_first_try": out.n_failed_attempt0,
                "accepted": len(accepted),
                "new_facts": added,
                "rejected": rejected,
            }
        )
        # Escalate only when the small model left failures it could not repair.
        unrepaired = out.n_failed_attempt0 - sum(c.attempt_index > 0 for c in accepted)
        if unrepaired <= 0 and out.n_candidates_attempt0 > 0:
            break
    return {
        "passage_id": passage.passage_id,
        "models": report,
        "graph_size": len(index),
        "at": datetime.now(UTC).isoformat(),
    }


def known_entities(index: FactIndex) -> list[str]:
    return sorted(index.surfaces.get(k, k) for k in index.by_entity)


__all__ = ["OPPOSITE", "Extractor", "QAService", "answer_for", "entity_key", "ingest", "known_entities"]
