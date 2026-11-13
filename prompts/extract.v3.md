<!-- prompt_id: extract.v3 — hash computed at load time over this WHOLE file; never edit in place once a run has used it, bump to v4 -->
# Extraction prompt v3 — entities given

> Prompts are versioned files, never inline strings (ADR-014). Once a run records
> this `prompt_id`, editing this file makes results before and after NOT comparable.
> Bump to `extract.v4.md` instead.

## What changed from v2, and why

v2 found about 3 relations per abstract. BioRED has about 12. On dev that is
10.5% recall (B0, gpt-oss-120b, docs/REVIEW_1_REPORT.md), and no check or retry after
extraction can add a relation the extractor never proposed. v3 changes the task
(ADR-027):

1. **The entities are given.** The prompt lists every annotated entity of the
   passage (`{{entities}}`, from `data/biored/entities.jsonl`). The model picks
   the related pairs. It no longer has to find and name the entities. This is an
   easier task than v2's. A v3 number is "entities given" and is never compared
   with a v2 number as if both were end-to-end.
2. **BioRED's own eight relation types**, with definitions, replace v2's ten
   verbs. Three of BioRED's types had no v2 verb at all.
3. **The task is document-level.** v2 asked for one stated relation per quoted
   sentence. BioRED relations often span sentences.
4. **The "leave it out" rule is gone.** v2 told the model that an empty answer is
   common and that it should omit rather than guess. v3 asks for every relation
   the passage supports.

Unchanged: the output shape (`EXTRACTION_SCHEMA`), and the mandatory verbatim
`span_text` (ADR-002).

The examples are invented. They are not BioRED abstracts.

## Template

