<!-- prompt_id: extract.v1 — hash computed at load time; never edit in place, bump to v2 -->
# Extraction prompt v1

> STATUS: skeleton. Owner: Pipeline & Agent Lead. Fill in Phase P1 (Week 3).
> Prompts are versioned files, never inline strings (ADR-014). Editing this file
> changes `prompt_id`, which changes `config_hash`, which means results from
> before and after are NOT comparable. Bump to `extract.v2.md` instead.

## Required sections (Appendix D)

1. **Task framing** — extract factual triples from a biomedical passage.
2. **Output JSON schema** — must match `verikg.common.schemas.Candidate`
   (subject/predicate/object terms + span offsets). Emit the schema literally.
3. **Span requirement as a hard constraint** — every triple carries the verbatim
   sentence span it came from, with character offsets into the passage. ADR-002:
   a triple without a resolvable span is rejected, not repaired.
4. **Few-shot examples** — 2-3, and one of them MUST be a negative example where
   the correct answer is an empty list.
5. **Prefer omission over speculation** — stated explicitly.

## Why the negative example matters

Every few-shot example that produces output teaches the model that output is
expected. Without a demonstrated empty result, recall goes up and precision
collapses on passages with no extractable relation — which is most passages.

## Template

```
TODO — draft, then pin the hash into configs/base.yaml
```
