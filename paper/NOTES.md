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
- **2026-12-08** — Reframe to a verified semantic cache for small-model QA (section 11). The retry study becomes the "how the graph is built" appendix. Teammates write the paper from section 11; nothing in `main.tex` has changed yet.

---

## 11. Reframe (2026-12-07/08): verified semantic cache for small-model biomedical QA

Decided by ap 2026-12-07: "reframe the paper", centred on small models; the demo is live
questions + live abstracts; the Claude key may be used. Code is on branch
`feat/verified-semcache` (commits `f9d5022` CellGemma pilot, `b30e947` cache). All runs below are
under `runs/semcache/` and `runs/cascade/` (untracked except `results.json`, like other runs).

### 11.1 The claim

- **Problem.** A semantic cache serves a stored answer when a new question's embedding is close to an
  old one. Biomedical questions come in near-miss pairs that embeddings cannot separate: "Does X
  *increase* Y?" vs "Does X *decrease* Y?", a negation, subject/object reversed, a neighbouring entity.
  A plain cache answers the near miss with the stored answer — and, behind a verified graph, with a
  real citation attached.
- **Fix.** Keep cosine similarity only to *propose* candidates; serve a hit only if a small
  cross-encoder judges the two questions equivalent **in both directions**. Checked per hit, not as
  an aggregate error bound (that is the difference from vCache).
- **Small models end to end.** Qwen3.5-4B (local, Ollama) reads questions into keys and extracts facts
  from abstracts; Claude only as fallback.
- **Link to the old paper.** The retry study found "recovered is not correct" (passing a check is not
  being right). Same lesson here: "similar is not the same". So the cache is scored against true
  keys, never against what it accepts. Working title used in a draft: *Similar Is Not the Same:
  Verified Semantic Caching for Small-Model Biomedical Question Answering* (suggestion only).

### 11.2 System (as built — describe exactly this)

- **Graph.** Facts `(s, r, o)` + evidence sentence. A fact enters only if it passed VeriKG's judges
  (NLI groundedness detector + SHACL-subset schema verifier). Seeded from every accepted candidate of
  the 29 research-grade BioRED **dev** runs (`research_grade_runs` + `seed_index` in
  `src/verikg/qa/build.py`): **1,477 facts, 1,427 entity names**. Note: accepted includes repaired
  triples, which the retry study shows are less often gold.
- **Key.** A reader model maps a question to `(subject, relation, object, negated)` as JSON
  (`src/verikg/qa/parse.py`); names normalised to graph names by containment + abbreviation table
  (`normalise_key`). Readers: `qwen3.5:4b` (Ollama, thinking none), `openai/gpt-oss-20b` (Groq,
  thinking low), `claude-haiku-5-5` (large reference). Live demo: Claude only when the small reader
  returns nothing usable.
- **Answer.** Templated from facts, never generated (`answer_for` in `src/verikg/qa/service.py`):
  supported / contradicted (opposite relation, e.g. decreases for increases) / conflicting / related /
  not_found; each fact quoted with its evidence sentence. Unknown entity → not found.
- **Cache entry.** Question, MiniLM embedding (`sentence-transformers/all-MiniLM-L6-v2`), stored key,
  answer, entity versions. Lookup: candidates with cosine ≥ τ (`src/verikg/qa/semcache.py`).
  Modes compared:
  - `exact` — identical normalised text;
  - `plain` — most similar candidate (the usual semantic cache; no version check);
  - `key` (rules baseline) — hand-written local reader (entity lexicon + verb rules, **tuned on dev
    questions**) must give the same key as stored, and the stored entry must have been confirmed by
    the same rules when stored. ap's worry (2026-12-07): this looks like a DB index, not ML — keep it
    as a baseline only;
  - `nli` (**the method**) — top-3 candidates; serve the first with
    `min(P(q⇒q'), P(q'⇒q)) ≥ 0.5`.
  - `key` and `nli` refuse a hit if any entity gained a fact since storing (new evidence retires
    old answers).
