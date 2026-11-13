# ADR-027 — An entities-given extractor with a second pass (`extract.v3` + `glean.v1`)

- **Status:** Accepted for dev. Its use in the last test touch is not decided yet.
- **Date:** 2026-11-13
- **Deciders:** Aditya Patil
- **Affects:** ADR-007, ADR-014, ADR-026, FR-2, `src/verikg/ingest/biored.py`,
  `src/verikg/extract/`, `src/verikg/pipeline.py`, `src/verikg/eval/pair_match.py`,
  `prompts/extract.v3.md`, `prompts/glean.v1.md`, `configs/baselines/B0-entities*.yaml`

## Context

The graph the pipeline builds is small.

- BioRED dev has about 11.6 relations per abstract. The `extract.v2` prompt
  returns about 3.3.
- B0 on dev: pair F1 16.4% on gpt-oss-120b and 16.3% on Claude Haiku 5.5.
  Recall is 10.5% and 10.4%.
- The checks and the retry loop come after extraction. They can drop or fix a
  triple. They cannot add a relation the extractor never proposed. On Claude
  dev, the targeted arm ends at 5.7% recall.

So the weak point is extraction recall, not the checks.

`extract.v2` has to do three jobs in one call: find the entities, name them the
way BioRED does, and find the relations. Published end-to-end results on BioRED
are also low (Gade et al. 2025: no model above 0.5 F1). Results with the
entities given are much higher (Labonté et al.: 80.5% pair F1).

## Decision

Add a second extraction setting, **entities given**, next to the end-to-end one.
The end-to-end setting and all its runs stay as they are.

### 1. The entity list

`verikg.ingest.biored` writes a new file, `data/biored/entities.jsonl`. One row
per passage. It lists **every** annotated entity of the passage, with its type
and every name the passage uses for it.

- The list is built from the mention annotations only. The code that builds it
  never reads the relations. A unit test strips the relations from a document
  and checks the list is the same.
- An entity is listed whether or not a relation uses it. On dev, 873 of 1,229
  listed entities (71%) are in a relation. So the list does not say which
  entities are related, and it never says which pairs are.
- `--entities-only` adds the file to a folder that was ingested before this ADR.
  The other four files are not touched, so old runs stay reproducible.

### 2. The prompt, `extract.v3`

- Shows the entity list (`{{entities}}`). The model picks the related pairs and
  copies the names from the list.
- Uses BioRED's own eight relation types, each with a definition. v2 had ten
  verbs, and three BioRED types had no verb.
- Asks for document-level relations. v2 asked for relations stated in one
  sentence.
- Asks for every relation the passage supports. v2 said "leave it out when
  unsure".
- Keeps the output shape and the mandatory verbatim `span_text` (ADR-002).

### 3. The second pass, `glean.v1`

One call finds about half of the relations. A second call on the same passage
shows the model what the first call found and asks for what is missing.
Microsoft GraphRAG calls this "gleaning".

- Config key: `extract.glean`. Two calls per passage.
- The answer is parsed exactly like a first-pass answer.
- The runner drops a second-pass row whose pair of names the first pass already
  has, in either order. One row per pair.
- Second-pass rows keep `attempt_index` 0. They are not retries of a failed
  triple. They are told apart by `prompt_id` (`glean.v1#…`).
- A refused or broken second answer leaves the first pass's rows as they are.
- `results.json` gets a `glean` block with the counts.
- The pipeline refuses `extract.glean` when the detector or verifier is on. The
  retry loop has no place for a second pass yet.

### 4. Scoring

The scorer's relation map gains the eight BioRED names, each mapped to itself.
`METRIC_VERSION` stays `entity_pair_match.v3`: of 9,856 old candidate rows, none
used a BioRED name as its predicate, so no old score moves.

### 5. The label

Every number from this setting is labelled **"entities given"**. It is an easier
task than end-to-end extraction. It is never put in one column with an
end-to-end number as if the two were the same task.

## What is measured

All runs: Claude Haiku 5.5 (ADR-026), pair match, exact matcher. The prompts
were tuned on the 50 train smoke abstracts only. Dev was scored once per
configuration.

