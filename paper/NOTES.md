# Paper notes — VeriKG

**This is a capture file, not a draft.** Nothing here is paper prose. It holds the content,
numbers, citations and decisions the paper will be built from, so that Week 6 is *assembly*
rather than *reconstruction from memory*.

Started 2026-08-19. Target: paper delivered with the project, **2026-09-30**.

Master guide §11.4: *"Write Method and Experimental Setup while you build them — they are far more
accurate written from a running system than reconstructed from memory."* That is the whole point of
this file.

---

## Rules for this file

1. **Never write a number here that was not measured.** Empty is correct. `TBD` is correct.
   A plausible-looking placeholder that survives into the paper is the worst outcome this file can
   produce.
2. **Every number carries its provenance**: `run_id`, `config_hash`, `model_id`, date measured.
3. **Every external claim carries its source**, verbatim, with the date it was checked.
4. Capture the number **the day it lands**, not at the end of the week.
5. If something was cut, say so here. A limitation you disclose is a limitation; one a reviewer
   finds is a flaw.

---

## 1. The claim

**Problem** (guide §1.1): LLMs are the default way to build KGs from unstructured text because
manual curation does not scale. A 2026 measurement study found LLM-based KG pipelines hallucinate at
≈30% — roughly one in three "facts" may be fabricated. Disqualifying for clinical, legal or
scientific use. Two 2026 papers each attack part of the problem, but **both resolve a failing triple
by throwing it away.**

**The gap:** discarding costs recall. A triple can fail verification because it was genuinely
fabricated, *or* merely because the extractor phrased it badly. **Nobody separates those two cases.**

**The insight** (guide §1.2): *A failed verification is a signal, not a verdict.* It tells you why
the triple failed — wrong entity type, relation out of domain, no support in the source span. That
reason is an actionable instruction you can feed back to the extractor.

**One-sentence version for the abstract:** VeriKG turns one-shot filtering into a closed loop —
extract, detect, verify, **re-extract with the failure reason**, re-verify — up to a budget,
discarding or escalating only when the loop genuinely fails.

**Headline metric is recall.** Recovering triples prior work throws away is the whole point.

---

## 2. Citations — ALL UNVERIFIED AS OF 2026-08-19

⚠️ **Do not cite any of these until someone has the PDF in hand.** The master guide's own §0 warning
says to re-verify recency and publication status before submission, and to treat the ≈30% figure as
**to-be-confirmed**. Task P0.2 (Sakshant) produces `docs/LITERATURE.md`. As of 2026-08-19 that file
**does not exist** — verified by listing `docs/`.

| # | Citation as written in the guide (verbatim) | Role | Status |
|---|---|---|---|
| 1 | *Detecting Hallucinations for LLM-based Knowledge Graph Reasoning*, arXiv **2606.19351** (2026) — the ≈**29.65%** measurement plus detection classifier | **Primary motivation.** The ~30% figure comes from here | ⚠️ UNVERIFIED |
| 2 | *Schema-Aware Planning and Hybrid Knowledge Toolset for Reliable KG Triple Verification* (2026, arXiv preprint) | **Primary method source.** One-shot schema verification | ⚠️ UNVERIFIED |
| 3 | *LLM-Empowered Knowledge Graph Construction: A Survey* (2025) | **Gap framing.** Establishes verification/quality control as the least mature pipeline stage | ⚠️ UNVERIFIED |
| 4 | MultiHal (2025) — multilingual KG-grounded hallucination evaluation | Related work | ⚠️ UNVERIFIED |
| 5 | SHACL specification | Constraint semantics for ADR-005 | Standard, stable |
| 6 | Conformal prediction primer | For ADR-018 | Standard, stable |

**The arXiv ID `2606.19351` needs checking carefully.** Confirm the number, the venue, the
publication status, and above all **the exact hallucination rate**, because §1.1's motivating claim
depends on it. If the ≈30% figure does not survive verification, the paper's opening paragraph must
be rewritten — the guide says so explicitly.

**Also re-check close to submission** (guide, Appendix F): several of these are very recent and some
may still be under review. A 3-4 month-old literature scan can miss a directly relevant new paper.

### Verification log

| Date checked | Citation | Found | By |
|---|---|---|---|
| — | — | Nothing checked yet | — |

---

## 3. Paper outline mapped to where the content lives

From guide §11.2. Fill the right-hand column as things get built.

