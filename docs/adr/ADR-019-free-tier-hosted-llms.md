# ADR-019 — Free-tier hosted LLMs only; one provider and one pinned version per run

- **Status:** Accepted — pinned by ADR-022 (2026-09-14), which also changed the provider to Groq
- **Date:** 2026-08-20
- **Deciders:** Aditya Patil
- **Affects:** ADR-001 (amends), FR-2, FR-3.1, NFR-1, NFR-2, O5, `configs/base.yaml`

## Context

ADR-001 chose hosted API LLMs on the strength of the proposal's practical pitch
(p. 56): "a CPU laptop and an API budget is sufficient". Half of that premise no
longer holds. **The API budget is ₹0.** There is no paid tier, and the available
local hardware is a 6 GB GPU — enough to test that code runs, not enough to
produce the paper's numbers.

ADR-001 is not wrong. Its conclusion — hosted API, swappable interface, pinned
version — survives intact. What breaks is the unstated assumption that calls can
be bought. On a free tier they cannot, and that changes the engineering in ways
ADR-001 did not have to consider:

- A wasted call is not a wasted rupee, it is a wasted **day**. Roughly 10–12k
  unique calls are needed across the project against a shared free ceiling of
  500–1,000/day, which is ~12–20 days of continuous running inside a 6-week
  deadline (2026-09-30). That works only if nothing needs re-running.
- ADR-001's model-deprecation mitigation ("cache every response") stops being
  prudence and becomes the schedule itself. See ADR-021.
- `NFR-1`'s "500 passages/hour" is not achievable on a free tier and is
  superseded by the measured-throughput posture in D-04.

## Decision

Every number in the paper comes from a **free-tier hosted API**. The local 6 GB
model is used only to check that code runs offline, and never appears in a
reported result.

**One run = one provider = one model version.** A run may not mix providers, not
even to escape a daily cap. Debugging and prompt drafting may mix freely; any
path that produces a reported number may not.

The exact version string is pinned in `configs/base.yaml` as `llm.model_id`, and
recorded on every `Candidate` row (`FR-3.1`). A family name such as "Gemini" or a
floating alias such as `-latest` is not a version and is not acceptable — an
alias silently repointing at a new snapshot mid-run is precisely the failure this
rule exists to prevent, and it is invisible in the results.

First choice is a Gemini Flash-class model on Google AI Studio, because it
supports schema-constrained decoding natively, which settles D-06 at no cost.
NVIDIA NIM is the fallback if the daily cap becomes the binding constraint.

> **PENDING:** `llm.model_id` is still `???` in `configs/base.yaml`. This ADR
> stays *Proposed* until one live call is made and the returned version string is
> pinned here and in config. That call is the Phase 1 checkpoint.

## Consequences

- (+) The project is deliverable at ₹0, which is the actual constraint.
- (+) Forces the cache to be correct early rather than as an optimisation later.
- (−) **Throughput becomes the schedule.** Code is no longer the long pole; free
  calls per day are. A run that must be repeated can cost a gate.
- (−) `O5`'s "cost per recovered triple" cannot be answered in money. Superseded
  by ADR-020.
- (−) Free tiers can change terms without notice. The archived cache (ADR-009) is
  the only thing that makes past numbers survive that.
- (−) The one-provider rule forfeits the obvious trick of summing three providers'
  daily caps. Accepted deliberately: a run half-served by two models produces
  numbers that mean nothing, and nothing in the output would reveal it.

**Revisit if:** smoke-set parse rate falls below 95% (`FR-2` acceptance fails), or
a single day's cap cannot cover a 500-passage `dev` run.

## Alternatives considered

| Option | Why not (yet) |
|---|---|
| Paid API tier | No budget exists. This is not a preference. |
| Local open-weights for reported numbers | 6 GB VRAM. Weaker extraction, and the guide already cuts the fine-tuned detector for the same reason. Reproducible, but not good enough to carry the headline claim. |
| Round-robin across three free providers | Multiplies the daily cap, breaks the one-run-one-model rule. Silently invalidates every number. |
| Delay the choice until the model matters | Every cached response is filed under the model name. Deciding late means re-spending calls that cannot be re-bought. |
