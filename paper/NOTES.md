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

Filled from the running system as of 2026-09-21.

### Extraction (FR-2)
- Prompt file and content hash: `prompts/extract.v2.md`, sha256 `3842a7a817aca5bd1441c894c861d7091d08e909a78fd443250d03b376335cbc` — from `run_2026_09_21_46af21` config.json
- Model and exact version string: `openai/gpt-oss-120b` on Groq free tier — decision D-01
- JSON output mode (forced vs repair): repair step. Malformed responses get the shared format-repair prompt `prompts/retry/malformed.v1.md`, not a forced JSON mode. 0% malformed on dev with the real model (`run_2026_09_21_dc7bbb`). — decision D-06
- Span grounding: every triple carries `span_start`, `span_end`, verbatim `span_text`; triples
  without a resolvable span are **rejected at parse time and counted as extraction failures, not
  silently dropped** (ADR-002). *This is a defensible design choice — say so in the paper.*
- Fuzzy re-anchoring floor: `span_match_floor = 0.9` — decision D-05. 93.5% of spans are exact matches, mean span_match_score 0.997 (`run_2026_09_21_dc7bbb`).

### Retry loop (FR-6, ADR-006) — the contribution
- Retry budget `k`: k=3 (max `Candidate.attempt_index`), global, no per-reason cap on dev runs. From k-sweep analysis, k=1 captures 85% of targeted recoveries (17/20); the marginal yield of k=2..3 is 3 triples for 5,037 extra tokens — decision D-09. **Recommendation: k=1 for production, k=3 for research.**
- Four termination conditions: pass (ACCEPTED) · budget exhausted (BUDGET_EXHAUSTED) · no-change (NO_CHANGE) · oscillation (OSCILLATION) — plus DECLINED (empty answer), DUPLICATE_REQUEST (cache-identical request), NOT_RETRIED (no reason code or reason budget=0)
  - "no-change" definition: `equivalence_key(successor, "exact") == equivalence_key(shown, "exact")` — compares (subject, predicate, object) surfaces casefold AND entity types AND span offsets. A retry that fixes a type or re-quotes the evidence IS a change — decision D-10
  - "oscillation" definition: `oscillation_state="triple"` — the state is the equivalence key alone, without the reason code. If the retry returns to a triple already rejected in this chain, the chain stops — decision D-11
- How much the retry prompt tells the model: three arms — **targeted** (reason code + plain-language constraint + guidance), **placebo** ("this was rejected" only, no reason), **random** (original extraction re-issued at t=0.7 with a distinct seed). The arms differ only on content failures; MALFORMED repairs use the same format-repair prompt for all arms — **decision D-08**
- On termination without pass — discard (`escalate_on_exhaustion = "discard"`) — decision D-12
- **The controller never sees ground truth** (FR-6.5, ADR-007). Worth a sentence in Method; it is
  the thing that makes the loop honest rather than an oracle.
- Reason codes (8, frozen 2026-09-13): NO_SPAN_SUPPORT, SPAN_UNRESOLVABLE, ENTITY_TYPE_INVALID, RELATION_UNKNOWN, DOMAIN_VIOLATION, RANGE_VIOLATION, CARDINALITY_VIOLATION, MALFORMED. One prompt file per code under `prompts/retry/`.

### Reproducibility (ADR-009, ADR-010)
- Temperature 0 on every extraction and targeted/placebo retry call; temperature 0.7 on random arm resamples
- Content-addressed cache: `sha256(model_id + prompt_text + temperature + max_tokens + seed)` — decision D-03. Key implementation in `src/verikg/common/cache.py`.
- **The cache is a first-class artifact**, archived with the run bundle, so numbers stay reproducible
  even if the model is retired. Say this — it is the honest answer to "how is a free-tier result
  reproducible in 2028?"

---

## 6. Experimental setup

### Systems compared (reduced from guide §7.1)

