# Annotation guide

> **STATUS: skeleton.** Owner: Data & Evaluation Lead (Sakshant Salke).
> Must be drafted before annotation starts in **Week 4** and **frozen before the
> `test` split is annotated**.

This is the highest-effort, highest-value artifact in the project. Every result
depends on it. Budget ~20 hours per member.

## The two axes

Each item is one `(passage, candidate_triple)` pair, labelled on **two
independent axes**:

| Axis | Question | Values |
|---|---|---|
| `grounded` | Is the triple entailed by the **cited span**? *(text-side)* | `yes` / `no` / `partial` |
| `correct` | Is the triple **true per the ground-truth KG**? *(KG-side)* | `yes` / `no` / `unknown` |

These are **not** the same label. A triple can be `grounded=yes, correct=no`
because the KG is incomplete — not because the model erred. The gap between the
two is a genuine contribution of this paper. Never collapse them.

## Protocol

1. **Double annotation** — every item labelled independently by 2 members.
2. **Cohen's κ ≥ 0.7.** Below that, revise this guide and re-annotate. Do not
   average away disagreement; disagreement means the guideline is ambiguous.
3. **Adjudication** — a third member resolves conflicts and logs a one-line
   rationale. Those rationales become the examples in §Worked examples below.
4. **Blinding** — annotators must not know which system config produced a triple.
   Shuffle and strip config metadata before annotation. Without this, the
   headline result is contaminated by expectation bias, and a good reviewer
   will ask whether you did it.

## Volume targets

| Split | Adjudicated gold triples |
|---|---|
| `dev` | ≥ 500 |
| `test` | ≥ 1,000 |

At ~2 min/triple/annotator with double annotation that is ~100 person-hours.
Put it on a calendar as real work.

## Worked examples

> **TODO: ≥15 examples required before freeze.** Positive, negative, and edge.
> Draw them from the adjudication log — real disagreements make better examples
> than invented ones.

### Positive
### Negative
### Edge cases
<!-- partial grounding; span cites the right sentence but the wrong clause;
     correct fact, wrong entity linking; triple true but not in the KG;
     coreference across sentences; negation and hedging -->

## Decision rules

<!-- Fill as adjudications accumulate. Each rule cites the adjudication that
     prompted it, so a reviewer can see the guideline evolved from data. -->
