# ADR-020 — Cost is measured in tokens; money is a derived shadow price

- **Status:** Accepted
- **Date:** 2026-08-20
- **Deciders:** Aditya Patil
- **Affects:** ADR-010 (amends), O5, `EXPERIMENTS.md`, `results.json`, Master Guide §7.2

## Context

ADR-010 instruments every call with "token counts and priced cost", declares
`max_cost_usd` per run, and promises **cost-per-recovered-triple** in the paper as
the number that supports objective O5.

Under ADR-019 the priced cost is always exactly zero. A results table whose cost
column reads ₹0 on every row does not answer O5 — it deletes it. The retry loop is
a cost multiplier by construction (worst case `(k+1)×` extraction), and that
multiplier is a central claim of the paper; it has to be measurable in *some*
honest unit.

ADR-010's intent is sound. Only its unit is unavailable.

## Decision

**Tokens are the reported unit.** The cost meter records `input_tokens`,
`output_tokens`, `n_calls` and `n_cache_hits` per run, and these are the primary
figures in `results.json` and in the paper.

Money appears beside them as an explicitly labelled **shadow price**: what those
tokens *would have* cost at the pinned model's public list price. The
`TokenPrice` used — both rates and the source it was read from, with its date —
travels in the same snapshot as the figure it produced, so any reader can
recompute it or reprice it at their own rates. `shadow_usd` is `None` when no
price is configured, never a silent `0.0`.

**A cached response spends nothing.** It increments `n_cache_hits` only, never
tokens and never `n_calls`.

`max_cost_usd` from ADR-010 is retained as a hard cap on the shadow figure and
still aborts the run cleanly (checkpointed, resumable).

The paper states the substitution in one sentence, in the Experimental Setup.

## Consequences

- (+) O5 is answerable. Cost-per-recovered-triple exists in tokens, and in rupees
  via the shadow price.
- (+) **More reproducible than money, not less.** Prices change every few months;
  token counts do not. A reader in 2028 can check the token figures. They could
  never have checked a 2026 invoice.
- (+) Tokens expose something rupees hide: a retry prompt is longer than the first
  attempt, so the retry loop's true overhead shows up in the unit itself rather
  than being averaged away by a per-call price.
- (−) The reader must convert to money themselves if they want it. Mitigated by
  publishing the shadow price beside every figure.
- (−) Not directly comparable to the base paper's rupee figures. This is stated
  as a limitation rather than papered over.
- (−) Under a thinking-capable model, reported `output_tokens` includes thinking
  tokens (`thoughtsTokenCount`) because the provider bills them as output. So
  `output_tokens` is deliberately **not** equal to `candidatesTokenCount`. This
  must be said in the paper or the numbers will look inconsistent with the API.
- (−) `EXPERIMENTS.md`'s `cost` column becomes `tokens / shadow $`, and Master
  Guide §7.2's results tables change shape. Sakshant owns that edit.

**Revisit if:** a paid tier ever becomes available, at which point real cost and
shadow price can be reported side by side and the gap between them is itself a
result worth one line.

## Alternatives considered

| Option | Why not (yet) |
|---|---|
| Rupees / dollars, as ADR-010 wrote it | Always zero at ₹0. The number would be true and useless. |
| API call count | Simplest to count, but hides that a reason-conditioned retry prompt is materially longer than the first attempt — which is exactly the overhead the paper is measuring. |
| Wall-clock time | Depends on wifi and on daily caps. Not comparable to any other lab. |
| Report nothing and drop O5 | O5 is a stated objective and the practitioner-facing half of the contribution. |