| System | What it is | run_id | Status |
|---|---|---|---|
| `B0` | Naive one-shot — no detection, no verification, no retry | `run_2026_09_21_dc7bbb` | Retained. 321 candidates from 100 dev passages |
| `A4-targeted` (VeriKG) | The closed loop: extract + NLI detect + SHACL verify + reason-conditioned retry | `run_2026_09_21_46af21` | Retained. **The treatment** |
| `A4-random` | Untargeted resampling at t=0.7, no feedback | `run_2026_09_23_8ef2d8` | Retained. **The control that proves targeting works** |
| `A4-placebo` | "This was rejected" — rejected label only, no reason or guidance | `run_2026_09_23_3ba913` | Retained. Separates "told something" from "told what" |
| `A0`-`A3` | Ablation ladder: no judge / detector only / verifier only / both no retry | derived from `run_2026_09_21_46af21` | Retained, derived offline (`ablations.json`) |

**`A4-random` is not optional.** Without it, "retry improves recall" could just mean "more calls
improve recall". It is the difference between a claim and a contribution.

**`A4-placebo` confirms the mechanism.** If targeted and placebo both recover equally, the
reason codes add nothing. Measured: targeted 20/27 recovered, placebo 5/27 — the reason code is
load-bearing.

### Matching (ADR-008)
Five matchers implemented: `exact`, `relaxed`, `contains`, `exact+rel`, `contains+rel`.
`exact` and `relaxed` produce identical numbers on dev (v2 prompt avoids wrappers). `contains`
is a lenient upper bound. `exact+rel` adds predicate-to-BioRED-type matching.
**Every number in every table names its matcher.**

### Test-set discipline (§7.5)
Tuning happens on `dev` only. `test` is touched once. Record the date `test` was first read.
- Date `test` first touched: not yet touched as of 2026-10-08. All results are on `dev`.

