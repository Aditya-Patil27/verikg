# Requirements: VeriKG — Aditya Patil's slice

**Defined:** 2026-08-19
**Core Value:** Targeted retry must beat untargeted resampling at matched budget.
**Deadline:** 2026-09-30, hard. Scope reduced accordingly - see `.planning/ROADMAP.md`.

Sourced verbatim from `docs/VERIKG_MASTER_GUIDE.md` §2.4 and §5. Priority tags are the guide's own:
`[M]` mandatory, `[S]` should, `[C]` could. **Only requirements Aditya owns appear here.**

## v1 Requirements

### EXT — Extraction agent (FR-2)

- [ ] **EXT-01** `[M]`: Every emitted triple carries `span_start`, `span_end`, and verbatim `span_text`. A triple without a span is rejected at parse time. (FR-2.1)
- [ ] **EXT-02** `[M]`: Output conforms to the Appendix B JSON schema; malformed output triggers bounded reparse/repair, then a logged hard failure. (FR-2.2)
- [ ] **EXT-03** `[M]`: The naive one-shot configuration (no detection, verification or retry) runs as a first-class baseline `B0`. (FR-2.3)
- [ ] **EXT-04** `[M]`: Prompts are versioned files under `prompts/`, referenced by ID and content hash in every run record. (FR-2.4)
- [~] **EXT-05** `[S]`: ~~Swappable extractor backend behind one interface~~ (FR-2.5, ADR-001). **CUT for the six-week plan** - one pinned model only. Re-add if the project continues past 2026-09-30.
- [ ] **EXT-06** `[M]`: Span validation with fuzzy re-anchoring, and a span match-quality metric. (ADR-002)

**Acceptance (FR-2):** on the 50-passage smoke set, >=95% of LLM responses parse without repair, and
100% of committed triples have spans resolving to real offsets in the stored passage.

### RTY — Retry loop (FR-6) — *the contribution*

- [ ] **RTY-01** `[M]`: The retry prompt cites the **specific** failure reason and the original span. (FR-6.1)
- [ ] **RTY-02** `[M]`: Configurable retry budget `k` (default 3), enforced globally and per-triple. (FR-6.2)
- [ ] **RTY-03** `[M]`: Terminates on any of four conditions — pass, budget exhausted, no-change, oscillation. (FR-6.3)
- [ ] **RTY-04** `[M]`: On termination without pass, either discard or escalate per policy. (FR-6.4)
- [ ] **RTY-05** `[M]`: The retry controller never sees ground truth. (FR-6.5, ADR-007)
- [ ] **RTY-06** `[M]`: Every retry attempt is logged with its prompt, response and resulting verdict. (FR-6.6)
- [ ] **RTY-07** `[S]`: Per-reason retry policies — some failures are worth retrying, some are not. (FR-6.7)
- [ ] **RTY-08** `[M]`: One retry prompt file per failure reason code, `prompts/retry/<code>.v1.md`, max 8 codes. (ADR-006, P4.2)

**Acceptance (FR-6):** with `k=0`, VeriKG output is bit-identical to verify-and-discard. A fuzz test
over 500 passages produces zero runs exceeding `k` attempts.

### INF — Cache and cost meter (ADR-009, ADR-010)

- [ ] **INF-01** `[M]`: Temperature 0 on every extraction and retry call. (ADR-009)
- [ ] **INF-02** `[M]`: Content-addressed response cache keyed on `sha256(model_id + prompt_text + params)`. (ADR-009)
- [ ] **INF-03** `[M]`: Cost meter records `input_tokens`, `output_tokens` and `n_calls` per run. (ADR-010, D-02)
- [ ] **INF-04** `[M]`: Hard per-run budget cap that halts a run rather than overspending. (ADR-010)
- [ ] **INF-05** `[M]`: `results.json` carries the three token counts plus `shadow_usd` and the price used. (D-02)
- [ ] **INF-06** `[M]`: A run survives daily rate limits and resumes without re-spending cached calls. (NFR-3, D-04, D-13)

### EXP — Experiments Aditya owns

- [ ] **EXP-01** `[M]`: `A4-random` control — untargeted resampling at the same budget as targeted retry. (P4.5)
- [ ] **EXP-02** `[M]`: Retry-budget sweep producing the efficiency curve, Figure 3. **Reduced to `k` in {0,1,2,3}** (from {0..5}) to fit the free-tier call budget. (P5.4, objective O4)
- [ ] **EXP-03** `[M]`: Retry-policy tuning on `dev` only — never on `test`. (P4.6, §7.5)

## Inherited constraints (not Aditya's requirements, but they bind his code)

| ID | What it forces on Aditya's modules | Owner |
|---|---|---|
| FR-3.1 | Extractor and retry controller must emit `run_id`, `config_hash`, `prompt_id`, `model_id`, `model_params`, `attempt_index`, timestamps | Sanket |
| FR-3.2 | **Full verdict history across all attempts** must survive — the retry trajectory is the research object. Discarding intermediate attempts destroys the paper's core analysis | Sanket |
| FR-3.3 | All records append-only | Sanket |
| ADR-007 | Strict T-Box / A-Box separation; the loop never sees ground truth | Priyansh |

## v2 Requirements

Deferred, tracked, not in this roadmap.

- **EXT-07**: Self-consistency sampling (n samples, vote). `[C]`, off by default in v1. (FR-2.6)
- **RTY-09**: Conformal / calibrated abstention feeding retry policy. (ADR-018, `[Proposed]`)

## Out of Scope

| Item | Reason |
|---|---|
| Detector implementation and calibration | Prathmesh owns FR-4 |
| Ontology ingest, constraint validator, graph store | Priyansh owns FR-5, FR-7 |
| Corpus, gold annotation, metrics harness, statistics | Sakshant owns FR-1, FR-8 |
| FastAPI service, dashboard, review queue, Docker/CI | Sanket owns FR-9, FR-10 |
| Training an extraction LLM from scratch | Rs 0 budget, 6 GB VRAM |

## Traceability

| Requirement | Phase | Week | Status |
|-------------|-------|------|--------|
| INF-01, INF-02, INF-03, INF-04 | Phase 1 | W1 (Aug 19-25) | Pending |
| RTY-08 (reason codes frozen) | Phase 1 | W1 — **pulled forward 8 weeks** | Pending |
| EXT-01, EXT-02, EXT-03, EXT-04, EXT-06 | Phase 2 | W2 (Aug 26-Sep 1) | Pending |
| INF-05, INF-06 | Phase 2 | W2 | Pending |
| RTY-01..RTY-07, EXP-01 | Phase 3 | W3 (Sep 2-8) | Pending |
| EXP-03 | Phase 4 | W4 (Sep 9-15) | Pending |
| EXP-02 | Phase 5 | W5 (Sep 16-22) | Pending |
| EXT-05 `[S]` | — | **Cut** — swappable backend is a nice-to-have at 6 weeks | Dropped |

**Coverage:**
- v1 requirements: 23 total
- Mapped to phases: 22
- Dropped for the six-week plan: 1 (EXT-05, `[S]` priority)
- Unmapped: 0