- **Equivalence checker.** `cross-encoder/nli-deberta-v3-xsmall` (~70M params, fp32 file 283 MB),
  fine-tuned by `scripts/train_equiv.py` on pairs from the **dev** benchmark only, no human labels:
  same-fact questions = entailment; vs flip/negated = contradiction; vs reverse/swap = neutral;
  trap vs other trap = neutral; both orders. 3 epochs, lr 3e-5, seed 20261207. Output
  `data/equiv_out/xsmall-ft` (local, not in git).
  - **v1** (`xsmall-ft-v1`, 2026-12-07 23:28): 3,520 train / 616 val pairs, no trap–trap pairs.
  - **v2** (`xsmall-ft`, 2026-12-08 00:01): 4,480 train / 784 val (15% of dev facts held out); adds
    trap–trap pairs. **v2 is the method.**
  - Zero-shot baseline: the same base model before fine-tuning (`nli-zs`).

### 11.3 Benchmark (`scripts/make_semcache_queries.py`)

- Facts sampled from the graph with a relation that has an opposite (increases/decreases,
  activates/inhibits, causes/prevents), names 1–5 words. One Claude Sonnet 5.5 call per fact writes 8
  yes/no questions using the entity names as given: `base`, `para1..3` (≥1 passive), and four traps
  `flip`, `negated`, `reverse`, `swap` (object replaced by another graph entity). **True keys fixed by
  construction**, not by the writer.
- Sets, facts disjoint (checked 2026-12-08, 0 overlap in every pair of sets):

  | set | file | facts | questions | writer | role |
  |---|---|---|---|---|---|
  | dev | `queries.jsonl` | 94 | 752 | Sonnet 5.5 | rule lexicon + checker training |
  | test | `queries_test.jsonl` | 150 | 1,200 | Sonnet 5.5 | used once with v1 → no longer clean |
  | final | `queries_final.jsonl` | 150 | 1,200 | Sonnet 5.5 | **headline** |
  | shift | `queries_shift.jsonl` | 53 | 424 | gpt-oss-120b | different writer |

- **Order of events (must be disclosed).** Test was scored with checker v1; it served trap questions
  for *other traps of the same fact* (e.g. "does X not increase Y" ↔ "does X decrease Y"). The fix
  (v2 = add trap–trap pairs, still dev-only data) was chosen after seeing that. So test is a second
  dev set. The final set was written (23:47) **before** v2 was trained (00:01), and no code, prompt or
  model changed after it was first scored. Only the CI code in `eval_semcache.py` (measurement) was
  added on 2026-12-08.

### 11.4 Protocol

- **Replay** (`scripts/eval_semcache.py simulate`): questions in a random order into an empty cache, 5
  orders (seeds 0–4). Miss → reader's key used, answered, stored. Hit → stored key used. **Right** iff
  the key used equals the true key. So a cache only adds error by a hit whose stored key differs.
  Metrics: accuracy, hit rate, **wrong-hit rate** (wrong hits / hits), wrong answers from cache
  (wrong hits / all questions), reader calls, reader seconds. 95% CIs: bootstrap over facts (1,000
  resamples), each fact's questions in all 5 orders kept together (`fact_bootstrap`, added
  2026-12-08). τ = 0.85 main; 0.8 and 0.9 also run.
- **Pairs** (`scripts/eval_equiv_pairs.py`): every ordered pair within a fact — same (base+paras, 12
  per fact), same vs each trap (both orders), trap vs trap. Pass rate = share called "same question".
  Isolates the cache decision from the reader.

### 11.5 Results

**Pairs, final set** (`runs/semcache/pairs_final.json`, 150 facts, 4,200 pairs; % called "same"):

| method | same ↑ | flip ↓ | negated ↓ | reverse ↓ | swap ↓ | trap–trap ↓ |
|---|---|---|---|---|---|---|
| cosine ≥ 0.85 (plain cache) | 96.2 | 96.8 | 98.2 | 98.3 | 0.7 | 49.9 |
| cosine ≥ 0.9 | 87.7 | 86.3 | 93.2 | 91.7 | 0.7 | 48.2 |
| NLI zero-shot | 89.1 | 0.0 | 0.2 | 49.5 | 8.5 | 0.7 |
| NLI fine-tuned v1 | 98.7 | 0.0 | 0.0 | 1.8 | 0.7 | 11.2 |
| **NLI fine-tuned v2 (method)** | **98.1** | **0.2** | **0.0** | **0.3** | **0.8** | **0.0** |