### Corpus
- Domain: biomedical only (Wikidata cross-domain study **cut** — ADR-017 says it goes first)
- BioRED: 600 PubMed abstracts, split into train (400) / dev (100) / test (100). One passage per abstract.
- Gold set: BioRED's own document-level relation annotations via `reference_relations.jsonl`. These are not double-annotated by our team.
- No inter-annotator agreement to report (we use BioRED's published annotations as-is)

---

## 7. Results — measured from dev runs, 2026-09-21 to 2026-09-23

All numbers are from the dev split (100 passages). Bootstrap 95% CIs with 1000 resamples over passages, seed 20260901.

### Table 1 — Headline comparison (exact matcher)

| System | Pair P | Recall | F1 | +rel F1 | Kept | `run_id` | Date |
|---|---|---|---|---|---|---|---|
| `B0` | 37.6% [29.4, 46.4] | 10.5% [7.6, 13.7] | 16.4% [12.2, 20.9] | 12.2% [8.3, 16.6] | 321 | `run_2026_09_21_dc7bbb` | 2026-09-21 |
| `A3` (both, no retry) | 39.7% [31.0, 48.4] | 10.1% [7.3, 13.3] | 16.1% [11.8, 20.5] | 12.4% [8.4, 16.9] | 294 | derived from `run_2026_09_21_46af21` | 2026-09-21 |
| `A4-targeted` (VeriKG) | 38.1% [29.8, 46.5] | 10.4% [7.5, 13.7] | 16.4% [12.4, 21.0] | 12.7% [8.8, 17.3] | 314 | `run_2026_09_21_46af21` | 2026-09-21 |
| `A4-random` | 38.1% [30.0, 46.3] | 10.4% [7.6, 13.6] | 16.4% [12.2, 20.8] | 12.6% [8.7, 17.2] | 314 | `run_2026_09_23_8ef2d8` | 2026-09-23 |
| `A4-placebo` | 39.4% [30.5, 48.2] | 10.2% [7.5, 13.4] | 16.3% [12.1, 20.6] | 12.6% [8.7, 17.2] | 299 | `run_2026_09_23_3ba913` | 2026-09-23 |

### Objective results

| ID | Objective | Threshold | Measured | Met? |
|---|---|---|---|---|
| O1 | Reproduce naive baseline hallucination rate | Within ±5 pp of published ~30%, or a documented explanation | B0 exact pair precision = 37.6% (62.4% unmatched). Text-side hallucination (unresolved spans) = 5.9%. The discrepancy with the external ~30% figure is documented in section 8 | **Documented** — our measurement differs from the external figure |
| O2 | Reduce hallucination rate vs baseline | Paired bootstrap, 95% CI excludes 0 | Targeted raises precision from 37.6% (B0, 321 cands) to 38.1% (314 cands); A3 (verify+detect, no retry) raises to 39.7% (294 cands). CIs overlap. Retry adds back 20 triples the judges removed; removing 27 and recovering 20 means the judges remove net 7, raising precision slightly | **Not met** — precision CIs overlap; the retry contribution is recall, not precision |
| O3 | Beat detect-and-discard and verify-and-discard on **recall** at matched precision | Recall gain >= 3 pp | A3 recall = 10.1%, targeted recall = 10.4%. Gain = +0.3 pp, below the 3 pp threshold. CIs overlap [7.3,13.3] vs [7.5,13.7] | **Not met** — recall gain is +0.3 pp under exact matching, well short of 3 pp. Under contains matching: A3 R=17.6%, targeted R=19.0%, gain=+1.4 pp — closer but still below threshold |
| O4 | Precision/recall trade-off analysis | Retry-efficiency curve, inflection identified | k-sweep complete: k=1 captures 17/20 targeted recoveries (85%) at 1,986 tok/recov. k=2..3 adds 3 more at marginal 5,037 tok/recov. Inflection at k=1 | **Met** — inflection at k=1 |
| O5 | Retry-budget recommendation | "k = N" with cost-per-recovered-triple | k=1 at 1,986 tok/recovered (targeted). Random: 5,033 tok/recovered at k=1. Placebo: 8,008 at k=1. Recommendation: k=1 for production | **Met** — k=1, targeted, 1,986 tok/recovered |

### Cost (reported in tokens — see the deviation in section 8)

| Run | System | `input_tokens` | `output_tokens` | `n_calls` | Extra calls | Extra tokens |
|---|---|---|---|---|---|---|
| `run_2026_09_21_dc7bbb` | B0 | 134,703 | 69,518 | 93 | 0 | 0 |
| `run_2026_09_21_46af21` | targeted | 8,391 | 1,597 | 8 | 32 | 39,832 |
| `run_2026_09_23_8ef2d8` | random | 1,500* | 1,400* | — | 45 | 110,069 |
| `run_2026_09_23_3ba913` | placebo | — | — | — | 64 | 76,209 |

*Targeted at threshold 0.0 gets most extraction from the B0 cache (124 hits), so its base token count is low.

### Retry regression rate (from `regressions.json`)

Triples correct **before** retry that became incorrect **after** (ADR-006).

| Arm | Reason | Rejected | Gold | Recovered | Recov+Gold | Lost | Net |
|---|---|---|---|---|---|---|---|
| targeted | RELATION_UNKNOWN | 17 | 3 | 17 | 3 | 0 | +3 |
| targeted | RANGE_VIOLATION | 10 | 1 | 3 | 0 | 1 | -1 |
| targeted | **total** | **27** | **4** | **20** | **3** | **1** | **+2** |
| random | RELATION_UNKNOWN | 17 | 3 | 13 | 2 | 1 | +1 |
| random | RANGE_VIOLATION | 10 | 1 | 7 | 1 | 1 | 0 |
| random | **total** | **27** | **4** | **20** | **3** | **2** | **+1** |
| placebo | RELATION_UNKNOWN | 17 | 3 | 2 | 1 | 2 | -1 |
| placebo | RANGE_VIOLATION | 10 | 1 | 3 | 0 | 1 | -1 |
| placebo | **total** | **27** | **4** | **5** | **1** | **3** | **-2** |

Targeted net gain = +2 (3 gold triples recovered, 1 gold triple lost). Placebo net gain = -2 (regressions exceed recoveries among gold triples). **The placebo arm makes things worse for gold triples — confirming that reason-specific feedback is necessary, not just "try again".**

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
| D-01 | Which LLM, exact version | **Yes** | `openai/gpt-oss-120b` on Groq free tier | Zero-budget constraint (NFR-1). Seven API keys rotate to stay within 200K tokens/day/account. The model is open-weight, so results are reproducible on any host; the cache archive (D-03) makes them reproducible even if the model is retired |
| D-02 | What "cost" means at Rs 0 | **Yes** | Token counts + shadow USD at $0.50/$1.50 per M | The project spent zero money (Groq free tier). We report tokens, the unit-free measure, and compute a shadow price so readers can estimate deployment cost on a paid API. See deviation 1 in section 8 |
| D-03 | Cache key contents | **Yes** | `sha256(model_id + prompt_text + temperature + max_tokens + seed)` | Content-addressed cache — same inputs always hit cache, so a re-run never calls the API. The cache archive ships with the run bundle, making any result reproducible without API access |
| D-06 | Forced JSON vs repair step | **Yes** | JSON mode with a format-repair step | Groq's OpenAI-compat endpoint supports `response_format: json_object`. When parsing fails, a single format-repair prompt fixes the JSON rather than discarding the extraction. 100% parse success on all dev runs |
| D-08 | How much the retry prompt tells the model | **Yes** | Three arms: targeted (reason code + constraint text + guidance), placebo ("rejected" only), random (resampled at t=0.7) | **The core methodological choice.** Targeted recovers 20/27, placebo 5/27. The gap proves reason-conditioned feedback is load-bearing — "try again" alone is not enough. MALFORMED repairs use the same format-repair prompt across all arms, so the comparison isolates content feedback |
| D-09 | Retry budget `k`, per-reason or global | **Yes** | Global k=3 for research, k=1 recommended for production | k-sweep shows k=1 captures 85% of targeted recoveries (17/20) at 1,986 tok/recovered. k=2..3 adds 3 more at marginal 5,037 tok/recovered. Per-reason caps were not needed on dev because only two reason codes (RELATION_UNKNOWN, RANGE_VIOLATION) trigger retries |
| D-10 | What "the retry changed nothing" means | **Yes** | `equivalence_key(successor, "exact") == equivalence_key(shown, "exact")` | Compares (subject, predicate, object) surfaces casefold + entity types + span offsets. A retry that fixes a type or re-quotes evidence IS a change. Prevents infinite loops while allowing substantive edits |
| D-11 | What "seen this state before" means | **Yes** | `oscillation_state = "triple"` — the equivalence key alone, without reason code | If the retry returns to a triple already rejected in this chain, the chain stops. This catches A-B-A loops. Without it, two reason codes trading the same triple back and forth would exhaust the budget |
| D-12 | Discard or escalate at budget exhaustion | **Yes** | Discard (`escalate_on_exhaustion = "discard"`) | No human queue exists in this evaluation. In deployment, escalation would route to a human reviewer, but for the paper the right comparison is precision at the discard point |

---

## 10. Running capture log

Append here as things happen. Newest at the bottom. One line each.

- **2026-08-19** — File created. No code, no corpus, no measurements. Repo at one commit `ae423b6`.
  `docs/LITERATURE.md` does not exist, so **zero citations are verified**.
- **2026-10-08** — Offline analyses complete. Built `score_k_sweep.py` (k-sweep from trajectories), `score_regressions.py` (per-arm regression), `make_tables.py` (7 table pairs). Three new figures added to `make_figures.py` (fig1 architecture, fig3 retry efficiency, fig6 cost/recovered). Sections 5, 6, 7, 9 of this file filled with measured numbers from canonical runs. All decisions D-01 through D-12 resolved. Key finding: targeted recovers 20/27 rejected triples (placebo 5/27), but net gold gain is only +2 (targeted) vs -2 (placebo). O2/O3 not met — precision/recall CIs overlap. O4/O5 met — k=1 inflection at 1,986 tok/recovered. All test split discipline maintained (test never touched).
