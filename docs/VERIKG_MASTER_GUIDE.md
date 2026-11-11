# VeriKG — Master Project Guide

**Verification-in-the-Loop LLM Agents for Hallucination-Resistant Knowledge Graph Construction**

| Field | Value |
|---|---|
| Project ID | Project 19 (IEEE_Research_Proposals.pdf, pp. 48–50; ranking p. 56–57) |
| Form | FF No. 180 — `FF_180_Project19_KnowledgeGraph.docx` |
| Department | AIML-E · Academic Year 2026-27 · Semester 5 |
| Team | Aditya Patil (R2), Prathmesh Vishwakarma (R25), Priyansh Gaur (R28), Sakshant Salke (R39), Sanket Kolhe (R45) |
| Domain | Knowledge Graphs · LLMs · NLP |
| Compute profile | **CPU + API budget. No GPU training required** (one optional 8 GB GPU for the detector) |
| Target venues | IEEE Big Data · IEEE ICDM · IEEE IJCNN · IEEE CAI · IEEE ICMLA · *IEEE Access* (fallback) |
| Doc version | 1.0 — 2026-08-10 |
| Status | Living document. Update at every milestone gate. |

---

## Table of Contents

- [0. How to Use This Document](#0-how-to-use-this-document)
- [1. Project Charter](#1-project-charter)
- [2. Software Requirements Specification (SRS)](#2-software-requirements-specification-srs)
- [3. Corpus & Data Specification](#3-corpus--data-specification)
- [4. System Architecture](#4-system-architecture)
- [5. Architecture Decision Records (ADRs)](#5-architecture-decision-records-adrs)
- [6. Detailed Plan of Execution](#6-detailed-plan-of-execution)
- [7. Experimental Protocol](#7-experimental-protocol)
- [8. Test & Quality Strategy](#8-test--quality-strategy)
- [9. Risk Register](#9-risk-register)
- [10. How to Improve the System](#10-how-to-improve-the-system)
- [11. Publication Plan](#11-publication-plan)
- [12. Engineering Operations](#12-engineering-operations)
- [Appendices](#appendices)

---

## 0. How to Use This Document

This is the single source of truth for VeriKG. It is written so that a new team member, a guide, or an IEEE reviewer can each find what they need without reading the rest.

| If you are… | Read |
|---|---|
| A new team member onboarding | §1, §4, §12, Appendix A |
| Writing code this week | §2 (your FR), §4, relevant ADR, §12 |
| Preparing Review 1 / Review 2 | §1, §6 (milestone gates), §7 results |
| Writing the paper | §3 (data card), §7, §11 |
| The internal guide / evaluator | §1, §6, §9, §11 |
| Looking for what to build next | §10 |

**Three conventions used throughout:**
1. Every requirement has a stable ID (`FR-*`, `NFR-*`, `DR-*`). Never renumber; mark superseded ones `[DEPRECATED]`.
2. Every architectural choice with a real alternative gets an ADR. Code comments point at ADR numbers, not at explanations.
3. Every number that will appear in the paper must be reproducible by `make reproduce` from a committed config hash. No number in a slide that isn't in the experiment log.

> ⚠️ **Two things to verify before you build.** (a) The source proposal cites *"Detecting Hallucinations for LLM-based KG Reasoning", arXiv 2606.19351 (2026), ~29.65% hallucination rate*, and a 2026 schema-aware verification preprint. The proposals document itself (p. 58) instructs you to re-verify recency and publication status before submission — do this in Week 1, and treat the "≈30%" figure as **to-be-confirmed** until you have the PDF in hand. (b) **UMLS requires a free but mandatory UTS license** with signed terms; apply in Week 1 (approval can take days). Wikidata is CC0 and needs no approval — it is your unblocked fallback. See §3.2.

---

## 1. Project Charter

### 1.1 Problem in one paragraph

LLMs are now the default way to build knowledge graphs from unstructured text (biomedical literature, legal documents, scientific papers) because manual curation does not scale. But a 2026 measurement study found LLM-based KG pipelines hallucinate at ≈30% — roughly one in three "facts" may be fabricated. That is disqualifying for any KG intended to support clinical, legal, or scientific decisions. Two 2026 papers each attack part of the problem — post-hoc hallucination detection, and one-shot schema-aware verification — but **both resolve a failing triple by throwing it away**. Discarding costs recall: a triple can fail verification because it was genuinely fabricated, *or* merely because the extractor phrased it badly. Nobody separates those two cases.

### 1.2 The insight

**A failed verification is a signal, not a verdict.** It tells you *why* the triple failed — wrong entity type, relation out of domain, no support in the source span. That reason is an actionable instruction you can feed back to the extractor. VeriKG turns one-shot filtering into a closed loop: extract → detect → verify → **re-extract with the failure reason** → re-verify, up to a small budget, discarding or escalating to a human only when the loop genuinely fails.

### 1.3 Objectives (measurable)

| ID | Objective | Success threshold |
|---|---|---|
| O1 | Reproduce the naive one-shot baseline hallucination rate | Within ±5 pp of the published ≈30% on a comparable setting, **or** a documented explanation of the gap |
| O2 | Reduce hallucination rate vs. naive baseline | Statistically significant reduction (paired bootstrap, 95% CI excludes 0) |
| O3 | Beat detect-and-discard *and* verify-and-discard on **recall** at matched precision | Recall gain ≥ 3 pp at equal-or-better precision |
| O4 | Produce the precision/recall trade-off analysis neither 2026 paper reports | Retry-efficiency curve with diminishing-returns inflection identified |
| O5 | Give practitioners a concrete retry-budget recommendation | "k = N retries" with cost-per-recovered-triple justification |
| O6 | Release a reusable benchmark harness | Public repo, one-command reproduction, documented data card |
| O7 | Submit to a matched IEEE venue | Camera-ready-quality submission by the §11 calendar |

### 1.4 Scope

**In scope:** span-grounded triple extraction; hallucination detection; schema-aware verification; the retry loop; two-domain evaluation (biomedical + general); ablation study; a review dashboard; the benchmark harness and released artifacts.

**Out of scope (v1):** multilingual extraction; continuous/incremental KG maintenance over a document stream; downstream KGQA accuracy; coreference resolution across documents; a production-grade multi-tenant service; training an extraction LLM from scratch.

**Explicitly deferred to "future work"** (say this in the paper, don't apologise for it): incremental maintenance and end-to-end KGQA impact (both named in the proposal, §10 here).

### 1.5 Team roles

Proposed — adjust to actual strengths, but **assign one accountable owner per area**, not a committee.

| Member | Primary role | Owns |
|---|---|---|
| Aditya Patil | Pipeline & Agent Lead | Extraction agent, prompt suite, retry controller, orchestration (`FR-2`, `FR-6`) |
| Prathmesh Vishwakarma | Detection & ML Lead | Hallucination detector, training/calibration, model cards (`FR-4`) |
| Priyansh Gaur | Knowledge & Schema Lead | Ontology ingest, SHACL/constraint validator, graph store, entity canonicalization (`FR-5`, `FR-7`) |
| Sakshant Salke | Data & Evaluation Lead | Corpora, gold-set annotation protocol, metrics harness, statistics (`FR-1`, `FR-8`) |
| Sanket Kolhe | Platform & Interface Lead | FastAPI service, dashboard, review queue, Docker/CI, artifact release (`FR-9`, `FR-10`) |

**Shared, non-negotiable:** every member keeps the experiment log for their own runs (§12.5), and every member writes one section of the paper.

### 1.6 Descope ladder (read this before Week 12)

The proposals document is explicit that a fallback structure matters more than ambition on a fixed academic timeline. Each rung below is **independently publishable**. Descend only by decision at a milestone gate, and record it as an ADR.

```
Rung 4 (full ambition) : Extraction + Detection + Schema Verification + Retry Loop,
                         two domains, full ablation, human-review study
Rung 3                 : Same, one domain (biomedical), full ablation
Rung 2                 : Extraction + Detection + Verification, no retry
                         → still a complete contribution (per proposal, p. 57)
Rung 1                 : Reproduction + measurement study: "we reproduce the ~30%
                         figure and characterise *why* triples fail"
                         → a short paper / workshop paper
```

---

## 2. Software Requirements Specification (SRS)

Structured per IEEE 830 / ISO-IEC-IEEE 29148. Priority: **M** = must (v1 blocker), **S** = should, **C** = could.

### 2.1 Purpose and scope

This SRS specifies the functional and non-functional requirements of VeriKG, a research-grade software system that constructs a knowledge graph from unstructured text under an iterative verification loop, and a benchmark harness that measures the quality of that construction against ground truth.

VeriKG is a **research instrument first, product second**. Where the two conflict — e.g. reproducibility vs. latency — reproducibility wins. This is a stated design principle, not an accident, and it is why `NFR-4` outranks `NFR-1`.

### 2.2 Definitions

| Term | Definition |
|---|---|
| **Triple** | `(subject, predicate, object)` assertion |
| **Candidate triple** | A triple emitted by the extractor, not yet committed to the graph |
| **Source span** | The exact character offsets in the source passage that the extractor claims support the triple |
| **Grounded** | Entailed by the cited source span (a *text-side* property) |
| **Correct** | Present in / consistent with the ground-truth KG (a *KG-side* property) |
| **Hallucination** | A triple that is **not grounded** in its cited span. Distinct from "incorrect" — see §7.2, this distinction is a contribution |
| **Verdict** | Output of a verifier: `PASS`, `FAIL(reason)`, or `ABSTAIN` |
| **Failure reason** | A machine-readable code from the taxonomy in Appendix C |
| **Retry** | One re-extraction attempt on the same passage, conditioned on a failure reason |
| **Retry budget `k`** | Maximum retries per candidate triple |
| **Escalation** | Routing a persistently-failing triple to the human review queue |
| **T-Box / A-Box** | Ontology schema (classes, relations, domain/range) vs. instance facts. **Keeping these separate is critical** — see ADR-007 |

### 2.3 Overall description

**Product perspective.** A standalone batch pipeline plus a thin web service. No dependency on any existing institutional system. Runs on a laptop; scales by running longer, not wider.

**User classes.**
| Class | Needs | Frequency |
|---|---|---|
| Researcher (the team) | Run experiments, compare configs, export metrics | Daily |
| Domain reviewer (annotator) | Adjudicate escalated triples with source context visible | Weekly, in bursts |
| Guide / evaluator | See progress, current metrics, what changed | At reviews |
| External reproducer (post-release) | Clone, `make reproduce`, get our numbers | Once |

**Operating environment.** Python 3.11+; Linux/macOS/Windows (WSL2 recommended on Windows); Docker; ≥16 GB RAM; ≥50 GB disk; internet access for LLM APIs. Optional single GPU (8–16 GB) to fine-tune the detector — otherwise use a hosted/CPU-inference encoder.

**Constraints.**
- `CON-1` API cost budget is finite (see §7.6). The system must be cost-aware and cache aggressively.
- `CON-2` UMLS content is license-restricted (UTS). Derived artifacts must respect redistribution terms — you may release *identifiers and code*, not bulk UMLS content. See ADR-016.
- `CON-3` Fixed academic calendar with two hard review gates.
- `CON-4` No dedicated GPU cluster.

**Assumptions.** `ASM-1` API LLM access remains available and priced as budgeted. `ASM-2` PubMed abstracts and Wikidata dumps remain publicly retrievable. `ASM-3` The team can produce ≥1,000 doubly-annotated gold triples within the timeline.

### 2.4 Functional requirements

#### FR-1 — Corpus ingestion and passage segmentation `[M]`
The system shall ingest a document corpus and segment each document into passages with byte-accurate source-span tracking, so that every downstream fact is traceable to exact character offsets in an immutable source record.

- FR-1.1 Support PubMed abstracts (biomedical) and a Wikidata-derived text subset (general). `[M]`
- FR-1.2 Assign each document a stable `doc_id` and each passage a stable `passage_id`; both must be deterministic functions of content (content hash), not of insertion order. `[M]`
- FR-1.3 Store passages immutably; re-ingestion of identical content shall not change IDs. `[M]`
- FR-1.4 Record corpus provenance: source, retrieval date, query/filter used, license. `[M]`
- FR-1.5 Support a pluggable segmenter (sentence, sliding window, paragraph) selected by config. `[S]`

**Acceptance:** Given the same raw corpus, two ingestion runs produce byte-identical passage tables. A randomly sampled passage's offsets, applied to the stored source text, reproduce the passage exactly.

#### FR-2 — LLM triple extraction agent `[M]`
The system shall extract candidate `(subject, predicate, object)` triples from each passage using an LLM agent, emitting for each triple the supporting source span.

- FR-2.1 Every emitted triple **must** carry `span_start`, `span_end`, and the verbatim `span_text`. A triple without a span is rejected at parse time. `[M]`
- FR-2.2 Output shall conform to the JSON schema in Appendix B; malformed output triggers bounded reparse/repair, then a logged hard failure. `[M]`
- FR-2.3 The naive one-shot configuration (no detection, no verification, no retry) shall be runnable as a first-class baseline `B0`. `[M]`
- FR-2.4 Prompts shall be versioned files under `prompts/`, referenced by ID and content hash in every run record. `[M]`
- FR-2.5 The extractor backend shall be swappable (hosted API vs. open-weights) behind one interface. `[S]`
- FR-2.6 Self-consistency sampling (n samples, vote) shall be available but **off by default** in v1. `[C]`

**Acceptance:** On a 50-passage smoke set, ≥95% of LLM responses parse without repair; 100% of committed triples have spans that resolve to real offsets in the stored passage.

#### FR-3 — Provenance and run records `[M]`
Every candidate triple shall carry a complete lineage record.

- FR-3.1 Record `run_id`, `config_hash`, `prompt_id`, `model_id`, `model_params`, `attempt_index`, timestamps. `[M]`
- FR-3.2 Record the full verdict history across all retry attempts — not just the final state. **The retry trajectory is the research object**; discarding intermediate attempts destroys the paper's core analysis. `[M]`
- FR-3.3 All records shall be append-only. `[M]`

#### FR-4 — Hallucination detection `[M]`
The system shall score each candidate triple for groundedness in its cited span and flag triples that appear fabricated.

- FR-4.1 Produce a calibrated score in `[0,1]` plus a binary decision at a configurable threshold. `[M]`
- FR-4.2 The decision threshold shall be tuned on a **development split only**, never on the test split. `[M]`
- FR-4.3 The detector shall consume only `(triple, span_text)` — **never** the ground-truth KG. See ADR-007. `[M]`
- FR-4.4 Report detector quality independently (precision/recall/AUROC vs. human labels) as its own result table. `[M]`
- FR-4.5 Support an `ABSTAIN` band for low-confidence scores routed straight to review. `[S]`
- FR-4.6 Emit a failure reason code, not just a boolean. `[M]`

#### FR-5 — Schema-aware verification `[M]`
The system shall validate each candidate triple against the target ontology before committing it to the graph.

- FR-5.1 Check entity-type validity, relation domain/range, and cardinality/consistency constraints. `[M]`
- FR-5.2 Use **T-Box only** (schema). Instance-level facts from the evaluation ground truth are forbidden inputs. `[M]` *(Violating this is the single most likely way to invalidate the entire study — see ADR-007.)*
- FR-5.3 Emit a specific, machine-readable failure reason per Appendix C — not a generic fail. `[M]`
- FR-5.4 Support both UMLS-derived (biomedical) and Wikidata-derived (general) schemas via one constraint interface. `[M]`
- FR-5.5 Constraint sets shall be declarative, versioned, and diffable. `[S]`

#### FR-6 — Verification-in-the-loop retry `[M]`
On failure, the system shall re-query the source passage with a targeted, failure-reason-specific re-extraction prompt, rather than discarding the triple.

- FR-6.1 The retry prompt shall cite the **specific** failure reason and the original span. `[M]`
- FR-6.2 Enforce a configurable retry budget `k` (default 3), globally and per-triple. `[M]`
- FR-6.3 Terminate on: pass, budget exhausted, no-change (the retry returns an equivalent triple), or oscillation (a previously-seen failed state recurs). `[M]`
- FR-6.4 On termination without pass, either discard or escalate per policy. `[M]`
- FR-6.5 The retry controller shall never see ground truth. `[M]`
- FR-6.6 Every retry attempt shall be logged with its prompt, response, and resulting verdict. `[M]`
- FR-6.7 Support per-reason retry policies (some failures are worth retrying, some are not). `[S]`

**Acceptance:** With `k=0`, VeriKG's output is bit-identical to verify-and-discard. Retry loops provably terminate — a fuzz test over 500 passages produces zero runs exceeding `k` attempts.

#### FR-7 — Graph construction and storage `[M]`
Passing triples shall be committed to a graph store with full provenance attached to each edge.

- FR-7.1 Each committed edge carries `doc_id`, `passage_id`, span offsets, `run_id`, confidence. `[M]`
- FR-7.2 Deduplicate structurally identical triples, merging (not overwriting) provenance. `[M]`
- FR-7.3 Entity canonicalization/linking to ontology identifiers where available; otherwise a surface-form node flagged `unlinked`. `[M]`
- FR-7.4 Export to a standard interchange format (JSONL + RDF/N-Triples). `[S]`

#### FR-8 — Evaluation harness `[M]`
The system shall score a constructed KG against ground truth and emit a complete results bundle.

- FR-8.1 Compute triple-level precision, recall, F1, and hallucination rate. `[M]`
- FR-8.2 Compute retry-loop efficiency: retries per recovered triple, marginal Δprecision and Δrecall per retry round, cost per recovered triple. `[M]`
- FR-8.3 Compute human-review workload reduction vs. a fully-manual baseline. `[M]`
- FR-8.4 Run all four baselines (`B0`–`B3`) and all ablations (`A0`–`A4`) from one command. `[M]`
- FR-8.5 Triple matching shall support exact, alias-normalized, and embedding-similarity modes; the mode is reported with every number. `[M]`
- FR-8.6 Report bootstrap confidence intervals and paired significance tests. `[M]`
- FR-8.7 Emit machine-readable results (`results.json`) plus paper-ready tables/figures. `[M]`

#### FR-9 — Human review queue `[S]`
The system shall present escalated triples to a reviewer with the source passage, highlighted span, failure reason, and full retry history, and shall record the adjudication.

- FR-9.1 Show the retry trajectory, so the reviewer sees what the system already tried. `[S]`
- FR-9.2 Record reviewer decision, reviewer ID, and timestamp; support double-annotation with disagreement flagging. `[M]` *(needed for the gold set, §3.4)*
- FR-9.3 Measure review time per triple — this is the evidence for `FR-8.3`. `[S]`

#### FR-10 — Service and dashboard `[S]`
A REST API and web dashboard for corpus upload, run launch/monitor, KG browsing, and the review queue.

- FR-10.1 REST endpoints for corpus, run, results, review. `[S]`
- FR-10.2 KG browser with provenance-on-click. `[S]`
- FR-10.3 Run comparison view (config diff + metric delta). `[C]`
- FR-10.4 The dashboard is a **convenience layer**. No experimental result may depend on it; the CLI is authoritative. `[M]`

### 2.5 Non-functional requirements

| ID | Requirement | Target / verification |
|---|---|---|
| **NFR-1** Performance | End-to-end throughput | ≥ 500 passages/hour at `k=3` with caching warm; measured, not guaranteed (API-bound) |
| **NFR-2** Cost | Per-passage API cost tracked and capped | Hard stop when a configured run budget is exceeded; cost reported per run |
| **NFR-3** Reliability | Transient API failures must not lose work | Exponential backoff, resumable runs, idempotent stages; a killed run resumes without duplicate LLM spend |
| **NFR-4** Reproducibility | Any published number regenerable from a config hash | `make reproduce RUN=<hash>` reproduces metrics within documented LLM nondeterminism; temperature 0 + response cache (ADR-009) |
| **NFR-5** Determinism | Non-LLM stages fully deterministic | Fixed seeds; identical inputs → identical outputs, byte-for-byte |
| **NFR-6** Observability | Every stage logs structured events | One `run.jsonl` per run, sufficient to rebuild all metrics offline |
| **NFR-7** Security | No secrets in the repo | `.env` + secret scanning in CI; the repo already carries a `.semgrep/` config — wire it into CI |
| **NFR-8** Compliance | UMLS terms respected | No bulk UMLS redistribution; release identifiers + code only (ADR-016) |
| **NFR-9** Maintainability | A new member ships a change in ≤1 day | README quickstart, typed interfaces, ADRs, ≤500-line modules |
| **NFR-10** Portability | Runs on any team laptop | `docker compose up` works on Linux/macOS/WSL2 |
| **NFR-11** Usability | Reviewer adjudicates a triple in <60 s median | Measured in the review study |
| **NFR-12** Extensibility | New verifier/detector added without touching the controller | Plugin interface; demonstrated by ≥2 implementations of each |

### 2.6 Requirements traceability

| Objective | Requirements | Experiment | Paper section |
|---|---|---|---|
| O1 reproduce baseline | FR-1, FR-2, FR-8 | `B0` | Experiments — Baseline |
| O2 lower hallucination | FR-4, FR-5, FR-8.1 | `A2`, `A3` vs `B0` | Results — Table 2 |
| O3 recall gain | FR-6, FR-8.1 | `A4` vs `B1`,`B2` | Results — Table 3 (**headline**) |
| O4 trade-off analysis | FR-3.2, FR-8.2 | Retry sweep `k∈{0..5}` | Analysis — Fig. 3 |
| O5 retry-budget rec. | FR-8.2, NFR-2 | Cost-per-recovered-triple | Discussion |
| O6 harness release | FR-8.4, NFR-4, NFR-10 | — | Artifact appendix |
| O7 submission | all | all | — |

---

## 3. Corpus & Data Specification

### 3.1 Design principle

Two domains, because a single-domain result invites the reviewer question *"does this generalize or did you tune to biomedicine?"* — and because if UMLS licensing stalls, Wikidata keeps you moving. Biomedical is the **primary** (higher stakes, matches the cited literature); general-domain is the **secondary validation**.

### 3.2 Data sources

| ID | Source | Role | License / access | Risk |
|---|---|---|---|---|
| `DS-1` | **PubMed abstracts** (E-utilities / annual baseline FTP) | Primary text corpus | Public; respect NCBI rate limits & usage policy (get an API key) | Low |
| `DS-2` | **UMLS Metathesaurus + Semantic Network** | Primary ontology (T-Box) + entity IDs | **UTS licence required** — free, but application + signed terms | ⚠ **Medium — apply Week 1** |
| `DS-3` | **Wikidata** (dumps / SPARQL) | Secondary ontology + ground-truth facts | CC0 | Low |
| `DS-4` | **DBpedia** | Optional cross-check for general domain | CC BY-SA | Low |
| `DS-5` | **MultiHal (2025)** | KG-grounded hallucination evaluation set — *directly reusable* | Check dataset licence | Low |
| `DS-6` | **WebQSP / GrailQA / QALD-10** | Reserved for future KGQA extension — **not v1** | Public | — |
| `DS-7` | **Team-annotated gold set** | The ground truth that actually decides the paper | Ours; release under CC BY | ⚠ **High effort** |

> **Fallback if UMLS is delayed:** substitute a fully-open biomedical ontology + a public biomedical relation-extraction gold set for the T-Box and instance ground truth, and note the substitution in the data card. Do not let a licence queue block Weeks 2–6.

### 3.3 Corpus construction plan

| Split | Size target | Purpose | Rule |
|---|---|---|---|
| `smoke` | 50 passages | Fast dev loop, CI | May be inspected freely |
| `dev` | 500 passages | Prompt iteration, threshold tuning, retry-policy design | **All tuning happens here** |
| `test` | 1,000 passages | Final reported numbers | **Frozen. Touched at most twice** (§7.5) |
| `test-general` | 500 passages (Wikidata domain) | Cross-domain validation | Frozen |

**Sampling protocol:** stratify by document length and by presence/absence of a known ground-truth relation, so the test set isn't accidentally easy. Sample with a fixed seed, commit the seed and the resulting ID list. Never re-sample without a new split name (`test-v2`), never silently.

**Splits are by `doc_id`, not by passage** — two passages from the same abstract must not straddle dev and test. This is the classic leakage bug in this exact task.

### 3.4 Gold-standard annotation protocol

This is the highest-effort, highest-value item in the project. Budget 3 weeks of part-time work across the team. **Start it in Week 4, not Week 14** — every result depends on it.

1. **Unit of annotation:** a `(passage, candidate_triple)` pair, labelled on two independent axes:
   - `grounded ∈ {yes, no, partial}` — is it entailed by the cited span? *(text-side)*
   - `correct ∈ {yes, no, unknown}` — is it true per the ground-truth KG? *(KG-side)*
   These are **not** the same label, and separating them is a genuine contribution (§7.2).
2. **Double annotation:** every item labelled independently by 2 members. Compute Cohen's κ. **Target κ ≥ 0.7**; if below, revise the guideline and re-annotate — do not average away disagreement.
3. **Adjudication:** a third member resolves disagreements. Log every adjudication with a one-line rationale — these become the guideline's examples.
4. **Guideline document:** a living `docs/ANNOTATION_GUIDE.md` with ≥15 worked positive/negative/edge examples. Freeze it before the test set is annotated.
5. **Volume target:** ≥1,000 adjudicated gold triples on `test`, ≥500 on `dev`. At ~2 min/triple/annotator with double annotation, that is ~100 person-hours — **20 h per member**. Plan it as real work with real slots on a calendar.
6. **Blinding:** annotators must not know which system config produced a triple. Shuffle and strip config metadata before annotation. Without this, your headline result is contaminated by expectation bias and a good reviewer will ask.

### 3.5 Canonical data schemas

Five append-only JSONL tables. Full field definitions in Appendix B.

```
documents.jsonl   doc_id, source, external_id, text, retrieved_at, license, meta
passages.jsonl    passage_id, doc_id, start, end, text, segmenter_id
candidates.jsonl  cand_id, passage_id, run_id, attempt_index, subject, predicate,
                  object, span_start, span_end, span_text, model_id, prompt_id, raw_response_ref
verdicts.jsonl    verdict_id, cand_id, verifier_id, decision, score, reason_code, detail, ts
graph_edges.jsonl edge_id, subject_uri, predicate_uri, object_uri, confidence, provenance[]
gold.jsonl        gold_id, passage_id, triple, grounded, correct, annotators[], kappa_round, adjudicated_by
```

### 3.6 Data card (fill and publish with the artifact)

Sections to complete before release: motivation · composition · collection process · preprocessing · uses · distribution · maintenance · **known limitations and biases** (PubMed skews English, Western, and toward positive results; Wikidata coverage is uneven across domains — state this plainly; reviewers respect stated limitations far more than unstated ones).

---

## 4. System Architecture

### 4.1 Context

```mermaid
flowchart LR
    U([Researcher]) --> CLI[VeriKG CLI]
    R([Domain reviewer]) --> DASH[Dashboard]
    CLI --> CORE
    DASH --> API[FastAPI service]
    API --> CORE
    subgraph CORE[VeriKG Core]
      P[Pipeline]
    end
    CORE <--> LLM[(LLM API)]
    CORE <--> ONT[(Ontology: UMLS / Wikidata T-Box)]
    CORE --> GDB[(Graph store)]
    CORE --> ART[(Run artifacts / logs)]
    ART --> EVAL[Evaluation harness]
    GOLD[(Gold set)] --> EVAL
    EVAL --> RES[results.json + figures]
```

### 4.2 Pipeline

```mermaid
flowchart TD
    A[Corpus ingest<br/>FR-1] --> B[Passage segmentation<br/>span tracking]
    B --> C[LLM extraction agent<br/>FR-2]
    C --> D{Hallucination<br/>detector<br/>FR-4}
    D -->|pass| E{Schema verifier<br/>FR-5}
    D -->|fail: reason| RC
    E -->|pass| F[Commit to graph<br/>FR-7]
    E -->|fail: reason| RC{Retry controller<br/>FR-6}
    RC -->|budget left| G[Targeted re-extraction<br/>prompt cites reason]
    G --> C
    RC -->|budget exhausted| H{Escalation policy}
    H -->|discard| X[Discarded + logged]
    H -->|escalate| I[Human review queue<br/>FR-9]
    I --> F
    F --> J[Evaluation harness<br/>FR-8]
```

**The one thing to get right:** the loop back from the retry controller into extraction must carry the *reason code and the original span*, not a generic "try again". A generic retry is just resampling — and resampling is a much weaker baseline that you should in fact **measure as an ablation** (`A4-random`) to prove your targeted prompts do real work. If targeted retry doesn't beat random resampling, you have no paper; find that out in Week 10, not Week 22.

### 4.3 Component responsibilities

| Component | Responsibility | Must not |
|---|---|---|
| `ingest` | Documents → passages with offsets | Call an LLM |
| `extract` | Passage (+ optional failure context) → candidate triples | Know about verifiers |
| `detect` | (triple, span) → groundedness score + reason | See the gold set or the KG |
| `verify` | (triple, T-Box) → decision + reason | See A-Box ground truth |
| `retry` | Orchestrate the loop, enforce budget & termination | Contain extraction/verification logic |
| `graph` | Persist, dedupe, canonicalize | Make quality decisions |
| `eval` | Score against gold, compute statistics | Modify any pipeline artifact |
| `api`/`ui` | Expose and visualise | Be on any experimental path |

### 4.4 Repository layout

```
verikg/
├── README.md                  # quickstart: clone → docker compose up → make smoke
├── Makefile                   # smoke | dev | test | reproduce | figures
├── docs/
│   ├── VERIKG_MASTER_GUIDE.md # this file
│   ├── ANNOTATION_GUIDE.md
│   ├── adr/                   # ADR-001.md …
│   └── DATA_CARD.md
├── configs/                   # Hydra/YAML; every run = one composed config
│   ├── base.yaml
│   ├── baselines/ B0..B3.yaml
│   └── ablations/ A0..A4.yaml
├── prompts/                   # versioned, hashed, never inline in code
│   ├── extract.v1.md
│   └── retry/ <reason_code>.v1.md
├── src/verikg/
│   ├── ingest/ extract/ detect/ verify/ retry/ graph/ eval/ api/
│   └── common/               # schemas, cache, logging, cost meter
├── tests/                     # unit | integration | golden | fuzz
├── frontend/
├── scripts/
├── data/                      # gitignored; DVC or manifest-tracked
└── runs/                      # gitignored artifacts; results.json committed
```

*(Per project convention: nothing working lives in the repo root; modules stay under 500 lines.)*

---

## 5. Architecture Decision Records (ADRs)

Format: Context · Decision · Consequences · Alternatives. Status: `Accepted` unless noted. Revisit any ADR at a milestone gate; supersede rather than edit.

---

### ADR-001 — Use hosted API LLMs for extraction, behind a swappable interface
**Status:** Accepted

**Context.** Extraction quality drives everything downstream. The proposal's key practical selling point (p. 56) is that this project needs *no GPU training* — "a CPU laptop and an API budget is sufficient". Open-weights models (LLaMA, Mistral) would need local serving hardware we do not have.

**Decision.** Use a hosted API LLM as the default extractor, accessed through a narrow `Extractor` interface with one concrete implementation per backend. Pin the exact model version string in config. Add an open-weights implementation only if a reviewer-facing reproducibility argument demands it.

**Consequences.**
- (+) Zero training infrastructure; matches the stated compute profile; fast iteration.
- (+) Reviewers reproduce with an API key, not a cluster.
- (−) API cost becomes a first-class constraint (`NFR-2`) and a caching requirement (ADR-009).
- (−) **Model deprecation risk:** a pinned model can be retired mid-project. Mitigation: cache every response (ADR-009), so past results survive; and record the model version in every run record.
- (−) Non-determinism even at temperature 0. Mitigation: cache + report variance across n=3 seeds for the headline table.

**Alternatives.** Local open-weights (rejected: no GPU); fine-tuned extractor (rejected: out of scope, contradicts the low-compute pitch).

---

### ADR-002 — Span-grounded triples are mandatory
**Status:** Accepted · **Load-bearing**

**Context.** "Hallucination" is only measurable if you can say *what the triple was supposed to be supported by*. Without a span, a triple's failure is unattributable, the detector has no input, and the retry prompt has nothing specific to point at.

**Decision.** Every candidate triple must carry `(span_start, span_end, span_text)` into the exact stored passage. Triples without a resolvable span are rejected at parse time and counted as extraction failures — not silently dropped.

**Consequences.**
- (+) Makes groundedness mechanically checkable; makes retries targeted; makes the review UI possible; makes provenance real.
- (+) Enables the grounded-vs-correct distinction (§7.2) that is a genuine contribution.
- (−) Constrains prompt design; LLMs sometimes paraphrase spans. Mitigation: fuzzy-match the returned span back to the passage with a similarity floor, and log the match quality as a metric of its own.
- (−) Slightly lowers raw extraction yield vs. span-free prompting. Accept it; report it.

**Alternatives.** Span-free extraction with post-hoc retrieval of supporting text (rejected: introduces a second error source and makes hallucination un-attributable).

---

### ADR-003 — NetworkX + JSONL for the prototype; Neo4j behind a `GraphStore` interface
**Status:** Accepted

**Context.** The synopsis lists "Neo4j or RDF triple store (NetworkX for prototyping)". The experimental corpus is thousands, not billions, of triples. Standing up a graph database in Week 2 buys nothing and costs a week.

**Decision.** JSONL edge tables + NetworkX in memory are the canonical store for all experiments. Define a `GraphStore` interface; add a Neo4j implementation in the demo/dashboard phase for the KG browser and the demo, once the science is done. Export N-Triples for interchange.

**Consequences.**
- (+) No infrastructure on the critical path; trivial reproducibility; graph metrics are one library call away.
- (+) Neo4j arrives as a *demo asset* when it is genuinely useful (visual browsing sells the project at reviews).
- (−) Won't scale past ~10⁶ triples. Irrelevant at our scale; note it as a limitation.

**Alternatives.** Neo4j from day 1 (rejected: infra cost, slower loop); pure RDF store from day 1 (rejected: SPARQL overhead for simple set operations).

---

### ADR-004 — Detector: fine-tuned encoder as primary, NLI zero-shot as fallback, LLM-judge as a *measured* comparator only
**Status:** Accepted

**Context.** Three plausible detectors: (a) fine-tune a domain encoder (DeBERTa/SciBERT/PubMedBERT) on labelled grounded/not-grounded pairs; (b) off-the-shelf NLI entailment (span ⊨ triple-as-sentence); (c) prompt an LLM to judge. (c) is easiest and is what everyone does — which is exactly why it is dangerous here: **using an LLM to check an LLM's output correlates their errors**, and a reviewer will say so.

**Decision.** Primary detector = fine-tuned encoder classifier (fits an 8 GB GPU or a Colab session; this is the only optional-GPU component). Fallback for Week 1–8 while gold labels accumulate = zero-shot NLI. LLM-as-judge is implemented **only as a comparison row in the detector-quality table** (`FR-4.4`), never as the production detector in the headline system.

**Consequences.**
- (+) Cheap at inference (CPU-viable), independent error profile from the extractor, defensible to reviewers.
- (+) The NLI fallback unblocks the pipeline before annotation completes — the loop can be end-to-end in Week 8 rather than Week 16.
- (−) Requires gold labels first → hard dependency on §3.4 annotation. This is the project's main scheduling coupling; it is why annotation starts Week 4.
- (−) One optional GPU session needed. Colab suffices.

**Alternatives.** LLM-judge as primary (rejected: correlated errors, cost, non-determinism); rules only (rejected: too weak).

---

### ADR-005 — Declarative constraints over the T-Box; SHACL-style semantics, own lightweight validator
**Status:** Accepted

**Context.** Schema verification needs entity-type checks, relation domain/range, and consistency constraints across two very different schemas (UMLS Semantic Network; Wikidata property constraints). Full SHACL engines are heavy and awkward over non-RDF-native data; ad-hoc Python `if` statements are unversioned, untestable, and produce useless failure reasons.

**Decision.** Express constraints as declarative YAML with SHACL-inspired semantics (`targetClass`, `path`, `class`, `datatype`, `cardinality`), validated by a small in-house validator (~300 lines) that emits **structured reason codes** (Appendix C). One constraint interface, two constraint sets (UMLS, Wikidata).

**Consequences.**
- (+) Constraints are diffable, reviewable, and testable; failure reasons are specific enough to drive a useful retry prompt — which is the whole point.
- (+) No heavyweight dependency; the validator is easy to explain in the paper.
- (−) We reimplement a small slice of SHACL. Bounded, and we only need that slice.
- (−) Constraint authoring is real work owned by the Knowledge lead.

**Alternatives.** Full SHACL engine (rejected: impedance mismatch, poor reason granularity); hard-coded Python checks (rejected: unversioned, untestable).

---

### ADR-006 — Retry loop: budget 3, reason-conditioned prompts, four termination conditions
**Status:** Accepted · **This is the contribution**

**Context.** The novelty is *iterative, targeted* re-extraction. Unbounded retries burn cost and can oscillate; a generic "try again" is just resampling and proves nothing.

**Decision.**
- Default budget `k = 3` per triple, tuned on `dev`, swept `k ∈ {0,1,2,3,4,5}` on `test` for the efficiency curve.
- Each retry prompt is selected by **reason code** from `prompts/retry/<reason_code>.v1.md`, and includes the original span, the rejected triple, and the specific violated constraint.
- Terminate on: **(1)** pass, **(2)** budget exhausted, **(3)** no-change (semantically equivalent triple returned), **(4)** oscillation (a previously-seen `(triple, reason)` state recurs).
- Maintain a per-triple visited-state set to detect (4).

**Consequences.**
- (+) Guaranteed termination; bounded worst-case cost = `k × extraction cost`.
- (+) The reason-conditioned design is exactly what distinguishes this from resampling — and is directly testable against the `A4-random` ablation.
- (−) Prompt-suite maintenance grows with the reason taxonomy. Cap the taxonomy at ~8 codes (Appendix C).
- (−) A retry can turn a *correct-but-oddly-phrased* triple into a *wrong* one. **Measure this**: report the "retry regression rate" (triples that were correct pre-retry and incorrect post-retry). Reviewers will ask; having the number is a strength.

**Alternatives.** Unbounded retry with confidence threshold (rejected: cost, no termination guarantee); single retry (rejected: kills the efficiency-curve analysis, which is objective O4).

---

### ADR-007 — Strict T-Box/A-Box separation; the loop never sees ground truth
**Status:** Accepted · **Non-negotiable — violating this invalidates the study**

**Context.** The evaluation ground truth (UMLS instance facts, Wikidata statements) is *also* a tempting verification resource. Using it inside the loop would produce spectacular precision — and a worthless paper, because the system would be checking its answers against the answer key.

**Decision.** A hard architectural boundary:
- **Inside the loop**, verification may use: the source passage, the ontology **schema** (T-Box: classes, relation domain/range, cardinality), and the trained detector.
- **Forbidden inside the loop**: gold triples, the evaluation KG's instance facts (A-Box), the test split in any form.
- Enforce mechanically: gold/A-Box loaders live in `eval/` and are **import-banned** from `extract/`, `detect/`, `verify/`, `retry/` — checked by a CI lint rule, not by discipline.

**Consequences.**
- (+) The study is methodologically sound and survives review.
- (+) Results transfer to the real use case (building a KG where no ground truth exists — which is the entire point of building it).
- (−) Verification is weaker than it could be, so absolute precision is lower. **This is correct**, and should be stated in the paper as a deliberate design constraint.
- (−) A future "external knowledge source" verifier (the proposal mentions re-querying an external KG) must use a source **disjoint from the evaluation ground truth** — e.g. verify Wikidata-domain output against a non-Wikidata source. Document any such choice as a new ADR.

**Alternatives.** None acceptable.

---

### ADR-008 — Triple matching: report exact, alias-normalized, and embedding modes together
**Status:** Accepted

**Context.** Scoring `(aspirin, treats, headache)` against gold `(Aspirin, therapeutic_use, Headache)` is a judgement call, and the chosen matching rule can swing precision/recall by tens of points. A single undisclosed matching rule is the most common way KG-construction papers become non-comparable.

**Decision.** Implement three matchers and **report all three for the headline table**: (1) `exact` — canonical URIs after linking; (2) `alias` — ontology-alias/lexical normalization + predicate mapping table; (3) `embed` — SentenceTransformer cosine ≥ τ on subject/object with predicate mapping. `alias` is the primary reported mode; the other two bound it. Every number in every table names its matcher.

**Consequences.**
- (+) Pre-empts the reviewer's sharpest methodological question, and turns a weakness into a rigor signal.
- (+) The spread between modes is itself an interesting finding.
- (−) 3× evaluation compute (cheap — evaluation is not the bottleneck) and wider tables. Use a compact three-column format.

**Alternatives.** Exact only (rejected: understates every system equally but unrealistically); embedding only (rejected: τ becomes an unfalsifiable knob).

---

### ADR-009 — Temperature 0 + content-addressed response cache
**Status:** Accepted

**Context.** `NFR-4` requires reproducibility, `NFR-2` requires cost control, and LLM APIs give neither for free. Re-running an ablation sweep from scratch would multiply cost by the number of configs, most of which share identical prefix calls.

**Decision.** All extraction calls at `temperature = 0`. Every request/response cached on disk, keyed by `sha256(model_id + prompt_text + params)`. Cache hits are free and instant. The cache is a first-class artifact: archived with the run bundle, so the numbers remain reproducible even if the model is later retired. A `--no-cache` flag exists for deliberate variance studies.

**Consequences.**
- (+) Ablations that share calls cost near-zero after the first run — this alone probably halves the API budget.
- (+) Results survive model deprecation (addresses ADR-001's main risk).
- (+) `make reproduce` works offline from an archived cache.
- (−) Cache can grow to tens of GB. Mitigation: compress; store cache separately from git; keep a manifest.
- (−) Temperature 0 ≠ determinism on hosted APIs. Mitigation: report n=3 repeat variance for the headline row so nondeterminism is quantified rather than assumed away.

---

### ADR-010 — Cost meter with hard per-run budget caps
**Status:** Accepted

**Context.** A retry loop is a cost multiplier by construction: worst case `(k+1)×` extraction. An unattended sweep can silently drain a student budget overnight.

**Decision.** Instrument every API call with token counts and priced cost. Each run config declares `max_cost_usd`; the runner aborts cleanly (checkpointed, resumable) on exceeding it. Cost is reported in `results.json` and appears in the paper as **cost-per-recovered-triple** — a practitioner-relevant number that strengthens objective O5.

**Consequences.** (+) No budget surprises; cost becomes a reported result rather than an embarrassment. (−) A little plumbing in the client wrapper.

---

### ADR-011 — Human review queue: mandatory for annotation, optional in the pipeline
**Status:** Accepted

**Context.** `FR-9` serves two masters: producing the gold set (§3.4, essential) and demonstrating workload reduction (nice-to-have, and a good demo).

**Decision.** Build the **annotation** capability first and treat it as infrastructure (Weeks 4–6, plain and fast — a minimal UI over the JSONL tables beats a beautiful one delivered in Week 16). The in-pipeline escalation queue reuses the same component later. Escalation policy in v1: escalate on `ABSTAIN` and on budget-exhausted-with-high-detector-confidence; discard otherwise.

**Consequences.** (+) The annotation bottleneck opens early; one component, two uses. (−) The early UI will be ugly. Correct trade-off — say so in the commit message and move on.

---

### ADR-012 — Plain Python orchestration; no agent framework in v1
**Status:** Accepted

**Context.** LangGraph/DSPy/LangChain offer loop orchestration out of the box. They also add abstraction between us and the exact prompt/response bytes — which is precisely the thing this project must measure, log, and reason about.

**Decision.** Implement the loop as explicit Python: a state machine over `candidates × attempts`, with our own logging and cache. No agent framework on the experimental path. Revisit only if the loop grows genuinely concurrent multi-agent structure.

**Consequences.**
- (+) Total control over prompts, retries, caching, and the trajectory log (`FR-3.2`) — all core research objects.
- (+) Nothing to explain away in the paper; no framework version in the reproducibility story.
- (−) We write ~200 lines a framework would provide. Worth it.

**Alternatives.** LangGraph (rejected: obscures the loop we are studying); DSPy (rejected: its prompt optimization would confound the "targeted prompt" contribution — that would be optimizing away our independent variable).

---

### ADR-013 — Next.js + Tailwind dashboard, built last, on the critical path of nothing
**Status:** Accepted

**Context.** The synopsis promises a React/Next.js dashboard. Frontend work is the classic way a research project spends its last month producing something no reviewer scores.

**Decision.** Next.js + Tailwind, per the synopsis. Scheduled **after** the headline experiments (Weeks 17–20). `FR-10.4` stands: no experimental result may depend on the UI. The annotation UI (ADR-011) is separate, earlier, and deliberately minimal.

**Consequences.** (+) Demo-ready for Review 2 and the poster, without risking the science. (−) If the schedule slips, the dashboard is the first thing cut — and the descope ladder (§1.6) already assumes so.

---

### ADR-014 — Hydra configs + a plain-file experiment tracker
**Status:** Accepted

**Context.** ~30+ runs across baselines, ablations, retry sweeps, two domains, three matchers. Without config discipline this becomes untraceable by Week 15, and the paper's tables become unverifiable.

**Decision.** Hydra-composed YAML; every run identified by `config_hash`. Tracking via committed `runs/<run_id>/results.json` + a generated `EXPERIMENTS.md` index — plain files in git, no external tracking service. Add W&B/MLflow only if the team genuinely wants dashboards.

**Consequences.** (+) Zero external dependency, works offline, diffs in code review, survives account/quota issues. (−) No fancy sweep UI; a `scripts/index_runs.py` covers 90% of it.

---

### ADR-015 — Docker Compose + Makefile as the reproducibility contract
**Status:** Accepted

**Decision.** Ship `docker compose up` for the service stack and a `Makefile` with exactly five verbs: `smoke`, `dev`, `test`, `reproduce`, `figures`. Pin dependencies with a lockfile. `make figures` regenerates every paper figure from `results.json` — no figure is ever hand-edited.

**Consequences.** (+) The artifact appendix writes itself; a reviewer's reproduction attempt is one command. (−) Docker maintenance overhead; keep the image thin.

---

### ADR-016 — Licence-aware release: identifiers and code, never restricted content
**Status:** Accepted

**Context.** UMLS is licence-restricted (`CON-2`); PubMed has usage policies; our own gold set is releasable. Getting this wrong could force a post-acceptance artifact retraction.

**Decision.** Release: all code, all configs, all prompts, the gold set **as (passage_id, offsets, labels) referencing public PMIDs** rather than redistributed text where terms require it, and UMLS **CUIs/identifiers only** — never Metathesaurus content. Publish `LICENSES.md` mapping every artifact to its terms. Have one team member verify against current UTS terms before release.

**Consequences.** (+) Compliant, releasable artifact. (−) Reproducers must obtain their own UMLS licence — normal in this field; document it in the README.

---

### ADR-017 — Two domains, biomedical primary
**Status:** Superseded by [ADR-023](adr/ADR-023-biomedical-only.md) — biomedical only

**Context.** Two domains double the evaluation and annotation cost, but a single-domain result invites "does it generalize?" and creates a single point of licence failure.

**Decision.** Biomedical (PubMed + UMLS) primary with the full ablation; Wikidata general-domain as a **reduced** validation study (headline configs only, no full sweep). If time compresses, the general-domain study is cut before any biomedical analysis (per §1.6, Rung 3).

**Consequences.** (+) Generalization evidence at ~30% of the cost of a full second study; licence risk hedged. (−) The secondary study is less complete — state that explicitly rather than letting a reviewer discover it.

---

### ADR-018 — `[Proposed]` Adopt conformal / calibrated abstention for the detector
**Status:** Proposed — decide at Milestone M5

**Context.** A raw classifier threshold gives no coverage guarantee. Conformal prediction on the dev split would yield a distribution-free bound on the abstention band, turning `FR-4.5` from a heuristic into a guarantee.

**Decision (pending).** Prototype during the ablation phase. Adopt only if it improves the precision/coverage frontier and does not delay the headline result. This is a **paper-strengthener, not a v1 blocker** — see §10.

---

## 6. Detailed Plan of Execution

### 6.1 Shape of the plan

26 weeks, six phases, eight gated milestones. Calendar anchors below assume a Semester-5 start in **August 2026** with Review 1 mid-semester and Review 2 at end of semester (per FF-180), continuing into Semester 6 for paper submission. **Adjust dates to your actual academic calendar; keep the week numbers and the gate criteria.**

The single most important scheduling decision: **the annotation effort starts in Week 4, not when it becomes convenient.** Everything downstream (detector training, all metrics, the entire results section) blocks on gold labels. It is the long pole; treat it as such.

```mermaid
gantt
    dateFormat YYYY-MM-DD
    axisFormat %b %d
    title VeriKG execution plan (adjust dates to your calendar)
    section P0 Foundation
    Setup, licences, lit re-verify   :p0, 2026-08-10, 14d
    section P1 Baseline
    Ingest + extraction + B0          :p1, after p0, 21d
    section P2 Gold data
    Annotation (rolling)              :crit, p2, 2026-09-07, 42d
    section P3 Components
    Detector + schema verifier        :p3, 2026-09-21, 28d
    section P4 The loop
    Retry controller + tuning         :crit, p4, 2026-10-19, 28d
    section P5 Experiments
    Ablations, sweeps, statistics     :crit, p5, 2026-11-16, 28d
    section P6 Delivery
    Dashboard, paper, artifact        :p6, 2026-12-14, 42d
```

### 6.2 Phase P0 — Foundation (Weeks 1–2)

| # | Task | Owner | Output |
|---|---|---|---|
| P0.1 | **Apply for UMLS/UTS licence** — do this on day 1 | Priyansh | Application submitted |
| P0.2 | **Re-verify the literature**: pull all three cited papers, confirm venue/status, confirm the ≈30% figure, scan for anything published since | Sakshant | `docs/LITERATURE.md` with verified citations |
| P0.3 | Repo scaffold, CI, pre-commit, Semgrep wired in, Docker skeleton | Sanket | `make smoke` runs (trivially) |
| P0.4 | LLM API keys, cost meter, response cache (ADR-009, ADR-010) | Aditya | Cached call demo + cost report |
| P0.5 | Corpus retrieval scripts; pull 50-passage smoke set | Sakshant | `data/smoke/` + provenance |
| P0.6 | Ratify ADRs 001–017; log any team amendments | All | `docs/adr/` committed |
| P0.7 | **Complete FF-180**: Group No., G.R. numbers, contacts, guide details (§Appendix E) | Aditya | Form submitted |

**🚦 Gate M0:** licence applied · citations verified · `make smoke` green · one cached LLM call end-to-end.
*If the ≈30% figure does not survive verification, revise §1.1's motivating claim now — the whole narrative depends on it.*

### 6.3 Phase P1 — Baseline reproduction (Weeks 3–5)

> The proposals document is emphatic (p. 58): *start with the literature reproduction, not the novel contribution.* Three to four weeks reproducing a baseline de-risks the entire timeline and gives you a claim reviewers trust.

| # | Task | Owner | Output |
|---|---|---|---|
| P1.1 | Corpus ingest + segmentation with span tracking (`FR-1`) | Sakshant | `documents.jsonl`, `passages.jsonl` |
| P1.2 | Extraction agent v1 + prompt suite (`FR-2`) | Aditya | `prompts/extract.v1.md`, candidates |
| P1.3 | Span validation & fuzzy re-anchoring (ADR-002) | Aditya | Span match-quality metric |
| P1.4 | Run record / provenance plumbing (`FR-3`) | Sanket | `runs/<id>/run.jsonl` |
| P1.5 | Baseline `B0` (naive one-shot) on `dev` | Aditya | First hallucination-rate estimate |
| P1.6 | Baseline `B3` (OpenIE-style rule pipeline) | Priyansh | Non-LLM reference point |
| P1.7 | Dev/test split construction, frozen by `doc_id` (§3.3) | Sakshant | Committed split manifests |

**🚦 Gate M1 (≈Week 5):** `B0` runs end-to-end on `dev`; naive hallucination rate estimated and compared to the published figure; splits frozen and committed.

### 6.4 Phase P2 — Gold annotation (Weeks 4–9, rolling, parallel to everything)

| # | Task | Owner | Output |
|---|---|---|---|
| P2.1 | Write `ANNOTATION_GUIDE.md` with ≥15 worked examples | Sakshant | Guideline v1 |
| P2.2 | Minimal annotation UI over JSONL (ADR-011) | Sanket | Annotation tool |
| P2.3 | Pilot round: 100 items, all 5 annotators, compute κ | All | κ report; guideline v2 |
| P2.4 | **Main annotation: ≥500 dev + ≥1,000 test items, double-annotated, blinded** | All (20 h each) | `gold.jsonl` |
| P2.5 | Adjudication of disagreements + rationale log | Sakshant + rotating | Adjudicated gold |

**🚦 Gate M2 (≈Week 9):** κ ≥ 0.7 · ≥1,500 adjudicated gold triples · guideline frozen.
*This gate is the one most likely to slip. If κ < 0.7 at the pilot, stop and fix the guideline — annotating faster on a broken guideline produces a broken paper.*

### 6.5 Phase P3 — Detection & verification (Weeks 6–10)

| # | Task | Owner | Output |
|---|---|---|---|
| P3.1 | Zero-shot NLI detector (unblocks the loop before gold is ready — ADR-004) | Prathmesh | `detect/nli.py` |
| P3.2 | Fine-tuned encoder detector + calibration (`FR-4`) | Prathmesh | Model + model card |
| P3.3 | Detector quality table incl. LLM-judge comparator (`FR-4.4`) | Prathmesh | Results table |
| P3.4 | Ontology ingest: UMLS Semantic Network + Wikidata constraints | Priyansh | T-Box artifacts |
| P3.5 | Declarative constraint sets + validator (`FR-5`, ADR-005) | Priyansh | `verify/` + YAML constraints |
| P3.6 | **Failure-reason taxonomy finalized** (Appendix C) — the retry prompts depend on it | Priyansh + Aditya | ≤8 reason codes |
| P3.7 | Entity canonicalization / linking (`FR-7.3`) | Priyansh | Linker + unlinked-rate metric |
| P3.8 | **CI lint enforcing T-Box/A-Box separation (ADR-007)** | Sanket | Failing build on violation |

**🚦 Gate M3 (≈Week 10):** detector ≥ agreed AUROC on dev · verifier emits specific reason codes on 100% of failures · leakage lint green.

### 6.6 Phase P4 — The retry loop (Weeks 11–14) — *the contribution*

| # | Task | Owner | Output |
|---|---|---|---|
| P4.1 | Retry controller state machine, budget, 4 termination conditions (ADR-006) | Aditya | `retry/` |
| P4.2 | Reason-conditioned retry prompt suite (one per code) | Aditya | `prompts/retry/*.md` |
| P4.3 | Escalation policy + queue integration (`FR-9`) | Sanket | Review queue live |
| P4.4 | Graph commit, dedup, provenance merge (`FR-7`) | Priyansh | `graph_edges.jsonl` |
| P4.5 | **`A4-random` control: untargeted resampling at the same budget** | Aditya | The control that proves targeting works |
| P4.6 | Retry-policy tuning on `dev` only | Aditya + Prathmesh | Tuned `k`, per-reason policies |
| P4.7 | Termination fuzz test over 500 passages | Sanket | Zero over-budget runs |

**🚦 Gate M4 (≈Week 14) — MID-SEMESTER REVIEW 1:** full loop runs end-to-end on `dev`; **targeted retry beats untargeted resampling on dev**; Review-1 report submitted.

> ⚠️ **Decision point.** If targeted retry does *not* beat random resampling on dev, do not push forward hoping the test set is kinder. Diagnose (reason codes too coarse? prompts too generic? detector too noisy?) or descend to Rung 2 of §1.6. Rung 2 is still a publishable paper. A null result discovered in Week 14 is recoverable; the same result discovered in Week 24 is not.

### 6.7 Phase P5 — Experiments & analysis (Weeks 15–18)

| # | Task | Owner | Output |
|---|---|---|---|
| P5.1 | Evaluation harness complete: all metrics, 3 matchers, bootstrap CIs (`FR-8`) | Sakshant | `eval/` |
| P5.2 | Full baseline suite `B0`–`B3` on frozen `test` | Sakshant | Table 1 |
| P5.3 | Ablation ladder `A0`–`A4` (marginal contribution of each component) | Prathmesh | Table 2 |
| P5.4 | Retry-budget sweep `k ∈ {0..5}` → efficiency curve (objective O4) | Aditya | Figure 3 |
| P5.5 | **Retry regression rate** (correct → incorrect after retry, per ADR-006) | Sakshant | Table 4 |
| P5.6 | Cross-domain run on Wikidata subset (ADR-017) | Priyansh | Table 5 |
| P5.7 | Human-review workload study (`FR-8.3`) | Sanket | Workload numbers |
| P5.8 | Statistical testing + n=3 variance on the headline row | Sakshant | CIs, p-values |
| P5.9 | Qualitative error analysis: 50 hand-inspected failures | All | Error taxonomy for the paper |

**🚦 Gate M5 (≈Week 18):** all headline numbers frozen with CIs · `make reproduce` regenerates them · every figure generated by `make figures`.

### 6.8 Phase P6 — Delivery (Weeks 19–26)

| # | Task | Owner | Output |
|---|---|---|---|
| P6.1 | Dashboard + KG browser + Neo4j demo backend (ADR-013, ADR-003) | Sanket | Demo |
| P6.2 | Paper draft (§11 outline; one section per member) | All | Draft v1 |
| P6.3 | Internal review round + guide review | All | Draft v2 |
| P6.4 | Artifact packaging, data card, `LICENSES.md` (ADR-016) | Sakshant + Priyansh | Public repo |
| P6.5 | Re-verify all citations against current status (per p. 58) | Sakshant | Final bibliography |
| P6.6 | Camera-ready formatting, plagiarism/similarity check | Aditya | Submission package |
| P6.7 | Review-2 report, poster, demo rehearsal | All | Review 2 pack |

**🚦 Gate M6 (≈Week 22) — END-OF-SEMESTER REVIEW 2:** demo runs live; results presented; Review-2 report submitted.
**🚦 Gate M7 (≈Week 26):** paper submitted to a matched IEEE venue; artifact public.

### 6.9 Weekly operating cadence

| When | What | Duration |
|---|---|---|
| Mon | Standup: what shipped, what's blocked, what's this week | 20 min |
| Wed | Working session: pair on the current critical-path item | 2 h |
| Fri | Demo + experiment-log review; update `EXPERIMENTS.md` | 45 min |
| Fri | Guide sync (bi-weekly): one page — done / next / blocked | 30 min |
| Gate weeks | Gate review against the criteria above; go/descope decision recorded as an ADR | 1 h |

### 6.10 RACI (compressed)

| Activity | Aditya | Prathmesh | Priyansh | Sakshant | Sanket |
|---|---|---|---|---|---|
| Extraction & prompts | **A/R** | C | C | I | I |
| Detector | C | **A/R** | I | C | I |
| Schema verification | C | I | **A/R** | I | I |
| Retry loop | **A/R** | C | C | I | I |
| Corpus & gold set | C | C | C | **A/R** | R |
| Evaluation & statistics | C | C | I | **A/R** | I |
| Platform, CI, UI | I | I | I | C | **A/R** |
| Paper | R | R | R | **A/R** | R |

---

## 7. Experimental Protocol

### 7.1 Systems under comparison

| ID | System | Purpose |
|---|---|---|
| `B0` | Naive one-shot LLM extraction, no checks | Reproduce the ≈30% hallucination baseline |
| `B1` | Detect-and-discard (2026 detection paper's approach) | Prior work #1 |
| `B2` | Verify-and-discard (2026 schema paper's approach) | Prior work #2 |
| `B3` | Rule-based OpenIE-style pipeline | Non-LLM reference |
| `A0` | Extraction only (= `B0`) | Ablation floor |
| `A1` | + hallucination detection | Marginal contribution of detection |
| `A2` | + schema verification | Marginal contribution of verification |
| `A3` | + both, no retry | Combination without the loop |
| `A4` | **+ targeted retry loop = VeriKG (full)** | The proposed system |
| `A4-random` | Full system, but retries with an untargeted prompt | **The control that isolates the contribution** |

`A3` vs `A4` isolates the loop. `A4-random` vs `A4` isolates *targeting*. Both comparisons are necessary; the second is the one that makes the paper credible.

### 7.2 Metrics

Let `C` = constructed triples, `G` = gold triples, `M(·,·)` = the matcher (ADR-008).

| Metric | Definition | Note |
|---|---|---|
| **Precision** | `|C ∩_M G| / |C|` | Reported per matcher |
| **Recall** | `|C ∩_M G| / |G|` | **The headline metric** — the loop's whole purpose |
| **F1** | harmonic mean | Secondary |
| **Hallucination rate** | `|{c ∈ C : ¬grounded(c, span(c))}| / |C|` | **Text-side, not KG-side** |
| **Retry efficiency** | recovered triples per retry round; marginal ΔP, ΔR per round | Objective O4 |
| **Cost per recovered triple** | `Δcost / Δ(recovered)` | Objective O5 |
| **Retry regression rate** | correct-before-retry → incorrect-after | Honesty metric (ADR-006) |
| **Review workload reduction** | escalated triples vs. all triples needing manual check | `FR-8.3` |
| **Unlinked entity rate** | fraction of nodes with no ontology ID | Diagnostic |
| **Span match quality** | fuzzy-match score of returned spans | Diagnostic (ADR-002) |

> **The distinction worth a paragraph in the paper.** *Hallucination rate* (is the triple supported by the cited text?) and *precision* (is the triple in the ground-truth KG?) are different measurements, and the gap between them is informative. A triple can be perfectly grounded in the source and still absent from the gold KG — because the KG is incomplete, not because the model erred. Prior work tends to conflate these; measuring both, and reporting the gap, is a real contribution and costs you nothing beyond annotating two labels instead of one (§3.4).

### 7.3 Experimental design

Following the proposal's design (p. 50): run `B0` on both corpora to reproduce ≈30%; then add detection, then verification, then the full loop, measuring precision **and** recall at each stage — a clean ablation showing each component's marginal contribution. Then sweep `k` and report the efficiency curve with its diminishing-returns inflection, yielding the practitioner recommendation.

### 7.4 Statistics

- **Bootstrap CIs**: 1,000 resamples over documents (not triples — triples within a document are correlated). Report 95% CIs on every headline number.
- **Paired significance**: paired permutation test on per-document scores for `A4` vs each of `B1`, `B2`, `A3`, `A4-random`.
- **Multiple comparisons**: Holm–Bonferroni across the primary comparison family; state the family explicitly.
- **Variance from LLM nondeterminism**: n=3 repeats of the headline config; report mean ± sd.
- **Effect size**, not just p-values: report absolute pp differences with CIs.

### 7.5 Test-set discipline

The `test` split is touched **at most twice**: once at Gate M5 for the headline numbers, once (if truly necessary) after a methodological fix, and that second touch must be disclosed in the paper. All tuning, prompt iteration, threshold selection, and retry-policy design happens on `dev`. Write this rule on the wall.

### 7.6 Compute & cost budget (estimate — refine after Week 3)

| Item | Estimate |
|---|---|
| Extraction, all runs, cache-warm | dominated by first full pass over `dev`+`test` |
| Retry multiplier | up to `(k+1)×` on failing triples only, ≈ 1.3–1.8× overall |
| Ablation sweep | near-free after ADR-009 caching |
| Detector fine-tuning | 1–3 Colab/8 GB GPU sessions |
| Everything else | CPU laptop |

Instrument first, then extrapolate: measure actual cost per passage on the 50-passage smoke set in Week 2 and multiply. Do not guess the budget — `ADR-010` exists so this number is observed, not assumed.

---

## 8. Test & Quality Strategy

| Layer | Scope | Gate |
|---|---|---|
| **Unit** | Parsers, span resolution, constraint validator, matchers, cost meter | ≥80% coverage on `src/verikg/common`, `verify`, `eval` |
| **Golden** | 20 frozen `(passage → expected candidates)` pairs with a cached LLM response | Byte-stable; a diff means a prompt or parser changed — intentionally or not |
| **Integration** | Full pipeline on the 50-passage smoke set with a stubbed LLM | Runs in CI in < 3 min |
| **Fuzz/property** | Retry termination: no run ever exceeds `k`; no oscillation | 500-passage fuzz, zero violations |
| **Leakage** | CI lint: `eval/` and gold loaders un-importable from loop modules (ADR-007) | Build fails on violation |
| **Reproducibility** | `make reproduce` on an archived run bundle | Metrics match within documented tolerance |
| **Security** | Semgrep (already configured in `.semgrep/`) + secret scanning | No high-severity findings; no secrets |
| **Statistical** | Every reported number carries a CI and a named matcher | Manual checklist at Gate M5 |

**Definition of Done** (any task): code merged with tests · config committed · ADR written if a real alternative existed · experiment logged in `EXPERIMENTS.md` · docs updated · CI green.

---

## 9. Risk Register

| ID | Risk | L | I | Mitigation | Owner | Trigger → action |
|---|---|---|---|---|---|---|
| R1 | **UMLS licence delayed or denied** | M | H | Apply Week 1; Wikidata-first fallback; open biomedical ontology substitute | Priyansh | No approval by Week 4 → switch primary domain, note in data card |
| R2 | **Annotation slips; gold set too small** | **H** | **H** | Start Week 4; 20 h/member scheduled; NLI detector unblocks the loop meanwhile | Sakshant | <50% by Week 7 → cut test to 600 items, cut general domain |
| R3 | **Targeted retry ≈ random resampling** (no contribution) | M | **H** | Test at Gate M4 on dev; refine reason taxonomy/prompts | Aditya | Fails at M4 → diagnose once, else descope to Rung 2 |
| R4 | **Ground-truth leakage invalidates results** | M | **Critical** | ADR-007 + CI lint + gate checklist | Sanket | Any violation → halt, re-run affected experiments |
| R5 | API cost overrun | M | M | Cost meter, hard caps, aggressive caching (ADR-009/010) | Aditya | 70% budget by Week 15 → reduce corpus, not rigor |
| R6 | Pinned model deprecated mid-project | M | M | Archived response cache preserves results; version recorded per run | Aditya | Deprecation notice → freeze cache, re-run headline on successor, report both |
| R7 | Cited "2026" papers change status / a competing paper appears | M | M | Week-1 re-verification + Week-25 re-check (p. 58) | Sakshant | Competing paper → reframe as complementary, cite it, differentiate |
| R8 | Cannot reproduce ≈30% baseline | M | M | Different corpus/model/definition are all legitimate explanations | Aditya | Gap >10 pp → document the difference; it becomes a finding, not a failure |
| R9 | Frontend consumes the endgame | M | M | ADR-013 sequencing; UI off the critical path | Sanket | Week 21 and results incomplete → cut UI to a static demo |
| R10 | Team availability (exams, placements) | **H** | M | Single-owner accountability; buffer at Weeks 19–20; descope ladder | All | Two members unavailable >2 weeks → descend one rung |
| R11 | Detector overfits a small gold set | M | M | Dev-only tuning, cross-validation, report CIs | Prathmesh | Dev–test gap > 10 pp → simplify model, report honestly |
| R12 | Retry degrades correct triples | M | M | Measure regression rate (ADR-006); per-reason retry policies | Aditya | Regression > recovery → restrict retry to specific reason codes |

---

## 10. How to Improve the System

Organised by when it is worth doing. **Do not start any Tier 2 or 3 item before Gate M5.** The most common failure mode for a project this well-specified is building interesting extensions instead of finishing the headline result.

### Tier 1 — Cheap wins during the project (do these)

1. **Per-reason retry policies.** Not all failures deserve the same budget. A domain/range violation is often fixable in one retry; a "no support in span" failure usually means the fact isn't there. Allocate budget per reason code — this alone can improve cost-per-recovered-triple substantially, and it's a paper-worthy finding.
2. **Retry-prompt ablation.** Vary how much context the retry prompt carries (reason only · reason + constraint · reason + constraint + counterexample). Cheap to run once the loop exists, and it tells reviewers *why* targeting works.
3. **Early-exit on confident passes.** Skip the schema verifier when the detector is very confident and the triple's types are already canonical. Pure cost saving, no quality change.
4. **Self-consistency at the extraction stage** (`FR-2.6`). Sample n=3, keep triples appearing in ≥2 samples. Cheap precision gain; measure whether it makes retry redundant — if it does, that's an interesting negative result worth reporting.
5. **Confidence-weighted graph edges.** Store detector score on each edge and report precision at multiple confidence thresholds. Turns one number into a curve, which reviewers prefer.
6. **Batch and cache aggressively.** Batch API calls per passage group; the cache (ADR-009) already exists — measure and report the hit rate, it strengthens the reproducibility claim.
7. **Calibration plots for the detector.** Reliability diagram + ECE. Three hours of work, and it makes the detector section look serious.

### Tier 2 — Post-M5, strengthens the paper

8. **Conformal abstention (ADR-018).** Distribution-free coverage guarantee on the abstention band. Converts a tuned threshold into a *guarantee* — a genuine methodological upgrade and a strong reviewer signal.
9. **Active learning for the detector.** Use the escalated-review queue to select the most informative triples for annotation. Closes the loop between §3.4 and `FR-4`, and directly reduces the annotation cost that is your biggest bottleneck (R2).
10. **Bandit-allocated retry budget.** Treat "how many retries for this reason code" as a multi-armed bandit optimizing recovered-triples-per-dollar. Turns the static `k` recommendation into an adaptive policy — a natural "future work" that you could actually deliver.
11. **Contradiction detection across the graph.** Once triples are committed, check for mutually inconsistent edges (same subject–predicate with conflicting objects under a functional-property constraint). Catches a failure class that neither per-triple detection nor per-triple schema checking can see, because it is a *global* property.
12. **A second, disjoint external verifier.** The proposal mentions re-querying an external knowledge source. Doable *only* under ADR-007's disjointness rule — e.g. verify Wikidata-domain output against a non-Wikidata source. Document as a new ADR if pursued.
13. **Cost-aware model routing.** Cheap model for first-pass extraction, stronger model only for retries. Retries are where reasoning matters and volume is low — this is likely a large cost win for negligible quality loss, and is exactly the kind of practical finding practitioners cite.
14. **Human-in-the-loop efficiency study.** Measure reviewer time with vs. without the retry trajectory shown (`FR-9.1`). A small, clean user study that substantially strengthens the workload-reduction claim.

### Tier 3 — Journal extension / next milestone

15. **Incremental KG maintenance.** New documents arrive over time; update rather than rebuild. Named in the proposal as the primary journal-level extension. Requires edge versioning and a retraction mechanism — design the schema for it now (cheap), build it later.
16. **End-to-end KGQA impact.** Connect the constructed KG to a graph-grounded QA system (WebQSP/GrailQA/QALD-10 are already listed in `DS-6`) and measure how KG quality propagates to answer accuracy. This is the "so what" question a strong reviewer asks, and answering it converts a conference paper into a journal paper.
17. **Multilingual extension** via MultiHal's multilingual coverage.
18. **Learned verifier.** Replace hand-authored constraints with a model trained to predict schema violations; compare against the declarative validator. Tests whether ADR-005's hand-authoring was necessary.
19. **Cross-document coreference and entity resolution** — currently a known limitation; likely a meaningful recall gain.
20. **Open the benchmark as a shared task.** The harness (`O6`) plus the gold set is the seed of a community benchmark. This is how a student project becomes cited work.

### System-quality improvements (engineering, ongoing)

- Contract tests on the `Extractor`/`Detector`/`Verifier` interfaces so `NFR-12` is enforced rather than aspirational.
- Golden-test the prompt suite so prompt edits become visible in code review (prompts are code).
- A `make paper` target that regenerates every table and figure from `results.json` — eliminates the transcription errors that plague deadline weeks.
- Structured logging with a stable event schema, so any metric can be recomputed offline from `run.jsonl` without re-running the pipeline.
- A one-page `EXPERIMENTS.md` auto-generated index of every run. The proposals document's closing advice is explicit: *keep an experiment log from day one* — reviewers and advisors will ask for ablations, and a clean log makes the experimental section dramatically faster to write.

---

## 11. Publication Plan

### 11.1 Venue strategy

| Priority | Venue | Fit | Note |
|---|---|---|---|
| 1 | **IEEE Big Data** | KG construction at scale, applied ML | Named in the proposal |
| 2 | **IEEE ICDM** | Mining + KG quality | Named in the proposal |
| 3 | **IEEE IJCNN** | Broad neural/AI | Named in the proposal |
| 4 | **IEEE CAI / IEEE ICMLA** | Applied AI, more accessible | Good match for a first paper |
| 5 | **IEEE Access** (journal) | Rolling submission, Scopus/SCIE | **Fallback if a conference deadline is missed** |

**Always pull the current CFP and deadline from the conference's own site before committing** — dates and scope shift year to year.

### 11.2 Paper outline mapped to artifacts

| Section | Source in this project |
|---|---|
| Abstract | O1–O5 results |
| 1. Introduction | §1.1 problem, the ≈30% figure (verified), §1.2 insight |
| 2. Related work | `docs/LITERATURE.md` — the three cited papers + Week-25 refresh |
| 3. Problem formulation | §2.2 definitions, §7.2 grounded-vs-correct distinction |
| 4. Method: VeriKG | §4.2 pipeline, ADR-002/005/006/007 |
| 5. Experimental setup | §3 corpora, §3.4 annotation, §7.1 systems, ADR-008 matching |
| 6. Results | Tables 1–5, Figure 3 (retry-efficiency curve) |
| 7. Analysis | Ablation ladder, regression rate, cost-per-recovered-triple, error taxonomy |
| 8. Limitations | ADR-007 constraint, ADR-017 reduced secondary study, ADR-003 scale, corpus biases |
| 9. Conclusion & future work | §10 Tier 3 |
| Artifact appendix | ADR-015/016, data card |

### 11.3 Figure list (all generated by `make figures`)

1. System architecture (from §4.2).
2. Precision/recall for `B0`–`B3` and `A0`–`A4` (the ablation ladder — the paper's spine).
3. **Retry-efficiency curve**: marginal ΔP/ΔR and cost vs. `k`, with the diminishing-returns inflection annotated. *This is the figure the paper is remembered for.*
4. Detector reliability diagram.
5. Failure-reason distribution, before vs. after retry.
6. Cost per recovered triple vs. `k`.
7. Cross-domain comparison (biomedical vs. general).

### 11.4 Writing discipline

Start the paper at **Gate M3**, not Gate M5. Write Method and Experimental Setup while you build them — they are far more accurate written from a running system than reconstructed from memory in Week 24. Keep a `paper/` directory in the repo from Week 10.

---

## 12. Engineering Operations

### 12.1 Branching & review
`main` always green. Feature branches `feat/<area>-<short>`; one reviewer per PR; PR template asks: *which FR? which ADR? experiment logged?*

### 12.2 CI pipeline
lint → type-check → unit → integration (stubbed LLM) → **leakage lint (ADR-007)** → Semgrep → golden tests. No merge on red.

### 12.3 Configuration
Every run = one composed Hydra config → one `config_hash`. No experiment is ever launched from edited-in-place code. If you changed something to run it, commit the change first.

### 12.4 Secrets
`.env` locally, CI secrets in the runner. Secret scanning in pre-commit and CI. Never a key in a notebook, a config, or a screenshot in a review slide.

### 12.5 Experiment log (`EXPERIMENTS.md`)
One row per run — auto-generated from `runs/*/results.json`:

```
| run_id | date | config_hash | system | split | matcher | P | R | halluc. | k | cost | notes |
```

The `notes` column is where the actual value is: *why* you ran it, and what you concluded. A run with no note is a run you will not be able to interpret in Week 24.

### 12.6 Documentation upkeep
This guide is updated at every gate. ADRs are appended, never rewritten. When a decision changes, write a new ADR that supersedes the old one and say why — the trail of reversed decisions is the most useful thing in this document a year from now.

---

## Appendices

### Appendix A — Glossary
See §2.2. Additional: **T-Box** (schema/terminology) · **A-Box** (instance assertions) · **CUI** (UMLS Concept Unique Identifier) · **OpenIE** (open information extraction) · **NLI** (natural language inference) · **κ** (Cohen's kappa, inter-annotator agreement) · **ECE** (expected calibration error) · **pp** (percentage points).

### Appendix B — Core JSON schema (candidate triple)

```json
{
  "cand_id": "sha256:...",
  "run_id": "run_2026_09_14_a1b2c3",
  "config_hash": "cfg:9f8e7d",
  "passage_id": "psg:...",
  "attempt_index": 0,
  "subject": {"surface": "aspirin", "uri": "UMLS:C0004057", "type": "Drug"},
  "predicate": {"surface": "treats", "uri": "UMLS:REL_treats"},
  "object": {"surface": "headache", "uri": "UMLS:C0018681", "type": "Disease"},
  "span_start": 142,
  "span_end": 198,
  "span_text": "aspirin is commonly used to relieve headache",
  "span_match_score": 0.97,
  "model_id": "<pinned-model-version>",
  "prompt_id": "extract.v1#sha256:...",
  "raw_response_ref": "cache:sha256:...",
  "created_at": "2026-09-14T10:22:31Z"
}
```

### Appendix C — Failure-reason taxonomy (cap at 8 codes)

| Code | Meaning | Retry-worthy? |
|---|---|---|
| `NO_SPAN_SUPPORT` | Triple not entailed by the cited span | Low — usually a genuine hallucination |
| `SPAN_UNRESOLVABLE` | Returned span doesn't match the passage | **High** — often a formatting slip |
| `ENTITY_TYPE_INVALID` | Subject/object type not in the ontology | **High** |
| `RELATION_UNKNOWN` | Predicate not in the schema | **High** — often a paraphrase of a valid relation |
| `DOMAIN_VIOLATION` | Subject type invalid for this relation | **High** |
| `RANGE_VIOLATION` | Object type invalid for this relation | **High** |
| `CARDINALITY_VIOLATION` | Violates a functional/cardinality constraint | Medium |
| `MALFORMED` | Output failed schema parsing | **High** — a repair prompt usually fixes it |

The "retry-worthy?" column is the starting hypothesis for the per-reason policies in §10 item 1 — **measure it, don't assume it**.

### Appendix D — Prompt template skeletons

**Extraction** (`prompts/extract.v1.md`): task framing · output JSON schema · **span requirement stated as a hard constraint** · 2–3 few-shot examples including one negative ("no extractable triple") · explicit instruction to prefer omission over speculation.

**Retry** (`prompts/retry/<code>.v1.md`): the original passage · the rejected triple · **the specific violated constraint in plain language** · what a valid alternative would look like for this reason code · the same output schema · an explicit option to answer "no valid triple exists in this span" — without that escape hatch, the model will invent one, and you will have built a hallucination amplifier.

### Appendix E — FF-180 form completion checklist

From the current state of `FF_180_Project19_KnowledgeGraph.docx` — synopsis, title, area, team roster, Department (AIML-E), Academic Year (2026-27), and Semester (5) are **complete**. Still outstanding:

- [ ] Group No.
- [ ] G.R. numbers for all 5 members
- [ ] Contact numbers for all 5 members
- [ ] Email IDs for all 5 members
- [ ] Class & Div / Roll No. for Aditya Patil (roll no. blank in the current document)
- [ ] Name of Internal Guide + contact number & email
- [ ] Guide / Coordinator / HoD approval signatures

### Appendix F — Reading list (verify status in Week 1, re-check in Week 25)

1. *Detecting Hallucinations for LLM-based Knowledge Graph Reasoning* (2026, arXiv 2606.19351) — the ≈29.65% measurement + detection classifier. **Primary motivation.**
2. *Schema-Aware Planning and Hybrid Knowledge Toolset for Reliable KG Triple Verification* (2026, arXiv preprint) — one-shot schema verification. **Primary method source.**
3. *LLM-Empowered Knowledge Graph Construction: A Survey* (2025) — establishes verification/quality control as the least mature pipeline stage. **Gap framing.**
4. MultiHal (2025) — multilingual KG-grounded hallucination evaluation.
5. SHACL specification — for ADR-005's constraint semantics.
6. Conformal prediction primer — for ADR-018.

> Per the proposals document (p. 58): several of these are very recent and some may still be under review. Re-check arXiv/OpenReview/the venue site close to submission — a 3–4 month-old literature scan can miss a directly relevant new paper in this space.

---

*End of document. Update at every milestone gate; supersede ADRs rather than editing them.*