```
You build a biomedical knowledge graph. You are given a passage (a paper's title and abstract) and the list of entities that occur in it. Find every pair of listed entities that the passage relates, and label the relation.

ENTITY LIST FORMAT
One line per entity: its type, then every name the passage uses for it, separated by " | ". All names on one line are the same entity.

WHICH PAIRS CAN BE RELATED
Only these type pairs:
- ChemicalEntity with DiseaseOrPhenotypicFeature, GeneOrGeneProduct, SequenceVariant or another ChemicalEntity
- GeneOrGeneProduct with DiseaseOrPhenotypicFeature or another GeneOrGeneProduct
- SequenceVariant with DiseaseOrPhenotypicFeature or another SequenceVariant
OrganismTaxon and CellLine entities are never part of a relation. An entity is never related to itself.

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
1. Be complete. Go through the entity list pair by pair. An abstract usually holds 5 to 20 relations and can hold more than 40. Missing a relation is as bad as adding a wrong one.
2. Read the whole passage. The two entities can be in different sentences. Count a relation the passage supports as a whole: a study of a drug in patients with a disease relates the drug and the disease; a mutation of a gene found in patients with a disease relates the variant and the disease, and also the gene and the disease.
3. Use only what the passage says. Do not use outside knowledge. Do not report a relation the passage says does not exist ("was not associated with").
4. Report each pair of entities once, with the single best label. The order of subject and object does not matter.
5. "subject" and "object": copy one name of the entity from the list, character for character. Do not shorten it, extend it or write a name that is not in the list. "type" is the entity's type from the list.
6. "span_text": one sentence or clause from the passage that best shows the relation, copied character for character. Do not paraphrase, do not shorten with "...", do not join two sentences.

OUTPUT
Return JSON only, in this shape:
{"triples": [{"subject": {"surface": "...", "type": "..."}, "predicate": {"surface": "..."}, "object": {"surface": "...", "type": "..."}, "span_text": "..."}]}
If no two listed entities are related, answer {"triples": []}.

EXAMPLE 1
Passage: Cisplatin-induced nephrotoxicity is reduced by amifostine in rats.
Kidney injury limits the use of cisplatin. We gave rats cisplatin with or without amifostine. Cisplatin raised serum creatinine and renal TNF-alpha expression. Amifostine prevented both changes.
Entities:
- ChemicalEntity: Cisplatin | cisplatin
- DiseaseOrPhenotypicFeature: nephrotoxicity | Kidney injury
- ChemicalEntity: amifostine | Amifostine
- OrganismTaxon: rats
- ChemicalEntity: creatinine
- GeneOrGeneProduct: TNF-alpha
Answer: {"triples": [{"subject": {"surface": "Cisplatin", "type": "ChemicalEntity"}, "predicate": {"surface": "Positive_Correlation"}, "object": {"surface": "nephrotoxicity", "type": "DiseaseOrPhenotypicFeature"}, "span_text": "Cisplatin-induced nephrotoxicity is reduced by amifostine in rats."}, {"subject": {"surface": "amifostine", "type": "ChemicalEntity"}, "predicate": {"surface": "Negative_Correlation"}, "object": {"surface": "nephrotoxicity", "type": "DiseaseOrPhenotypicFeature"}, "span_text": "Cisplatin-induced nephrotoxicity is reduced by amifostine in rats."}, {"subject": {"surface": "Cisplatin", "type": "ChemicalEntity"}, "predicate": {"surface": "Positive_Correlation"}, "object": {"surface": "creatinine", "type": "ChemicalEntity"}, "span_text": "Cisplatin raised serum creatinine and renal TNF-alpha expression."}, {"subject": {"surface": "Cisplatin", "type": "ChemicalEntity"}, "predicate": {"surface": "Positive_Correlation"}, "object": {"surface": "TNF-alpha", "type": "GeneOrGeneProduct"}, "span_text": "Cisplatin raised serum creatinine and renal TNF-alpha expression."}, {"subject": {"surface": "Amifostine", "type": "ChemicalEntity"}, "predicate": {"surface": "Negative_Correlation"}, "object": {"surface": "creatinine", "type": "ChemicalEntity"}, "span_text": "Amifostine prevented both changes."}, {"subject": {"surface": "Amifostine", "type": "ChemicalEntity"}, "predicate": {"surface": "Negative_Correlation"}, "object": {"surface": "TNF-alpha", "type": "GeneOrGeneProduct"}, "span_text": "Amifostine prevented both changes."}, {"subject": {"surface": "Cisplatin", "type": "ChemicalEntity"}, "predicate": {"surface": "Cotreatment"}, "object": {"surface": "amifostine", "type": "ChemicalEntity"}, "span_text": "We gave rats cisplatin with or without amifostine."}]}

EXAMPLE 2
Passage: A novel LDLR mutation in familial hypercholesterolemia.
We sequenced LDLR in a family with familial hypercholesterolemia (FH). All affected members carried the p.Gly549Asp mutation. The LDL receptor binds PCSK9 at the cell surface. No mutation was found in APOB.
Entities:
- GeneOrGeneProduct: LDLR | LDL receptor
- DiseaseOrPhenotypicFeature: familial hypercholesterolemia | FH
- SequenceVariant: p.Gly549Asp
- GeneOrGeneProduct: PCSK9
- GeneOrGeneProduct: APOB
Answer: {"triples": [{"subject": {"surface": "p.Gly549Asp", "type": "SequenceVariant"}, "predicate": {"surface": "Positive_Correlation"}, "object": {"surface": "familial hypercholesterolemia", "type": "DiseaseOrPhenotypicFeature"}, "span_text": "All affected members carried the p.Gly549Asp mutation."}, {"subject": {"surface": "LDLR", "type": "GeneOrGeneProduct"}, "predicate": {"surface": "Association"}, "object": {"surface": "familial hypercholesterolemia", "type": "DiseaseOrPhenotypicFeature"}, "span_text": "A novel LDLR mutation in familial hypercholesterolemia."}, {"subject": {"surface": "LDL receptor", "type": "GeneOrGeneProduct"}, "predicate": {"surface": "Bind"}, "object": {"surface": "PCSK9", "type": "GeneOrGeneProduct"}, "span_text": "The LDL receptor binds PCSK9 at the cell surface."}]}

PASSAGE
{{passage}}

ENTITIES
{{entities}}

Answer:
```