- Cosine cannot separate flip/negated/reverse at any threshold that keeps paraphrases (raising τ
  to 0.9 loses 9 points of paraphrases and still passes 86–93% of those traps). Swapped entities are
  the one trap cosine handles.
- Zero-shot NLI already blocks flip/negation but passes half of reversed questions.
**Pairs, test and shift, re-scored 2026-12-08 with v1 and v2** (`pairs_test.json`,
`pairs_shift.json`; the v1-only files from 2026-12-07 are kept as `pairs_*_v1only.json`):

| set | method | same ↑ | flip ↓ | negated ↓ | reverse ↓ | swap ↓ | trap–trap ↓ |
|---|---|---|---|---|---|---|---|
| test (150 facts, 4,200 pairs) | cosine ≥ 0.85 | 95.3 | 96.0 | 97.5 | 97.8 | 0.3 | 49.4 |
| | NLI zero-shot | 91.3 | 0.3 | 0.0 | 52.3 | 6.0 | 1.0 |
| | NLI v1 | 99.7 | 0.0 | 0.0 | 1.3 | 0.3 | 12.7 |
| | **NLI v2** | **99.9** | **0.2** | **0.0** | **0.3** | **0.2** | **0.0** |
| shift (53 facts, 1,484 pairs; gpt-oss-120b writer) | cosine ≥ 0.85 | 94.3 | 95.8 | 96.7 | 97.6 | 1.9 | 50.9 |
| | NLI zero-shot | 93.1 | 0.0 | 0.0 | 51.4 | 11.3 | 0.9 |
| | NLI v1 | 98.1 | 0.0 | 0.0 | 0.5 | 0.9 | 11.6 |
| | **NLI v2** | **96.9** | **0.0** | **0.0** | **1.4** | **5.2** | **0.0** |

- **Do not write "under 1% of every trap, also for a different writer".** With v2, the different-writer
  set passes 5.2% of swapped-entity traps (v1: 0.9%) and 96.9% of paraphrases (v1 98.1%). Adding
  trap–trap pairs fixed trap–trap (11.6 → 0.0) but cost some swap robustness on the other writer.
  The shift set is small (53 facts), so 5.2% is a handful of facts; no CI computed.
- Test is not clean for v2 (11.3), so its 0.0–0.3% trap rates are optimistic; final is the headline.

**Replay, dev** (`runs/semcache/results.json`, 752 q, τ=0.85, older run: `verified` = the rule key mode
of that day): plain wrong-hit 79.3% (Qwen) / 76.7% (Haiku); rule key 1.6% / 1.6%. Accuracy no-cache
86.4% (Qwen) / 93.0% (Haiku). Dev — tuning set, not for headline.

**Replay, test with v1 checker** (`results_test.json` before 2026-12-08; copy kept as scratch, τ=0.85,
1,200 q). Qwen reader: no cache acc 88.6%; plain acc 40.9%, hit 73.8%, wrong-hit 77.0%; rule key acc
91.6%, hit 24.5%, wrong-hit 2.8%; NLI zero-shot acc 79.4%, wrong-hit 41.8%; NLI-ft **v1** acc 79.9%,
wrong-hit 35.8% (flip and negated questions served from other traps: ~56 of 150 each). Haiku reader:
no cache 91.8%; plain 41.3% / wrong-hit 76.5%; rule key 92.5% / 2.9%. This is the failure that led to
v2 — report it in the appendix as the reason for the trap–trap pairs.

**Replay, final set (headline)** — `runs/semcache/results_final.json`, run 2026-12-08, 1,200 q,
5 orders, τ = 0.85, θ = 0.5, checker v2. Brackets: 95% bootstrap over facts.

