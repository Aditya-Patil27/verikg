# ADR-021 — The cache key is the whole request; "params" is defined exhaustively

- **Status:** Accepted
- **Date:** 2026-08-20
- **Deciders:** Aditya Patil
- **Affects:** ADR-009 (refines), NFR-4, `src/verikg/common/cache.py`, every run

## Context

ADR-009 specifies the key as `sha256(model_id + prompt_text + params)`. That is
the right shape, and it is what the code does. But ADR-009 never says what counts
as **`params`** — and that gap is where the bug lives.

The failure is asymmetric, which is what makes it dangerous:

- Leave a field **out** of the key and two genuinely different requests collide.
  A hit is returned for a call that was never made. Nothing raises. The run
  completes. The results are quietly wrong, and no test in the suite would catch
  it — the number simply comes out different from the one that should have been.
- Put a field **in** unnecessarily and the only cost is a lower hit rate: more
  free-tier calls, a slower run. Recoverable.

Under ADR-019 a wrong key is also expensive in a second way: discovering it late
means re-spending calls that cannot be re-bought, at 500–1,000/day, inside a
6-week deadline.

## Decision

The key is derived from the **entire `LLMRequest` model**, serialized
canonically, never from a hand-written field list. A field added to `LLMRequest`
tomorrow enters the key automatically. This is enforced by a test driven from
`LLMRequest.model_fields`, with a guard asserting every field has a mutation case,
so a new field cannot silently escape the key.

`params` is therefore defined exhaustively as everything in that model:
`provider`, `model_id`, `prompt_text`, `system_prompt`, `temperature`,
`max_tokens`, `top_p`, `response_format` — plus a `cache_version` integer outside
it.

Four points that are not obvious:

- **`prompt_text` is the final text**, after variable substitution. The passage is
  already inside it, so `passage_id` is not keyed separately.
- **`provider` is part of the key** even when the model name matches. The same
  model served by two providers can answer differently, and ADR-019's
  one-run-one-model rule depends on being able to tell them apart.
- **`response_format` is part of the key.** The forced-JSON schema changes the
  output, so it changes the answer (D-06).
- **`cache_version`** is a hand-bumped escape hatch. Invalidating everything is a
  one-line change, not a deletion.

Serialization is canonical — sorted keys recursively, no whitespace variance,
explicit UTF-8 — so a nested schema dict hashes identically however it was built.

`put()` writes the **full request** beside the response, and `get()` verifies it
on every hit. Two failures get two answers: an entry that cannot be read (corrupt,
truncated) is a **miss** and costs one API call; an entry that reads fine but was
stored for a *different* request raises `CacheKeyCollisionError`. Swallowing the
second as a miss would paper over the exact bug this ADR exists to prevent, and
silently returning a fresh API answer would hide it permanently.

Writes are atomic (temp file, fsync, `os.replace`). A multi-day free-tier run will
be interrupted mid-write; a half-written entry that still parses as valid JSON is
a corrupted result that no test would catch.

## Consequences

- (+) The silent-collision failure mode is closed by construction, and the audit
  ADR-009 implies is actually run — on every hit, not on demand.
- (+) A collision surfaces as a loud, named exception carrying the differing
  fields, rather than as an unexplained number.
- (−) A lower hit rate than a minimal key would give. Accepted: the trade is
  deliberate and runs in the safe direction.
- (−) Every entry stores the request as well as the response, roughly doubling
  small-entry size. ADR-009 already flags cache growth to tens of GB and calls for
  compression and a manifest.
- (−) Verifying on read costs one extra parse per hit. Negligible against a
  network call, and it buys the only defence against the failure above.

**Revisit if:** the hit rate is suspiciously near 100% on runs that should differ
— stop and audit, a field is probably missing — or if entry size becomes the
binding storage constraint.

## Alternatives considered

| Option | Why not (yet) |
|---|---|
| Hand-written field list, as ADR-009 implies | Correct on the day it is written and wrong the first time someone adds a field. The failure is silent. |
| Minimal key (`model_id` + `prompt_text` only) | Higher hit rate, but `temperature`, `response_format` and `provider` all change the answer. Collisions by construction. |
| Store only the response, audit on demand | The audit then never happens. The stored request has to be checked automatically or it is decoration. |
| Treat a mismatched entry as a miss | Hides a key bug permanently and re-spends the call. The one outcome worse than crashing. |
