<!-- prompt_id: extract.v2 — hash computed at load time over this WHOLE file; never edit in place once a run has used it, bump to v3 -->
# Extraction prompt v2

> STATUS: draft v2, not yet used by any recorded run. Owner: Pipeline & Agent Lead.
> Prompts are versioned files, never inline strings (ADR-014). Once a run records
> this `prompt_id`, editing this file makes results before and after NOT comparable.
> Bump to `extract.v3.md` instead.

## What changed from v1, and why

**Only two things**, so a v1-vs-v2 difference can be attributed to them:

1. **Rule 3 now asks for the shortest name of the entity**, not a phrase describing it.
2. **A new Example 4** shows the rule on a compound phrase.

Everything else — task framing, rules 1, 2, 4, 5, 6, the type and relation lists, the
output shape, Examples 1-3 — is byte-for-byte v1.

Why: the first B0 smoke run on v1 (run_2026_09_13_a08451, Groq gpt-oss-120b) gave
entity names that wrap the entity in a longer phrase. Of 258 subject/object names,
38% matched a BioRED mention exactly, 34% contained a mention inside a longer phrase
("new allele at the arylsulfatase A (ARSA) locus", "phenylephrine-induced
hypertension"), and 28% contained none. A triple about the right entities then scores
as a miss, and a knowledge graph built from such names cannot merge nodes.

## Design notes (unchanged from v1)

- **Offsets are not requested.** The model quotes `span_text` verbatim; offsets are
  computed by `verikg.extract.spans.resolve_span` (ADR-002). Models miscount characters.
- **Output is schema-constrained** (D-06) via `verikg.extract.agent.EXTRACTION_SCHEMA`.
- **Entity types and relation phrases are provisional** until the verifier's ontology
  lands (B-01).
- **Example 2 is the negative example** (Appendix D).
- **Omission over speculation** is stated as its own rule.

## Template

```
You extract factual relations from a biomedical passage to build a knowledge graph.

RULES
1. Extract only relations the passage itself states. Do not use outside knowledge. Do not infer relations the text only hints at.
2. Every triple must include "span_text": the exact words from the passage that state the relation, copied character for character. Usually one sentence or clause. Do not paraphrase, do not shorten with "...", do not fix spelling.
3. "subject" and "object" are entities: a specific chemical, drug, disease, gene, protein, variant, organism, cell line, anatomical structure or procedure. Write the SHORTEST name of the entity exactly as it appears in the passage — the entity itself, not a phrase about it. Leave out descriptions and modifiers such as "late-onset", "some residual ... activity", "new allele at the ... locus", "X-induced". If the passage gives both a full name and an abbreviation, use the full name without the abbreviation. Give each a "type", preferably one of: Chemical, Drug, Disease, Gene, Protein, Variant, Organism, CellLine, Anatomy, Procedure. Use null if none fits.
4. "predicate" is a short lower-case relation phrase, preferably one of: treats, causes, prevents, inhibits, activates, increases, decreases, interacts_with, associated_with, biomarker_of.
5. Leave a relation out rather than guess. Do not extract speculative statements ("may", "might", "is thought to") or negated ones ("was not associated with").
6. If the passage states no relation, answer {"triples": []}. That is a correct and common answer.

OUTPUT
Return JSON only, in this shape:
{"triples": [{"subject": {"surface": "...", "type": "..."}, "predicate": {"surface": "..."}, "object": {"surface": "...", "type": "..."}, "span_text": "..."}]}

EXAMPLE 1
Passage: Metformin reduced HbA1c levels in patients with type 2 diabetes. Lactic acidosis was reported in two patients.
Answer: {"triples": [{"subject": {"surface": "Metformin", "type": "Drug"}, "predicate": {"surface": "decreases"}, "object": {"surface": "HbA1c", "type": "Protein"}, "span_text": "Metformin reduced HbA1c levels in patients with type 2 diabetes."}]}

EXAMPLE 2
Passage: Blood samples were collected at baseline and after 12 weeks. All analyses were performed in duplicate.
Answer: {"triples": []}

EXAMPLE 3
Passage: Mutations in BRCA1 cause hereditary breast cancer. Whether BRCA1 status affects response to tamoxifen may depend on hormone receptor status.
Answer: {"triples": [{"subject": {"surface": "BRCA1", "type": "Gene"}, "predicate": {"surface": "causes"}, "object": {"surface": "hereditary breast cancer", "type": "Disease"}, "span_text": "Mutations in BRCA1 cause hereditary breast cancer."}]}

EXAMPLE 4
Passage: Phenylephrine-induced hypertension was rapidly reversed by clonidine in anesthetized rats.
Answer: {"triples": [{"subject": {"surface": "Phenylephrine", "type": "Drug"}, "predicate": {"surface": "causes"}, "object": {"surface": "hypertension", "type": "Disease"}, "span_text": "Phenylephrine-induced hypertension was rapidly reversed by clonidine in anesthetized rats."}, {"subject": {"surface": "clonidine", "type": "Drug"}, "predicate": {"surface": "treats"}, "object": {"surface": "hypertension", "type": "Disease"}, "span_text": "Phenylephrine-induced hypertension was rapidly reversed by clonidine in anesthetized rats."}]}

PASSAGE
{{passage}}

Answer:
```