| Section | Source | Captured? |
|---|---|---|
| Abstract | O1-O5 results | Not yet |
| 1. Introduction | §1.1 problem, the ≈30% figure (**verified**), §1.2 insight | Section 1 above |
| 2. Related work | `docs/LITERATURE.md` — three cited papers | ⚠️ file does not exist |
| 3. Problem formulation | §2.2 definitions, §7.2 grounded-vs-correct distinction | Not yet |
| 4. Method: VeriKG | §4.2 pipeline, ADR-002/005/006/007 | Section 5 below |
| 5. Experimental setup | §3 corpora, §3.4 annotation, §7.1 systems, ADR-008 matching | Section 6 below |
| 6. Results | Tables 1-5, Figure 3 | Section 7 below — **all empty** |
| 7. Analysis | Ablation, regression rate, cost-per-recovered-triple, error taxonomy | Not yet |
| 8. Limitations | ADR-007, ADR-017, ADR-003 scale, corpus biases + **our cuts** | Section 8 below |
| 9. Conclusion & future work | §10 Tier 3 | Not yet |
| Artifact appendix | ADR-015/016, data card | `docs/DATA_CARD.md` exists |

---

## 4. Figures — every one generated by `make figures`, never hand-edited

Guide §11.3. **Reduced set** for the 6-week plan; the cut ones are struck through.

| # | Figure | Status |
|---|---|---|
| 1 | System architecture (from §4.2) | Not built |
| 2 | Precision/recall for the retained systems | Not built |
| 3 | **Retry-efficiency curve**: marginal ΔP/ΔR and cost vs `k`, inflection annotated | Not built — ***this is the figure the paper is remembered for*** |
| 4 | ~~Detector reliability diagram~~ | Cut — no fine-tuned detector |
| 5 | Failure-reason distribution, before vs after retry | Not built |
| 6 | Cost per recovered triple vs `k` | Not built |
| 7 | ~~Cross-domain comparison~~ | Cut — biomedical only |

---

## 5. Method content (write this while building, Weeks 2-3)

Slots to fill from the running system. Empty until the code exists.

### Extraction (FR-2)
- Prompt file and content hash: `TBD`
- Model and exact version string: `TBD` — decision D-01
- JSON output mode (forced vs repair): `TBD` — decision D-06
- Span grounding: every triple carries `span_start`, `span_end`, verbatim `span_text`; triples
  without a resolvable span are **rejected at parse time and counted as extraction failures, not
  silently dropped** (ADR-002). *This is a defensible design choice — say so in the paper.*
- Fuzzy re-anchoring floor: `TBD` — decision D-05

### Retry loop (FR-6, ADR-006) — the contribution
- Retry budget `k`: `TBD` — decision D-09
- Four termination conditions: pass · budget exhausted · no-change · oscillation
  - "no-change" definition: `TBD` — decision D-10
  - "oscillation" definition: `TBD` — decision D-11
- How much the retry prompt tells the model: `TBD` — **decision D-08, this one shapes the result**
- On termination without pass — discard or escalate: `TBD` — decision D-12
- **The controller never sees ground truth** (FR-6.5, ADR-007). Worth a sentence in Method; it is
  the thing that makes the loop honest rather than an oracle.
- Reason codes, frozen 2026-08-2X: `TBD` — max 8, one prompt file per code

### Reproducibility (ADR-009, ADR-010)
- Temperature 0 on every call
- Content-addressed cache: `sha256(model_id + prompt_text + params)`; exact params in the key: `TBD` — decision D-03
- **The cache is a first-class artifact**, archived with the run bundle, so numbers stay reproducible
  even if the model is retired. Say this — it is the honest answer to "how is a free-tier result
  reproducible in 2028?"

---

## 6. Experimental setup

### Systems compared (reduced from guide §7.1)

| System | What it is | Status |
|---|---|---|
| `B0` | Naive one-shot — no detection, no verification, no retry | Retained. The ~30% claim rests on it |
| `A4-random` | **Untargeted resampling at matched budget** | Retained. **The control that proves targeting works** |
| VeriKG (full) | The closed loop | Retained |
| ~~`B1`, `B2`, `B3`~~ | Other baselines | Cut for time |
| ~~`A0`-`A3`~~ | Full ablation ladder | Cut for time |

**`A4-random` is not optional.** Without it, "retry improves recall" could just mean "more calls
improve recall". It is the difference between a claim and a contribution.

### Matching (ADR-008)
Three matchers, all three reported for the headline table: `exact`, `alias` (primary),
`embed`. **Every number in every table names its matcher.**

### Test-set discipline (§7.5)
Tuning happens on `dev` only. `test` is touched once. Record the date `test` was first read.
- Date `test` first touched: `TBD`

### Corpus
- Domain: biomedical only (Wikidata cross-domain study **cut** — ADR-017 says it goes first)
- Gold set size actually achieved: `TBD`
- κ actually achieved: `TBD` — **report the real number, not the 0.7 target**

---

## 7. Results — EMPTY UNTIL MEASURED

