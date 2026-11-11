# ADR-023 — One domain: biomedical only. The Wikidata study is cut

- **Status:** Accepted
- **Date:** 2026-08-19
- **Deciders:** Aditya Patil
- **Affects:** ADR-017 (supersedes), §1.6 Rung 3, P5.6, the paper's Limitations

## Context

ADR-017 planned two domains. Biomedical (BioRED) was the primary, with the full
ablation. Wikidata was a reduced validation study. ADR-017 also said that if time
was short, the Wikidata study is cut first.

The six-week replan (2026-08-19) moved the deadline to 2026-09-30. The budget is
₹0 (ADR-019), so free-tier calls set the schedule. A second domain needs its own
annotation, its own runs and its own calls. There was not room for it.

## Decision

All reported results are biomedical (BioRED). There is no Wikidata run.

## Consequences

- (+) Every free call goes to the main result.
- (−) The paper cannot answer "does this generalise beyond biomedical text?"
  It must say this in its Limitations. A reviewer should not have to find it.
- (−) There is no licence hedge. If BioRED's terms changed, there is no second
  dataset.

**Revisit if:** the main results are final and calls are left over before the
final deadline. ADR-017's reduced study (headline configs only) would be the plan.

## Alternatives considered

| Option | Why not (yet) |
|---|---|
| Keep the reduced Wikidata study | Needs annotation and calls the schedule does not have |
| Swap to a second biomedical corpus | Answers a smaller question at nearly the same cost |
