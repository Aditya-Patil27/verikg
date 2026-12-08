"""Verified semantic cache: local key reading, the three cache modes, templated answers."""

from __future__ import annotations

from verikg.qa.embed import HashEmbedder
from verikg.qa.keys import QueryKey, is_negated, local_key, resolve_key
from verikg.qa.kg import Fact, FactIndex, entity_key, fact_id
from verikg.qa.parse import read_key
from verikg.qa.semcache import Mode, SemanticCache
from verikg.qa.service import answer_for


def _fact(s: str, p: str, o: str) -> Fact:
    return Fact(fact_id(s, p, o), s, "Chemical", p, o, "Gene", f"{s} {p} {o}.", "psg:t:1:0", "m")


def _index() -> FactIndex:
    idx = FactIndex()
    idx.add(_fact("aspirin", "increases", "TNF"))
    idx.add(_fact("aspirin", "decreases", "IL6"))
    idx.add(_fact("metformin", "activates", "AMPK"))
    return idx


KNOWN = _index().names()


def test_entity_key_folds_case_punctuation_and_articles() -> None:
    assert entity_key("The TNF-alpha") == "tnf alpha"


def test_local_key_reads_direction_relation_and_passive() -> None:
    assert local_key("Does aspirin raise TNF?", KNOWN) == QueryKey("aspirin", "increases", "tnf")
    assert local_key("Is TNF elevated by aspirin?", KNOWN) == QueryKey("aspirin", "increases", "tnf")
    assert local_key("Does aspirin lower TNF?", KNOWN) == QueryKey("aspirin", "decreases", "tnf")


def test_local_key_refuses_what_it_cannot_read() -> None:
    assert local_key("Does aspirin increase BRCA1?", KNOWN) is None  # unknown gene-like token
    assert local_key("Tell me about aspirin", KNOWN) is None  # no relation cue
    assert local_key("Does ibuprofen increase TNF?", KNOWN) is None  # subject unknown


def test_negation_is_lexical() -> None:
    assert is_negated("Doesn't aspirin increase TNF?")
    assert not is_negated("Does aspirin increase TNF?")


def test_read_key_rejects_unknown_relations_and_empty_keys() -> None:
    assert read_key('{"subject": "aspirin", "relation": "increases", "object": "TNF"}') == QueryKey(
        "aspirin", "increases", "tnf"
    )
    assert read_key('{"subject": "aspirin", "relation": "boosts", "object": "TNF"}') is None
    assert read_key('{"subject": null, "relation": "treats", "object": null}') is None
    assert read_key("no json here") is None


def test_resolve_key_maps_onto_graph_names() -> None:
    key = resolve_key(QueryKey("aspirin tablets", "increases", "tnf"), KNOWN)
    assert key.subject == "aspirin"


def _cache(mode: Mode, tau: float) -> tuple[SemanticCache, FactIndex]:
    idx = _index()
    cache = SemanticCache(HashEmbedder(), mode, tau)
    key = QueryKey("aspirin", "increases", "tnf")
    cache.put("Does aspirin increase TNF?", key, answer_for(key, idx), idx)
    return cache, idx


def test_plain_cache_serves_the_flipped_question_verified_does_not() -> None:
    flipped = "Does aspirin decrease TNF?"
    plain, idx = _cache(Mode.PLAIN, 0.5)
    assert plain.lookup(flipped, idx).hit  # the failure the verified cache exists for
    verified, idx = _cache(Mode.KEY, 0.5)
    look = verified.lookup(flipped, idx)
    assert not look.hit
    assert look.reason == "similar but different key"


def test_verified_cache_serves_a_paraphrase() -> None:
    verified, idx = _cache(Mode.KEY, 0.3)
    look = verified.lookup("Is TNF increased by aspirin?", idx)
    assert look.hit and look.reason == "similar and same key"


def test_verified_cache_retires_entries_when_the_graph_changes() -> None:
    verified, idx = _cache(Mode.KEY, 0.3)
    idx.add(_fact("aspirin", "decreases", "TNF"))
    look = verified.lookup("Does aspirin increase TNF?", idx)
    assert not look.hit and look.reason == "graph changed since cached"


def test_exact_cache_needs_identical_text() -> None:
    exact, idx = _cache(Mode.EXACT, 1.0)
    assert exact.lookup("does aspirin increase tnf", idx).hit
    assert not exact.lookup("Does aspirin raise TNF?", idx).hit


def test_answers_come_only_from_facts() -> None:
    idx = _index()
    assert answer_for(QueryKey("aspirin", "increases", "tnf"), idx)["verdict"] == "supported"
    assert answer_for(QueryKey("aspirin", "decreases", "tnf"), idx)["verdict"] == "contradicted"
    assert answer_for(QueryKey("aspirin", "activates", "tnf"), idx)["verdict"] == "related"
    assert answer_for(QueryKey("aspirin", "increases", "ampk"), idx)["verdict"] == "not_found"
    gone = answer_for(QueryKey("ibuprofen", "increases", "tnf"), idx)
    assert gone["verdict"] == "not_found" and gone["facts"] == []
    listed = answer_for(QueryKey("aspirin", None, None), idx)
    assert listed["verdict"] == "listed" and len(listed["facts"]) == 2


def test_abbreviations_in_evidence_become_aliases() -> None:
    idx = FactIndex()
    f = Fact(
        fact_id("metformin", "activates", "AMP-activated protein kinase"), "metformin", "Drug", "activates",
        "AMP-activated protein kinase", "Protein",
        "Metformin acts through AMP-activated protein kinase (AMPK).", "psg:t:2:0", "m",
    )  # fmt: skip
    idx.add(f)
    assert idx.canon("ampk") == "amp activated protein kinase"
    read = local_key("Is AMPK activated by metformin?", idx.names())
    assert read is not None
    from verikg.qa.semcache import normalise_key

    assert answer_for(normalise_key(read, idx), idx)["verdict"] == "supported"


def test_passive_without_by_is_read_as_passive() -> None:
    assert local_key("Is TNF raised in response to aspirin?", KNOWN) == QueryKey(
        "aspirin", "increases", "tnf"
    )


def test_entry_the_local_reader_disagrees_with_is_never_served() -> None:
    idx = _index()
    cache = SemanticCache(HashEmbedder(), Mode.KEY, 0.3)
    wrong = QueryKey("tnf", "increases", "aspirin")  # a model that misread the passive
    cache.put("Is TNF increased by aspirin?", wrong, {}, idx)
    assert not cache.entries[0].confirmed
    assert not cache.lookup("Is TNF raised in response to aspirin?", idx).hit