Every row below stays blank until a real run fills it. Do not estimate.

### Table 1 — Headline comparison

| System | Precision | Recall | F1 | Matcher | `run_id` | `config_hash` | Date |
|---|---|---|---|---|---|---|---|
| `B0` | — | — | — | — | — | — | — |
| `A4-random` | — | — | — | — | — | — | — |
| VeriKG | — | — | — | — | — | — | — |

### Objective results

| ID | Objective | Threshold | Measured | Met? |
|---|---|---|---|---|
| O1 | Reproduce naive baseline hallucination rate | Within ±5 pp of published ≈30%, or a documented explanation | — | — |
| O2 | Reduce hallucination rate vs baseline | Paired bootstrap, 95% CI excludes 0 | — | — |
| O3 | Beat detect-and-discard and verify-and-discard on **recall** at matched precision | Recall gain >= 3 pp | — | — |
| O4 | Precision/recall trade-off analysis | Retry-efficiency curve, inflection identified | — | — |
| O5 | Retry-budget recommendation | "k = N" with cost-per-recovered-triple | — | — |

### Cost (reported in tokens — see the deviation in section 8)

| Run | `input_tokens` | `output_tokens` | `n_calls` | `shadow_usd` | List price used |
|---|---|---|---|---|---|
| — | — | — | — | — | — |

### Retry regression rate
Triples correct **before** retry that became incorrect **after** (ADR-006). If regressions exceed
recoveries for a reason code, that code's budget should be zero — **and that is a finding, not a
failure.** Report it either way.

| Reason code | Recovered | Regressed | Net |
|---|---|---|---|
| — | — | — | — |

---

## 8. Limitations and deviations — DISCLOSE ALL OF THESE

A limitation you state is a limitation. One a reviewer finds is a flaw.

### Deviations from the master guide that must appear in the paper

| # | Guide says | What actually happened | How to state it |
|---|---|---|---|
| 1 | Cost reported in USD (O5, base paper) | **Rs 0 budget, free tiers only.** Every rupee figure would be 0 | Report **tokens** as the real unit with a **shadow price** at pinned list rates. Argue it as rigour: token counts are more reproducible than money, because prices change every few months and token counts do not. A reader in 2028 can check tokens, not a 2026 invoice |
| 2 | NFR-1: 500 passages/hour | Unreachable on free tiers; runs span days | State the real throughput. Note that resumability (NFR-3) became load-bearing as a result |
| 3 | ADR-004: optional 8 GB GPU, fine-tuned encoder primary | 6 GB VRAM available; **fine-tuned detector cut entirely** | Zero-shot NLI detector only. State it as a limitation on detector quality, and that the headline claim is therefore measured against a weaker detector than the design intends |
| 4 | 26-week plan, gold set >=1,500 adjudicated, κ >= 0.7 | **6-week compression.** Gold set smaller | Report the actual set size and actual κ. Do not claim the target |
| 5 | Two domains (ADR-017) | Biomedical only | Already anticipated by ADR-017 and §1.6 Rung 3 |

### Limitations from the design itself
- **ADR-007**: the loop never sees ground truth — correct, but it means the retry prompt cannot be
  informed by the true answer, only by the failure reason.
- **ADR-003**: JSONL + NetworkX in memory. Not a scale claim.
- Corpus biases: `TBD` once the corpus is known.
- Single extraction model, single version. Generalisation across models is untested.

---

## 9. Decisions the paper will have to justify

Pulled from `docs/DECISIONS.md`. Fill in the answer and the reason when each is decided — the
*reason* is what the paper needs, not just the choice.

| ID | Question | Decided? | Chosen | Reason to state in the paper |
|---|---|---|---|---|
| D-01 | Which LLM, exact version | No | — | — |
| D-02 | What "cost" means at Rs 0 | No | — | Tokens plus shadow price — see deviation 1 |
| D-03 | Cache key contents | No | — | Reproducibility argument |
| D-06 | Forced JSON vs repair step | No | — | Affects the >=95% parse-rate acceptance |
| D-08 | How much the retry prompt tells the model | No | — | **The core methodological choice of the contribution** |
| D-09 | Retry budget `k`, per-reason or global | No | — | Directly answers O5 |
| D-10 | What "the retry changed nothing" means | No | — | Termination correctness |
| D-11 | What "seen this state before" means | No | — | Termination correctness |
| D-12 | Discard or escalate at budget exhaustion | No | — | Human-workload framing |

---

## 10. Running capture log

Append here as things happen. Newest at the bottom. One line each.

- **2026-08-19** — File created. No code, no corpus, no measurements. Repo at one commit `ae423b6`.
  `docs/LITERATURE.md` does not exist, so **zero citations are verified**.
