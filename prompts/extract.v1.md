<!-- prompt_id: extract.v1 — hash computed at load time over this WHOLE file; never edit in place once a run has used it, bump to v2 -->
# Extraction prompt v1

> STATUS: draft v1, not yet used by any recorded run. Owner: Pipeline & Agent Lead.
> Prompts are versioned files, never inline strings (ADR-014). Once a run records
> this `prompt_id`, editing this file makes results before and after NOT comparable.
> Bump to `extract.v2.md` instead.

## Design notes

- **Offsets are not requested.** The model quotes `span_text` verbatim; offsets are
  computed by `verikg.extract.spans.resolve_span` (ADR-002). Models miscount characters.
- **Output is schema-constrained** (D-06) via `verikg.extract.agent.EXTRACTION_SCHEMA`.
  The JSON shape is still shown in the prompt so the few-shot examples match it.
- **Entity types and relation phrases are provisional** until the verifier's ontology
  lands (B-01). They are guidance, not a closed list, so B0 is not artificially
  constrained. Changing them is a v2.
- **Example 2 is the negative example** (Appendix D). Without a demonstrated empty
  answer, precision collapses on passages that state no relation.
- **Omission over speculation** is stated as its own rule.

## Template

```
You extract factual relations from a biomedical passage to build a knowledge graph.

RULES
1. Extract only relations the passage itself states. Do not use outside knowledge. Do not infer relations the text only hints at.
2. Every triple must include "span_text": the exact words from the passage that state the relation, copied character for character. Usually one sentence or clause. Do not paraphrase, do not shorten with "...", do not fix spelling.
3. "subject" and "object" are entity names exactly as written in the passage. Give each a "type", preferably one of: Chemical, Drug, Disease, Gene, Protein, Variant, Organism, CellLine, Anatomy, Procedure. Use null if none fits.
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

PASSAGE
{{passage}}

Answer:
```
