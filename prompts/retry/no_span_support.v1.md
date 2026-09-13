<!-- prompt_id: retry/no_span_support.v1 — hash computed at load time; never edit in place, bump to v2 -->
# Retry prompt — `NO_SPAN_SUPPORT`

**Meaning:** Triple not entailed by the cited span
**Starting retry-worthiness hypothesis:** low (Appendix C — measure this on `dev`, do not assume it)

> STATUS: skeleton. Owner: Pipeline & Agent Lead. Fill before Phase P4 (Week 11).
> Per ADR-006 this prompt must name the *specific* violated constraint. A generic
> "that was wrong, try again" makes this the A4-random control, not the treatment.

## Required sections

1. **Original passage** — verbatim, with offsets.
2. **The rejected triple** — exactly as extracted.
3. **The violated constraint, in plain language** — from `Verdict.detail`, not the bare code.
4. **What a valid alternative looks like for this reason** — reason-specific guidance.
5. **Output schema** — identical to `prompts/extract.v1.md`. Never a variant schema.
6. **The escape hatch** — an explicit, first-class option to answer
   *"no valid triple exists in this span"*.

## Why section 6 is not optional

Without a way to decline, the model will invent a triple that satisfies the stated
constraint. That converts this system from a hallucination filter into a
hallucination amplifier, and the failure is invisible in aggregate precision
because the invented triples are schema-valid by construction.

## Template

```
You previously extracted a relation from a biomedical passage. A checker rejected it. Fix it or withdraw it.

PASSAGE
{{passage}}

REJECTED TRIPLE
{{rejected_triple}}

WHY IT WAS REJECTED
{{detail}}

HOW TO FIX THIS KIND OF PROBLEM
The quoted evidence does not actually state this relation.
- Re-read the passage. Keep the triple only if some sentence states it directly, and quote that sentence.
- If the evidence states a weaker or different relation (e.g. an association, not a cause), use that predicate instead.
- Speculative ("may", "might") or negated statements do not count as support.
- If nothing in the passage states it, the triple was a hallucination: withdraw it.

OUTPUT
Return JSON only, in exactly the same shape as before:
{"triples": [{"subject": {"surface": "...", "type": "..."}, "predicate": {"surface": "..."}, "object": {"surface": "...", "type": "..."}, "span_text": "..."}]}
Give at most one triple: the corrected replacement for the rejected one. "span_text" must be copied character for character from the passage.

IF NO VALID TRIPLE EXISTS
If the passage does not state a relation that fixes this problem, answer {"triples": []}. That is a correct and welcome answer. Do not invent a triple, change the meaning, or use outside knowledge just to satisfy the rule above.

Answer:
```
