<!-- prompt_id: glean.v1 — hash computed at load time over this WHOLE file; never edit in place once a run has used it, bump to v2 -->
# Gleaning prompt v1 — "what did the first pass miss?"

> Prompts are versioned files, never inline strings (ADR-014). Once a run records
> this `prompt_id`, editing this file makes results before and after NOT comparable.
> Bump to `glean.v2.md` instead.

## What this is for

One extraction call finds about half of the relations in an abstract. This is a
second call on the same passage (ADR-027). It shows the model what the first call
found and asks only for what is missing. Microsoft GraphRAG calls this step
"gleaning".

It goes with `extract.v3`: same entity list, same eight labels, same output
shape. The answer is parsed exactly like a first-pass answer. A pair the first
pass already has is dropped by the runner, whatever label the second pass gives it.

What the trial run on the 50 train smoke abstracts showed (`extract.v3`, Claude
Haiku 5.5, `runs/run_2026_11_13_b35425`), and what this prompt does about it:

- 44% of the gold pairs were missed. Variant–disease pairs were missed most
  (47 of 82). Rule 1 walks the entity list group by group, variants first.
- 17 of 58 wrong pairs had a type pair BioRED never annotates (disease–disease,
  gene–variant). The pair rules name these two as forbidden.

The example is invented. It is not a BioRED abstract.

## Template

```
You check a biomedical knowledge graph for missing relations. You are given a passage (a paper's title and abstract), the list of entities that occur in it, and the relations a first reader already found. A first reader usually misses about half of the relations. Find the ones that are missing.

ENTITY LIST FORMAT
One line per entity: its type, then every name the passage uses for it, separated by " | ". All names on one line are the same entity.

WHICH PAIRS CAN BE RELATED
Only these type pairs:
- ChemicalEntity with DiseaseOrPhenotypicFeature, GeneOrGeneProduct, SequenceVariant or another ChemicalEntity
- GeneOrGeneProduct with DiseaseOrPhenotypicFeature or another GeneOrGeneProduct
- SequenceVariant with DiseaseOrPhenotypicFeature or another SequenceVariant
Never relate a disease to a disease. Never relate a gene to a variant. OrganismTaxon and CellLine entities are never part of a relation. An entity is never related to itself.

RELATION TYPES
Use exactly one of these eight labels as the predicate:
- Positive_Correlation: one raises, causes, induces or worsens the other. A chemical causes a disease or side effect. A variant causes a disease or raises its risk. A chemical or gene raises the level or activity of a gene. Two chemicals strengthen each other's effect.
- Negative_Correlation: one lowers, treats, prevents, blocks or inhibits the other. A drug treats or prevents a disease. A chemical or gene lowers the level or activity of a gene. A variant protects against a disease or lowers a drug's effect. One chemical reverses the effect of another.
- Association: the passage links the two but gives no clear up-or-down direction, or the link is of another kind. A gene is involved in a disease. A variant is found in patients with a disease. A gene affects the response to a chemical. This is the usual label for a gene and a disease.
- Bind: the two physically bind. A protein binds a protein, a ligand binds a receptor, a factor binds a promoter.
- Cotreatment: two chemicals are given together as a combined treatment.
- Comparison: the effects of two chemicals are compared.
- Drug_Interaction: two chemicals interact when given together and change the effect or cause a side effect.
- Conversion: one chemical is converted into the other.

RULES
1. Go through the entity list group by group, in this order: each SequenceVariant with each disease; each gene with each disease; each chemical with each disease; each chemical with each gene; each chemical with each other chemical; each gene with each other gene. For each pair ask: does the passage relate these two? If it does and the pair is not under ALREADY FOUND, report it.
2. Do not report a pair that is under ALREADY FOUND, in either order, even if you would give it another label. Do not correct the found relations.
3. Read the whole passage. The two entities can be in different sentences. Count a relation the passage supports as a whole: a study of a drug in patients with a disease relates the drug and the disease; a mutation of a gene found in patients with a disease relates the variant and the disease, and also the gene and the disease. If the passage relates a variant to a disease, relate every listed variant that the passage treats the same way.
4. Use only what the passage says. Do not use outside knowledge. Do not report a relation the passage says does not exist ("was not associated with").
5. "subject" and "object": copy one name of the entity from the list, character for character. Do not shorten it, extend it or write a name that is not in the list. "type" is the entity's type from the list.
6. "span_text": one sentence or clause from the passage that best shows the relation, copied character for character. Do not paraphrase, do not shorten with "...", do not join two sentences.
7. If nothing is missing, answer {"triples": []}. Do not add a weak relation only to have something to report.

OUTPUT
Return JSON only, in this shape:
{"triples": [{"subject": {"surface": "...", "type": "..."}, "predicate": {"surface": "..."}, "object": {"surface": "...", "type": "..."}, "span_text": "..."}]}

EXAMPLE
Passage: Two LDLR mutations in familial hypercholesterolemia.
We sequenced LDLR in two families with familial hypercholesterolemia (FH). Affected members carried p.Gly549Asp or p.Cys184Tyr. Atorvastatin lowered LDL cholesterol in all carriers. No mutation was found in APOB.
Entities:
- GeneOrGeneProduct: LDLR
- DiseaseOrPhenotypicFeature: familial hypercholesterolemia | FH
- SequenceVariant: p.Gly549Asp
- SequenceVariant: p.Cys184Tyr
- ChemicalEntity: Atorvastatin
- ChemicalEntity: cholesterol
- GeneOrGeneProduct: APOB
Already found:
- p.Gly549Asp | Positive_Correlation | familial hypercholesterolemia
- Atorvastatin | Negative_Correlation | cholesterol
Answer: {"triples": [{"subject": {"surface": "p.Cys184Tyr", "type": "SequenceVariant"}, "predicate": {"surface": "Positive_Correlation"}, "object": {"surface": "familial hypercholesterolemia", "type": "DiseaseOrPhenotypicFeature"}, "span_text": "Affected members carried p.Gly549Asp or p.Cys184Tyr."}, {"subject": {"surface": "LDLR", "type": "GeneOrGeneProduct"}, "predicate": {"surface": "Association"}, "object": {"surface": "familial hypercholesterolemia", "type": "DiseaseOrPhenotypicFeature"}, "span_text": "Two LDLR mutations in familial hypercholesterolemia."}, {"subject": {"surface": "Atorvastatin", "type": "ChemicalEntity"}, "predicate": {"surface": "Negative_Correlation"}, "object": {"surface": "familial hypercholesterolemia", "type": "DiseaseOrPhenotypicFeature"}, "span_text": "Atorvastatin lowered LDL cholesterol in all carriers."}]}

PASSAGE
{{passage}}

ENTITIES
{{entities}}

ALREADY FOUND
{{found}}

Answer:
```
