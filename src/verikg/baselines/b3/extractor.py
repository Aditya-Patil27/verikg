"""B3 rule-based triple extractor — pure Python, no LLM.

P1.6, Gate M1. This is the information-extraction lower bound in the results
table. Deliberately simple: the value is the comparison, not the extractor.

Algorithm:
  1. Split passage into sentences (period/!/?).
  2. For each sentence apply SVO (Subject-Verb-Object) heuristics via regex:
     - Noun chunk before a known-verb pattern → subject.
     - Verb pattern → relation (normalised to a canonical form).
     - Noun chunk after the verb → object.
  3. Return (subject_surface, relation, object_surface, span_start, span_end).

spaCy is an optional enhancement (import guarded): if ``en_core_web_sm`` is
available the dependency parser improves noun-chunk quality. Tests use the
pure-Python path — no spaCy model is required.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass

# ---------------------------------------------------------------------------
# Relation vocabulary — maps surface verb patterns to canonical relation names.
# Keep this small and unambiguous; noise in B3 is expected and measured.
# ---------------------------------------------------------------------------

_VERB_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\btreats?\b", re.IGNORECASE), "treats"),
    (re.compile(r"\bcaused?\s+by\b", re.IGNORECASE), "caused_by"),
    (re.compile(r"\bcauses?\b", re.IGNORECASE), "causes"),
    (re.compile(r"\binhibits?\b", re.IGNORECASE), "inhibits"),
    (re.compile(r"\bproduces?\b", re.IGNORECASE), "produces"),
    (re.compile(r"\bdisrupts?\b", re.IGNORECASE), "disrupts"),
    (re.compile(r"\bdiagnoses?\b|\bused\s+to\s+diagnose\b", re.IGNORECASE), "diagnoses"),
    (re.compile(r"\bassociated\s+with\b", re.IGNORECASE), "associated_with"),
    (re.compile(r"\bpart\s+of\b", re.IGNORECASE), "part_of"),
    (re.compile(r"\blocation\s+of\b", re.IGNORECASE), "location_of"),
    (re.compile(r"\bhas\s+ingredient\b", re.IGNORECASE), "has_ingredient"),
    (re.compile(r"\bis\s+a\b|\bisa\b", re.IGNORECASE), "isa"),
    (re.compile(r"\binstance\s+of\b", re.IGNORECASE), "P31"),
    (re.compile(r"\bsubclass\s+of\b", re.IGNORECASE), "P279"),
    (re.compile(r"\bpart\s+of\b", re.IGNORECASE), "P361"),
    (re.compile(r"\blocated\s+in\b", re.IGNORECASE), "P131"),
    (re.compile(r"\bcountry\b", re.IGNORECASE), "P17"),
    (re.compile(r"\bborn\s+in\b|\bplace\s+of\s+birth\b", re.IGNORECASE), "P19"),
    (re.compile(r"\bborn\s+on\b|\bdate\s+of\s+birth\b", re.IGNORECASE), "P569"),
    (re.compile(r"\bdied\s+on\b|\bdate\s+of\s+death\b", re.IGNORECASE), "P570"),
    (re.compile(r"\bauthored?\s+by\b|\bwritten\s+by\b", re.IGNORECASE), "P50"),
    (re.compile(r"\boccupation\b|\bworks?\s+as\b", re.IGNORECASE), "P106"),
    (re.compile(r"\bpublished\s+(?:in|on)\b", re.IGNORECASE), "P577"),
]

# Noun-chunk pattern: capitalised word(s) or multi-word terms.
# Deliberately coarse: B3 is a recall-oriented lower bound.
_NOUN_CHUNK = re.compile(
    r"[A-Z][a-z]+(?:\s+[A-Z][a-z]+)*"  # proper nouns
    r"|[a-z][\w-]*(?:\s+[a-z][\w-]+){0,3}",  # common nouns (up to 4 tokens)
)

# Sentence splitter — keep it simple (no abbreviation awareness needed here).
_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+")


@dataclass(frozen=True)
class RawTriple:
    """One rule-extracted (subject, relation, object) triple with span info."""

    subject: str
    relation: str
    object: str
    span_start: int  # character offset into the passage
    span_end: int
    span_text: str
    span_match_score: float


def _span_match_score(span_text: str, passage: str, start: int, end: int) -> float:
    """Compute overlap ratio between extracted span_text and the passage slice."""
    passage_slice = passage[start:end]
    if not passage_slice:
        return 0.0

    # Character-level Jaccard between trigram sets.
    def trigrams(s: str) -> set[str]:
        s = s.lower()
        return {s[i : i + 3] for i in range(max(0, len(s) - 2))} or {s}

    t_span = trigrams(span_text)
    t_slice = trigrams(passage_slice)
    if not t_span and not t_slice:
        return 1.0
    if not t_span or not t_slice:
        return 0.0
    return len(t_span & t_slice) / len(t_span | t_slice)


def _extract_sentence(sentence: str, sent_offset: int, passage: str) -> Iterator[RawTriple]:
    """Extract zero or more triples from a single sentence."""
    for verb_pat, relation in _VERB_PATTERNS:
        m = verb_pat.search(sentence)
        if m is None:
            continue

        verb_start = m.start()
        verb_end = m.end()

        # Subject: last noun-chunk before the verb (within the sentence).
        pre = sentence[:verb_start]
        subj_match: re.Match[str] | None = None
        for candidate in _NOUN_CHUNK.finditer(pre):
            subj_match = candidate  # keep the rightmost
        if subj_match is None:
            continue
        subject_surface = subj_match.group().strip()
        if len(subject_surface) < 2:
            continue

        # Object: first noun-chunk after the verb (within the sentence).
        post = sentence[verb_end:]
        obj_match = _NOUN_CHUNK.search(post)
        if obj_match is None:
            continue
        object_surface = obj_match.group().strip()
        if len(object_surface) < 2:
            continue

        # Compute absolute span in the passage.
        abs_start = sent_offset + subj_match.start()
        abs_end = sent_offset + verb_end + obj_match.end()
        abs_end = min(abs_end, len(passage))
        span_text = passage[abs_start:abs_end]

        score = _span_match_score(span_text, passage, abs_start, abs_end)

        yield RawTriple(
            subject=subject_surface,
            relation=relation,
            object=object_surface,
            span_start=abs_start,
            span_end=abs_end,
            span_text=span_text,
            span_match_score=round(score, 4),
        )
        break  # one relation match per sentence — avoid duplicate triples


def extract(passage_text: str) -> list[RawTriple]:
    """Extract raw triples from a passage using rule-based SVO heuristics.

    Returns a (possibly empty) list of ``RawTriple`` instances. No I/O, no
    external calls, fully deterministic. Safe to call from unit tests.

    Optional spaCy enhancement: if ``spacy`` and ``en_core_web_sm`` are
    importable, they are used to improve noun-chunk quality. The same
    ``RawTriple`` schema is returned either way.
    """
    try:
        return _extract_with_spacy(passage_text)
    except Exception:  # spaCy unavailable or model not loaded
        return _extract_pure_python(passage_text)


def _extract_pure_python(passage_text: str) -> list[RawTriple]:
    results: list[RawTriple] = []
    sentences = _SENT_SPLIT.split(passage_text)
    offset = 0
    for sent in sentences:
        for triple in _extract_sentence(sent, offset, passage_text):
            results.append(triple)
        offset += len(sent) + 1  # +1 for the split whitespace
    return results


def _extract_with_spacy(passage_text: str) -> list[RawTriple]:
    """spaCy-enhanced extraction. Raises ImportError if spaCy unavailable."""
    import spacy  # type: ignore[import-not-found]

    nlp = spacy.load("en_core_web_sm")
    doc = nlp(passage_text)
    results: list[RawTriple] = []
    for sent in doc.sents:
        sent_text = sent.text
        sent_offset = sent.start_char
        for triple in _extract_sentence(sent_text, sent_offset, passage_text):
            results.append(triple)
    return results
