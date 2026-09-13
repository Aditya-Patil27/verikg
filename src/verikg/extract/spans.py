"""Span re-anchoring: turn the model's quoted evidence into real offsets (ADR-002, P1.3).

The model is asked for the verbatim ``span_text`` only, never for character
offsets. LLMs count characters badly, and an offset that is off by three is a
span that silently points at the wrong words. Offsets are therefore *computed
here*, by locating the quoted text inside the passage.

Three tiers, cheapest first:

1. **Exact** substring match — score 1.0.
2. **Normalised** match — case and runs of whitespace ignored. Still 1.0: the
   words are the passage's words, only the model's formatting differed.
3. **Fuzzy** match over word-aligned windows of the passage — score is the
   ``difflib`` similarity ratio. Accepted only at or above ``floor``.

Below the floor the span is *unresolvable* and the triple is rejected, not
repaired (ADR-002). The score is kept on every candidate, because the guide makes
span match quality a reported diagnostic in its own right.

Pure standard library on purpose: ``difflib`` is deterministic, which a paper
number needs, and adding a fuzzy-matching dependency buys speed nothing here needs.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Final

__all__ = ["DEFAULT_SPAN_MATCH_FLOOR", "SpanMatch", "resolve_span"]

#: Starting value, not a tuned one. Tune on ``dev`` only, and record the chosen
#: value in ``configs/base.yaml`` so it enters the config hash.
DEFAULT_SPAN_MATCH_FLOOR: Final[float] = 0.9

#: Windows tried around the quoted length. A paraphrased span is rarely more
#: than a fifth longer or shorter than the text it paraphrases.
_LENGTH_SLACK: Final[float] = 0.2

_WORD: Final[re.Pattern[str]] = re.compile(r"\S+")


@dataclass(frozen=True)
class SpanMatch:
    """Where the quoted evidence sits in the passage, and how well it matched."""

    start: int
    end: int
    text: str
    score: float
    method: str  # "exact" | "normalised" | "fuzzy"


def _normalise(text: str) -> tuple[str, list[int]]:
    """Lower-case and collapse whitespace, keeping a map back to original offsets.

    ``index[i]`` is the offset in ``text`` of character ``i`` of the result, so a
    match found in normalised space converts back to real passage offsets.
    """
    out: list[str] = []
    index: list[int] = []
    pending_space = False
    for pos, ch in enumerate(text):
        if ch.isspace():
            pending_space = bool(out)
            continue
        if pending_space:
            out.append(" ")
            index.append(pos - 1)
            pending_space = False
        out.append(ch.lower())
        index.append(pos)
    return "".join(out), index


def resolve_span(
    span_text: str, passage: str, *, floor: float = DEFAULT_SPAN_MATCH_FLOOR
) -> SpanMatch | None:
    """Locate ``span_text`` in ``passage``. ``None`` means unresolvable.

    When the same text occurs twice, the first occurrence wins. That is a real
    ambiguity, not a bug: both locations contain identical evidence, so either
    supports the triple equally.
    """
    quote = span_text.strip()
    if not quote or not passage:
        return None

    start = passage.find(quote)
    if start >= 0:
        return SpanMatch(start, start + len(quote), quote, 1.0, "exact")

    norm_quote, _ = _normalise(quote)
    norm_passage, index = _normalise(passage)
    at = norm_passage.find(norm_quote)
    if at >= 0 and norm_quote:
        begin = index[at]
        end = index[at + len(norm_quote) - 1] + 1
        return SpanMatch(begin, end, passage[begin:end], 1.0, "normalised")

    return _fuzzy(norm_quote, passage, floor)


def _fuzzy(norm_quote: str, passage: str, floor: float) -> SpanMatch | None:
    """Best word-aligned window of the passage, if it clears ``floor``.

    Windows start and end on word boundaries so a match never cuts a word in
    half, which would make ``span_text`` read as evidence nobody wrote.
    """
    words = [(m.start(), m.end()) for m in _WORD.finditer(passage)]
    if not words:
        return None
    target = len(norm_quote)
    lo = target * (1 - _LENGTH_SLACK)
    hi = target * (1 + _LENGTH_SLACK)

    matcher = SequenceMatcher(autojunk=False)
    matcher.set_seq2(norm_quote)
    best: tuple[float, int, int] | None = None

    for i, (w_start, _) in enumerate(words):
        for w_end in (end for _, end in words[i:]):
            length = w_end - w_start
            if length < lo:
                continue
            if length > hi:
                break
            window, _ = _normalise(passage[w_start:w_end])
            matcher.set_seq1(window)
            # Cheap upper bounds first; ratio() is the expensive call.
            bar = best[0] if best else floor
            if matcher.real_quick_ratio() < bar or matcher.quick_ratio() < bar:
                continue
            score = matcher.ratio()
            if score >= floor and (best is None or score > best[0]):
                best = (score, w_start, w_end)

    if best is None:
        return None
    score, begin, end = best
    return SpanMatch(begin, end, passage[begin:end], round(score, 4), "fuzzy")
