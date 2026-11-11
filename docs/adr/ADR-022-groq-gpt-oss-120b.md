# ADR-022 — The extraction model is Groq `openai/gpt-oss-120b`

- **Status:** Accepted
- **Date:** 2026-09-14
- **Deciders:** Aditya Patil
- **Affects:** ADR-019 (settles its pending pin, changes its provider), D-01, D-06, `configs/base.yaml`

## Context

ADR-019 chose a Gemini Flash-class model on Google AI Studio, with NVIDIA NIM
as the fallback. It stayed *Proposed* until one live call pinned the version.

That call showed the Gemini free tier was too small. `gemini-3.6-flash`
measured 5 requests per minute and 20 per day. At that rate the 50-passage
smoke set takes three days. The retry arms could not finish by the 2026-09-30
deadline.

Groq's free tier (official docs, 2026-09-14) allows 30 requests per minute and
1,000 per day. The token limits bind first: 8K per minute and 200K per day.

## Decision

Every reported extraction number uses Groq `openai/gpt-oss-120b`. The
`llm.provider` and `llm.model_id` fields in `configs/base.yaml` record this.

- `reasoning_effort` is `low`, to save tokens. gpt-oss accepts only low,
  medium or high.
- Calls are paced from measured usage. The first B0 smoke run used about
  1.78K tokens per call, which gives 3 calls per minute.
- The rest of ADR-019 still holds: free tier only, and one provider and one
  model per run.

With this pin, ADR-019 becomes **Accepted**.

## Consequences

- (+) The dev arms and test touch 1 finished in time.
- (+) gpt-oss is open-weight, so the model can be re-run later even if Groq
  drops it.
- (−) ADR-019's reason for choosing Gemini does not carry over. Gemini had
  native schema-constrained output, which settled D-06 at no cost. On Groq,
  output goes through the JSON-schema path and the parser instead.
- (−) The daily token cap is per account. One long retry run can use a whole
  day's quota.

**Revisit if:** Groq removes `openai/gpt-oss-120b`, or the parse rate on a
new split falls below 95% (the FR-2 acceptance bar).

## Alternatives considered

| Option | Why not (yet) |
|---|---|
| Gemini Flash (ADR-019's choice) | 20 requests per day. The schedule could not absorb it |
| NVIDIA NIM (ADR-019's fallback) | Groq's limits were higher on the day we measured |
| Split runs across providers to add up the caps | Breaks one-run-one-model. Rejected in ADR-019 |
