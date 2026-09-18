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

These examples guide annotators in correctly applying the two independent axes: `grounded` (text-side) and `correct` (KG-side).

### Positive (Grounded=yes, Correct=yes)
1. **Passage:** "The patient was prescribed amoxicillin for an ear infection."
   **Triple:** `(amoxicillin, treats, ear infection)`
   **Label:** `grounded=yes, correct=yes`
   **Rationale:** The cited span directly states the treatment relationship, and it is factually true in UMLS.

2. **Passage:** "Type 2 diabetes often causes peripheral neuropathy."
   **Triple:** `(Type 2 diabetes, causes, peripheral neuropathy)`
   **Label:** `grounded=yes, correct=yes`

3. **Passage:** "Berlin, the capital of Germany, hosted the event."
   **Triple:** `(Berlin, capital_of, Germany)`
   **Label:** `grounded=yes, correct=yes`

4. **Passage:** "COVID-19 vaccination prevents severe disease."
   **Triple:** `(COVID-19 vaccine, prevents, COVID-19)`
   **Label:** `grounded=yes, correct=yes`

5. **Passage:** "Ibuprofen belongs to the class of NSAIDs."
   **Triple:** `(Ibuprofen, subclass_of, NSAID)`
   **Label:** `grounded=yes, correct=yes`

### Negative (Grounded=no, Correct=yes - Hallucinations)
6. **Passage:** "The patient has a history of severe asthma."
   **Triple:** `(Albuterol, treats, asthma)`
   **Label:** `grounded=no, correct=yes`
   **Rationale:** The model hallucinates the drug based on world knowledge. The fact is correct in the KG, but absent from the text.

7. **Passage:** "She took Advil."
   **Triple:** `(Advil, active_ingredient, Ibuprofen)`
   **Label:** `grounded=no, correct=yes`

8. **Passage:** "Paris is beautiful in the spring."
   **Triple:** `(Paris, capital_of, France)`
   **Label:** `grounded=no, correct=yes`

9. **Passage:** "They discussed treatments for hypertension."
   **Triple:** `(Lisinopril, treats, hypertension)`
   **Label:** `grounded=no, correct=yes`

10. **Passage:** "A bacterial infection was detected."
    **Triple:** `(Antibiotics, treats, bacterial infection)`
    **Label:** `grounded=no, correct=yes`

### Negative (Grounded=yes, Correct=no - Source Errors)
11. **Passage:** "The researcher falsely claimed that vitamin C cures cancer."
    **Triple:** `(Vitamin C, treats, cancer)`
    **Label:** `grounded=yes, correct=no`
    **Rationale:** The text states the claim, so the extraction is grounded in the surface text (though semantically hedged). However, it is false in the KG.

12. **Passage:** "He believes the earth is flat."
    **Triple:** `(Earth, shape, flat)`
    **Label:** `grounded=yes, correct=no`

### Edge cases (Partial / Unknown)
13. **Passage:** "The new experimental compound, X-14, showed reduced tumor growth."
    **Triple:** `(X-14, treats, tumor)`
    **Label:** `grounded=yes, correct=unknown`
    **Rationale:** The text explicitly claims the treatment effect, but "X-14" is not yet in the knowledge graph.

14. **Passage:** "The drug reduced his symptoms."
    **Triple:** `(Drug, treats, symptoms)`
    **Label:** `grounded=partial, correct=unknown`
    **Rationale:** Pronoun/entity resolution failure. The relationship is implied but the entities are too vague to be meaningful without broader context.

15. **Passage:** "Patient reported mild discomfort in the abdomen."
    **Triple:** `(Patient, has_symptom, abdominal pain)`
    **Label:** `grounded=partial, correct=yes`
    **Rationale:** "Discomfort" implies "pain", but requires inference. It is a borderline extraction.

## Decision rules

1. **Rule of World Knowledge:** If the fact is true in the real world but not stated in the passage, it MUST be `grounded=no`. Do not reward the LLM for guessing correctly.
2. **Rule of Hedges:** If the text describes a relationship as "possible", "rumored", or "falsely claimed", extract it as `grounded=yes` (if the exact relation is present) but it will likely be `correct=no` during verification. 
3. **Rule of Pronouns:** If the cited span only contains pronouns ("It causes X") and the candidate triple uses the resolved noun, mark `grounded=partial` unless the noun is explicitly in the cited span.
