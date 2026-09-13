<!-- prompt_id: retry/placebo.v1 — hash computed at load time; never edit in place, bump to v2 -->
# Retry prompt — placebo (content-free rejection notice)

**Meaning:** None. This is a control, not a treatment.

> STATUS: draft v1, not yet used by any recorded run. Owner: Pipeline & Agent Lead.
> Used by the `placebo` retry arm only. It is **not** one of the 8 reason-code
> prompts and has no `ReasonCode`.

## Why this file exists

Matched-budget studies of feedback vs blind resampling in code and math
(Olausson et al. 2023; Verma 2026, arXiv 2607.26117, which used a content-free
"placebo" failure notice) found blind resampling often ties or beats feedback.
Three arms separate the effects:

- `random` (A4-random): no feedback, the original request resampled with a new seed.
- `placebo` (this file): the model is told *that* its triple was rejected, but not *why*.
- `targeted` (A4): the model is told *why* (`prompts/retry/<code>.v1.md`).

`placebo` vs `random` measures the effect of being shown the rejected triple and
told it failed. `targeted` vs `placebo` measures the effect of the reason itself —
the actual claim of ADR-006.

## Rules for this template

1. Same passage and rejected-triple rendering as the targeted prompts.
2. **No** reason code, constraint text, or fixing guidance. Not even a hint.
3. Same output schema and the same escape hatch, so the arms differ only in
   the information given.
4. **Content failures only.** When a response is malformed (at attempt 0 or
   later), the placebo arm — like `targeted` and `random` — sends the shared
   format-repair prompt `prompts/retry/malformed.v1.md` instead of this one.
   "Your JSON did not parse" is format feedback, not content feedback, so all
   arms may receive it; it keeps the arms budget-matched after a parse failure.

## Template

```
You previously extracted a relation from a biomedical passage. It was rejected. Fix it or withdraw it.

PASSAGE
{{passage}}

REJECTED TRIPLE
{{rejected_triple}}

This triple was rejected.

OUTPUT
Return JSON only, in exactly the same shape as before:
{"triples": [{"subject": {"surface": "...", "type": "..."}, "predicate": {"surface": "..."}, "object": {"surface": "...", "type": "..."}, "span_text": "..."}]}
Give at most one triple: the corrected replacement for the rejected one. "span_text" must be copied character for character from the passage.

IF NO VALID TRIPLE EXISTS
If the passage does not state a relation that fixes this problem, answer {"triples": []}. That is a correct and welcome answer. Do not invent a triple, change the meaning, or use outside knowledge just to satisfy the rule above.

Answer:
```
