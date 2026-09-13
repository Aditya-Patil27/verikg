<!-- prompt_id: retry/span_unresolvable.v1 — hash computed at load time; never edit in place, bump to v2 -->
# Retry prompt — `SPAN_UNRESOLVABLE`

**Meaning:** Returned span doesn't match the passage
**Starting retry-worthiness hypothesis:** high (Appendix C — measure this on `dev`, do not assume it)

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
The quoted evidence could not be found in the passage.
- Copy the evidence again, character for character, from the passage: same spelling, same punctuation, no "...", no paraphrase.
- Quote one sentence or clause; do not stitch words from different sentences together.
- Keep the subject, predicate and object the same unless the exact quote shows they were wrong.

OUTPUT
Return JSON only, in exactly the same shape as before:
{"triples": [{"subject": {"surface": "...", "type": "..."}, "predicate": {"surface": "..."}, "object": {"surface": "...", "type": "..."}, "span_text": "..."}]}
Give at most one triple: the corrected replacement for the rejected one. "span_text" must be copied character for character from the passage.

IF NO VALID TRIPLE EXISTS
If the passage does not state a relation that fixes this problem, answer {"triples": []}. That is a correct and welcome answer. Do not invent a triple, change the meaning, or use outside knowledge just to satisfy the rule above.

Answer:
```
