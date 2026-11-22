# VeriKG data card

> **STATUS: skeleton.** Owner: Data & Evaluation Lead. Complete before artifact
> release (Phase P6). Release identifiers and code, never restricted content
> (ADR-016) — PMIDs and CUIs, not UMLS strings.

## Motivation
<!-- Why this dataset exists; what question it was built to answer. -->

## Composition
<!-- Splits and sizes: smoke 50 / dev 500 / test 1,000 / test-general 500.
     Splits are by doc_id, never by passage. Sampling seed and the committed ID list. -->

## Collection process
<!-- Sources DS-1..DS-7, retrieval dates, rate limits honoured, exclusions. -->

## Preprocessing
<!-- Segmenter version, offset conventions, normalisation. State what was
     discarded and why — silent filtering is how test sets become accidentally easy. -->

## Uses
<!-- Intended: evaluating KG-construction verification. Out of scope: clinical
     decision support. Say this plainly; it will be quoted. -->

## Distribution
<!-- Licence (CC BY for our annotations), where hosted, how cited. -->

## Maintenance
<!-- Who fixes errors after release, and how a correction is issued. -->

## BioRED corpus (current working corpus)

- **Source:** NCBI BioRED, https://ftp.ncbi.nlm.nih.gov/pub/lu/BioRED/ — `BIORED.zip`
  (600 PubMed abstracts). Parsed from `BioRED/{Train,Dev,Test}.BioC.XML`.
- **Licence:** Public domain — a "United States Government Work" (NCBI README.txt). No
  restriction on use; the authors ask to be cited.
- **Citation:** Ling Luo, Po-Ting Lai, Chih-Hsuan Wei, Cecilia N Arighi, Zhiyong Lu.
  *BioRED: a rich biomedical relation extraction dataset.* Briefings in Bioinformatics,
  2022, bbac282. https://doi.org/10.1093/bib/bbac282
- **Build:** `uv run python -m verikg.ingest.biored --raw data/raw/biored --out data/biored`
  writes `documents.jsonl`, `passages.jsonl`, `reference_relations.jsonl`, `splits.json`.
  Refuses to overwrite; `--force` deletes the out folder first.
- **Text and passages:** `Document.text` = title + `"\n"` + abstract, so BioRED's own
  offsets hold unchanged. One passage per abstract (`psg:pubmed:<PMID>:0`,
  `whole_abstract.v1`). Trailing whitespace is stripped (19 abstracts).
- **Counts:** train 400 / dev 100 / test 100 documents (one passage each; mean 1,667.5
  characters). 20,419 entity mentions, 0 offset mismatches. 6,503 relations
  (train 4,178 / dev 1,162 / test 1,163): Association 3,387, Positive_Correlation 1,766,
  Negative_Correlation 1,150, Bind 89, Cotreatment 55, Comparison 39, Drug_Interaction 13,
  Conversion 4. Novelty: Novel 4,532 / No 1,971.
- **Splits:** BioRED's own train/dev/test, by `doc_id`, checked disjoint. `smoke` = the 50
  lowest train PMIDs (numeric sort); never drawn from dev or test.
- **Reference relations are eval-only (ADR-007).** They are not the `gold` table (no double
  annotation or kappa round from us). No pipeline component may read
  `reference_relations.jsonl`.

### Which runs saw which data

| Runs | Extractor, where it ran | Data it received |
|---|---|---|
| Main dev and test runs | gpt-oss-120b, Groq API | Passages of the run's split; never reference relations |
| Claude dev and test runs (ADR-026) | Haiku 5.5, Sonnet 5.5, Anthropic API | Same |
| Small-model dev runs (ADR-028) | gpt-oss-20b, Groq API | The 100 dev passages only |
| Small-model dev runs (ADR-028, Amendment 1) | Qwen3.5-4B (`qwen3.5:4b`, Ollama, thinking off), private Kaggle kernel on a T4 GPU | The code and the 100 dev passages only. No gold and no test passages were uploaded. The runs came back and were scored locally (ADR-007) |

The small-model runs are dev only; the test split was not touched for them.
The Qwen kernel's raw responses stayed on Kaggle, so its response cache is not
in `runs/.cache/`.

Caveats:
- Relations are **document-level**: the two entities are often in different sentences, so
  a relation may have no single-sentence evidence span.
- Annotators miss some true relations. A pipeline triple absent from BioRED is not
  thereby wrong.
- Entities are concept IDs (NCBI Gene, MeSH, dbSNP, NCBI Taxonomy, Cellosaurus), not
  UMLS/Wikidata URIs; linking to the project ontology is a separate step.
- 600 abstracts is small; the dev 500 / test 1,000 targets above are not met by BioRED alone.

## Known limitations and biases

State these plainly. Reviewers respect stated limitations far more than unstated
ones, and every one of these will be noticed anyway.

- PubMed skews English, Western, and toward positive results.
- Wikidata coverage is uneven across domains and denser for popular entities.
- Gold annotation is by five non-specialist annotators, not domain clinicians.
- Absence from the ground-truth KG is **not** evidence of falsehood — the KG is
  incomplete, which is precisely why `grounded` and `correct` are separate axes.