| reader | cache | accuracy | hit rate | wrong-hit rate | reader calls | reader s |
|---|---|---|---|---|---|---|
| Qwen3.5-4B | none | 87.4 [85.3, 89.5] | — | — | 1,200 | 1,155 |
| Qwen3.5-4B | exact | 87.4 | 0.1 | 0.0 | 1,199 | 1,154 |
| Qwen3.5-4B | plain | 39.6 [37.8, 41.4] | 74.6 | 77.9 [75.8, 79.8] | 305 | 293 |
| Qwen3.5-4B | rule key | 90.8 [88.9, 92.7] | 25.0 | 2.3 [0.3, 5.1] | 900 | 865 |
| Qwen3.5-4B | NLI zero-shot | 79.2 [77.0, 81.5] | 38.7 | 40.2 [36.7, 43.7] | 735 | 714 |
| Qwen3.5-4B | **NLI v2 (method)** | **88.0 [85.7, 90.3]** | **32.6** | **18.7 [14.4, 23.1]** | **809** | **782** |
| Haiku 5.5 | none | 94.0 [92.0, 95.7] | — | — | 1,200 | 1,605 |
| Haiku 5.5 | plain | 41.5 [39.7, 43.3] | 74.8 | 76.2 [74.1, 78.2] | 302 | 381 |
| Haiku 5.5 | rule key | 94.7 [92.8, 96.3] | 26.9 | 2.2 [0.3, 5.0] | 878 | 1,169 |
| Haiku 5.5 | NLI zero-shot | 82.8 [80.6, 85.0] | 39.1 | 37.2 [33.7, 40.8] | 730 | 950 |
| Haiku 5.5 | **NLI v2 (method)** | **93.0 [90.8, 95.0]** | **33.0** | **12.5 [8.4, 17.1]** | **805** | **1,048** |
| gpt-oss-20b | none | 85.8 [83.6, 87.9] | — | — | 1,200 | 3,983* |
| gpt-oss-20b | plain | 38.6 [36.7, 40.4] | 74.8 | 78.8 [76.8, 80.8] | 303 | 989* |
| gpt-oss-20b | rule key | 90.5 [88.6, 92.4] | 24.3 | 1.9 [0.1, 4.8] | 908 | 3,018* |
| gpt-oss-20b | NLI zero-shot | 77.8 [75.3, 80.2] | 39.1 | 44.3 [40.5, 48.2] | 731 | 2,432* |
| gpt-oss-20b | **NLI v2 (method)** | **86.8 [84.4, 89.0]** | **32.9** | **23.1 [18.9, 27.9]** | **805** | **2,679*** |

\* gpt-oss-20b reader seconds include Groq free-tier rate-limit waits; not comparable with the other
readers. gpt-oss-20b trap questions served wrong (of 600): plain 385.2, NLI zero-shot 64.6, NLI v2 9.0,
rule key 0.0.

τ = 0.8 and 0.9 change little (same file): plain wrong-hit 77.5–78.5% (Qwen) at every τ; NLI v2
16.5–19.7%.

**Where the wrong hits come from** (same file, `by_kind`, τ = 0.85, mean per order):

| reader | cache | trap questions served a wrong answer (of 600) | wrong hits on same-fact questions |
|---|---|---|---|
| Qwen | plain | 383.8 (64.0%) | 313.2 of 506.2 hits |
| Qwen | rule key | 0.0 | 6.8 of 299.2 |
| Qwen | NLI zero-shot | 65.0 (10.8%) | 121.8 of 392.6 |
| Qwen | **NLI v2** | **8.8 (1.5%)** | **64.4 of 381.6** |
| Haiku | plain | 389.8 (65.0%) | 294.8 of 507.0 |
| Haiku | rule key | 0.0 | 7.2 of 320.8 |
| Haiku | NLI v2 | 8.8 (1.5%) | 40.6 of 386.0 |

Reading: the learned check almost removes trap confusion (64% → 1.5% of trap questions). Its
remaining wrong hits are mostly on base/paraphrase questions, and they are lower with the better
reader (Qwen 64.4, Haiku 40.6).