| System | Split | Precision | Recall | Pair F1 | Run |
|---|---|---|---|---|---|
| Every allowed type pair from the list (no model) | dev | 18.3% | 100% | 31.0% | script, no run |
| B0, `extract.v2`, end-to-end | dev | 37.6% | 10.4% | 16.3% | `run_2026_11_13_7f0324` |
| B0-entities, `extract.v3` | train smoke | 75.6% | 55.8% | 64.2% | `run_2026_11_13_b35425` |
| B0-entities-glean, `extract.v3` + `glean.v1` | train smoke | 76.5% | 73.0% | 74.7% | `run_2026_11_13_0c033f` |
| B0-entities, `extract.v3` | dev | 80.8% | 48.4% | 60.5% | `run_2026_11_13_b0feb9` |
| B0-entities-glean, `extract.v3` + `glean.v1` | dev | 79.5% | 62.5% | 70.0% | `run_2026_11_13_fa7de7` |

The first row matters. A system with no model that proposes every allowed type
pair from the entity list already scores 31.0% F1 on dev. That is above the
end-to-end B0. So part of the gain comes from the list alone. The fair
comparison for this setting is against that row, not against end-to-end B0.

The second pass on dev: 100 calls, 0 refused, 0 broken, 228 triples added
(721 to 949). Recall rises by 14 points and precision falls by 1. The 95%
intervals for pair F1 are [54.8, 66.2] for one pass and [65.9, 73.9] for two.

With the relation type also required (`exact+rel`), dev F1 is 45.0% for one
pass and 52.0% for two. Naming the relation type is now the larger error:
about one in four correct pairs gets the wrong type.

### A type-pair filter (not in the pipeline yet)

A script with no model call drops a triple when its two names are not both on
the entity list, when both names are the same entity, or when BioRED never
relates the two types (disease with disease, gene with variant).

| Run | Split | Dropped | Precision | Recall | Pair F1 |
|---|---|---|---|---|---|
| two passes | train smoke | 21 of 304 | 76.5% to 82.2% | 73.0% (same) | 74.7% to 77.3% |
| two passes | dev | 28 of 949 | 79.5% to 81.9% | 62.5% (same) | 70.0% to 70.9% |

No correct pair is lost on either split. This is the kind of rule the SHACL
verifier is for. It is a scratch script today. Before it is used on test it
must become a `biored.v2` constraint set, written down before the test touch.

## Consequences

- The graph is much larger and more correct in this setting. The retry loop now
  has something worth checking.
- **ADR-007 is narrowed, not dropped.** Gold *relations* are still eval-only.
  Gold *entity annotations* now reach the extractor in this setting. This is
  the standard "relation extraction with gold entities" setup, and the paper
  must say so wherever a number from it appears.
- `scripts/leakage_lint.py` passes unchanged. The extractor reads
  `entities.jsonl`, never `reference_relations.jsonl`, and imports nothing from
  `verikg.eval`.
- **The checks do not speak this vocabulary yet.** `configs/constraints/biored.v1.yaml`
  and the retry prompts use the v2 verbs and type names. `extract.v3` must not
  be run with `verify` or `retry` until a `biored.v2` constraint set and matching
  retry prompts exist. Nothing in the pipeline stops this today.
- The fine-tuned detector was trained on v2-style triples with a one-sentence
  span. Its threshold is not calibrated for v3 triples.
- Known errors on the train smoke run, for the next step: variant–disease pairs
  are missed most; 17 of 58 wrong pairs have a type pair BioRED never annotates
  (disease–disease, gene–variant). A type-pair rule in the verifier would
  remove those without a model call.
- A real deployment has no gold entity list. It would need an entity tagger
  (for example PubTator) in front. That step is not built and not measured.

## Alternatives considered

- **A better end-to-end prompt.** Keeps the hard part (naming entities the way
  the annotators did). Published end-to-end results on BioRED stay below 0.5 F1.
- **An entity tagger in front of the extractor.** The honest end-to-end version
  of this ADR. Not possible before the Claude credits end on 2026-11-15.
- **One call per type pair or per entity.** More calls and more code. The second
  pass gave most of the recall for one extra call.
- **Listing only the entities that are in a relation.** Rejected: that leaks
  which entities are related.
