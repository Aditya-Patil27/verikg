<!-- prompt_id: retry/cardinality_violation.v1 — hash computed at load time; never edit in place, bump to v2 -->
# Retry prompt — `CARDINALITY_VIOLATION`

**Meaning:** Violates a functional/cardinality constraint
**Starting retry-worthiness hypothesis:** medium (Appendix C — measure this on `dev`, do not assume it)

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
TODO — draft, then pin the hash into configs/base.yaml
```