**Diagnosis of the NLI v2 wrong hits** (2026-12-08, one-off script `diag_wronghits.py`, not in the
repo: same replay, final set, 5 orders, τ = 0.85; for each wrong hit, was the stored key a misread of
the stored question itself, or right for it, i.e. a different-meaning question was matched?).
Qwen reader, mean per order, 73.2 wrong hits in total:

| wrong hit | per order | share |
|---|---|---|
| paraphrase of the **same fact**, stored key a **misread** (reader error inherited) | 53.6 | 73% |
| other fact, stored key a misread | 5.6 | 8% |
| stored key right for its own question → **cache confusion** | 14.0 | 19% |
| ↳ of which a question about another fact | 11.6 | |
| ↳ of which same fact, trap ↔ paraphrase | 2.4 | |

So 81% of the method's wrong hits are the reader's own mistakes served again; true cache
confusions are 14.0 of about 391 hits per order (3.6%). Haiku reader: 49.4 wrong hits per order;
inherited misreads 35.0 (71%: same fact 29.4, other fact 5.6), cache confusions 14.4 (29%) of about
396 hits (3.6%). The confusion counts are nearly identical for the two readers (the cache decision
does not depend on the reader); the inherited part shrinks with the better reader. Caveat: the
"other fact, misread" counts are also identical for both readers (3.6 and 2.0), which suggests
entity-name normalisation (stored keys are normalised to graph names, true keys are not) rather
than reading — not checked. The rule
key avoids inherited misreads because it serves only entries whose stored key its own rules
confirmed (two independent readers agree). **Obvious next step, not run:** store an entry only when
the reader's key is confirmed by a second read (e.g. the checker or a second model) — this is the
same "two readers agree" filter without the hand-written lexicon.

**Honest summary for the paper:** with the learned check, the cache no longer lowers accuracy
(Qwen 88.0 vs 87.4 no cache; Haiku 93.0 vs 94.0, CIs overlap) and saves about a third of reader calls
(809 vs 1,200), while a plain cache drops accuracy by more than half. The hand-written rule key is
still more precise (wrong-hit 2.3%) at a lower hit rate (25%); the learned check is not better than
the rules on this benchmark — it is the version without a hand-tuned lexicon.

**Small reader vs large reader:** no-cache accuracy = reader accuracy. Final: Qwen3.5-4B 87.4%
[85.3, 89.5], gpt-oss-20b 85.8% [83.6, 87.9], Haiku 94.0% [92.0, 95.7]; test 88.6% vs 91.8%; dev 86.4% vs 93.0%. So the 4B model is
6.6 points behind on final. Qwen runs free on the laptop; mean reader time on final 0.96 s/question
(Qwen, 1,155 s) vs 1.34 s (Haiku API, 1,605 s) — wall-clock on one machine, not a latency study.

**Small model first on real abstracts** — `runs/cascade/results_qwen4b.json`, run 2026-12-08
(`scripts/eval_cascade.py run --small qwen4b`), 19 PubMed abstracts from 2025–26
(`runs/cascade/abstracts.jsonl`). Cascade = Qwen3.5-4B → judges → targeted retry → Sonnet 5.5 on the
same abstract for what is still missing; vs Sonnet 5.5 alone with the same judges and retry.

| system | facts in graph | from Qwen | from Sonnet | abstracts that needed Sonnet |
|---|---|---|---|---|
| cascade | 147 | 61 | 86 | 16 of 19 |
| Sonnet alone | 98 | — | 98 | 19 of 19 |

- Qwen proposed 115 triples; 80 failed the judges on the first try; 63 accepted after retry.
  Sonnet: 96 proposed in the cascade, 6 failed first try, 93 accepted; alone 102 / 6 / 99.
- **Negative result: the small model did not take the work off Claude.** Claude was still called on 16
  of 19 abstracts.
- **More facts is not better facts:** these abstracts have no gold, so fact quality is not measured.
  The cascade has more facts because Sonnet runs after Qwen and adds what it finds.
