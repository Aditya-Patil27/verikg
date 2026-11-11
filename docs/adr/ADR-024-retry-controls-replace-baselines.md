# ADR-024 — Two retry controls replace baselines B1–B3. A0–A3 are scored offline

- **Status:** Accepted
- **Date:** 2026-09-23
- **Deciders:** Aditya Patil
- **Affects:** P5.2 (B1–B3), P5.3 (the A0–A4 ladder), ADR-006, D-08, the paper's results tables

## Context

The guide planned baselines B1–B3 and a full ablation ladder, A0 to A4, each
as its own run. The six-week replan cut this to B0, A4-random and full VeriKG.

The main question is: does telling the model *why* a triple failed help the
retry? B1–B3 compare VeriKG with other systems. They do not answer that
question. Separate runs for A0–A3 would also repeat the same first-try calls
four times.

## Decision

1. **Two controls for the retry.** Both have the same budget (k = 3) and face
   the same failures as targeted retry.
   - **A4-random:** retry with no reason. It resamples.
   - **A4-placebo:** retry told only "this was rejected", with no reason code.
2. **A0–A3 come from one run.** `scripts/score_ablations.py` rebuilds them from
   the first-try verdicts of the targeted run. It makes no new model calls.
3. **B1–B3 are not run.** B0 stays.

## Consequences

- (+) The controls test the main claim directly. On dev, the reason code is
  what makes a retry work: placebo repairs 5 of 27 failures, and targeted
  repairs 20 of 27.
- (+) The full A0–A4 table costs only the A4 arms' retry calls.
- (−) There is no comparison with outside systems (B1–B3). The paper compares
  VeriKG with itself.
- (−) Offline A0–A3 assume that a stage's verdicts do not depend on the stages
  after it. That is true for this pipeline, because the first try is the same
  in every arm. A design where later stages change earlier ones would break it.

**Revisit if:** a reviewer requires an outside baseline. B1 is the cheapest to
add.

## Alternatives considered

| Option | Why not (yet) |
|---|---|
| B1–B3 as planned | Calls the schedule does not have, and they do not test the reason code |
| Random control only | Cannot separate "the reason helps" from "any feedback helps". Placebo can |
| A0–A3 as separate runs | Same answer for four times the first-try calls |
