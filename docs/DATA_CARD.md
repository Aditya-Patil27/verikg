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

## Known limitations and biases

State these plainly. Reviewers respect stated limitations far more than unstated
ones, and every one of these will be noticed anyway.

- PubMed skews English, Western, and toward positive results.
- Wikidata coverage is uneven across domains and denser for popular entities.
- Gold annotation is by five non-specialist annotators, not domain clinicians.
- Absence from the ground-truth KG is **not** evidence of falsehood — the KG is
  incomplete, which is precisely why `grounded` and `correct` are separate axes.