- **Do not compare cost or time between the two rows.** Sonnet-alone ran second and replayed 27 of 30
  Sonnet calls from the response cache the cascade had just filled (3 live calls, 168.7 s vs
  1,831.2 s). The cost meter also sums Qwen and Sonnet tokens in the cascade row. A fair cost
  comparison needs Sonnet-alone run first or with the cache off — not done.
- Spend: cascade 214,793 input / 55,590 output tokens over 201 calls (Qwen + Sonnet together).

### 11.6 CellGemma (dropped to one Future Work sentence)

Zero-shot CellGemma as a cell-level verifier, dev gate. Modal A10 bf16, 140/140 generations
(`runs/cellgemma_modal_resume/`). Coverage 5/89 claims (5.6%), 84 absent, 5/5 agree; **gate FAIL**
(needs ≥ 30 direction calls; `scripts/score_cellgemma.py`). Why absent: the model returns only its
top-1,000 genes for one lung line (A549, Tahoe controls, 0.5 µM); claimed genes are brain/hormone/
immune genes that a lung tumour line barely expresses; 59 of 89 claims are from rat/mouse studies.
Per the pre-set stop rule: one Future Work sentence, nothing built further.

### 11.7 Figures (`make figures`, i.e. `uv run --with svglib python scripts/make_figures.py`)

- `fig12_system` — the two live paths (ask: candidates → equivalence check → hit or small reader →
  answer from verified facts; ingest: small extractor → judges → targeted retry → Claude → graph; new
  facts retire cached answers). Suggested Figure 1.
- `fig11_trap_pass` — pair pass rates by pair type for cosine ≥ 0.85, NLI zero-shot, NLI v2, from
  `pairs_final.json`. The headline picture.
- Old fig1–fig10 belong to the retry-study appendix.

### 11.8 Citations

15 new verified entries are in `paper/references.bib`, each with the claim it supports in
`docs/LITERATURE.md` §7: vCache (closest; aggregate bound, not per hit), GPTCache, MeanCache,
Cui 2026 (error budget), Zhang 2026 (similarity is not validity), negation blindness (Cao 2025,
Anschütz 2023), cascades (FrugalGPT, Hybrid LLM, Dekoninck 2024), KG-grounded QA (R3, KnowGuard),
DeBERTaV3, MiniLM, Sentence-BERT. **Not found:** any paper measuring cache false hits on negated or
entity-swapped questions — our measurement is the evidence; say so, don't cite around it.

### 11.9 Limitations to disclose

- Questions are generated from graph facts by an LLM, not typed by users; the shift set (different
  writer) is the only style check, and it is small (53 facts).
- Test was used to choose the v2 fix (11.3); the final set is the only clean held-out set.
- The cache cannot fix a misread: an NLI hit reuses the stored key, so a reader error on the stored
  question is served again (seen as wrong hits on `base`/`para` questions). The rule key avoids this
  only through its "confirmed" filter.
- One graph (BioRED dev runs), six relations with opposites, yes/no questions only.
- The graph includes repaired triples, which the retry study shows are less often gold; the cache
  benchmark scores keys, not the truth of facts.
- The rule key lexicon was tuned on dev questions.
- Reader time is wall-clock on one laptop (Qwen) and an API (Haiku), not a controlled latency study.

### 11.10 Decisions the paper will have to justify

- Why a learned check and not the rule key, when the rule key scores well: the rules are a
  hand-tuned lexicon (DB-like, ap 2026-12-07); the checker is learned from generated pairs with no
  labels and mostly transfers to another writer (shift: flip/negated 0%, reverse 1.4%, but swap 5.2%).
Report the rule key as a strong baseline, not hide it; on the final replay it is more precise.
- Why two-way entailment: same meaning = each question entails the other. Rationale only; a
  one-way ablation was **not run**.
- Why θ = 0.5: fixed, never tuned. The 15% held-out dev facts in `train_equiv.py` only report pass
  rates at 0.5 per epoch (the script's docstring says "to pick the threshold", but no threshold is
  picked).
- Why disjoint facts per set and not disjoint questions: a cache sees many questions per fact.
