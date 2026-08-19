# VeriKG — Aditya Patil's slice

## What This Is

VeriKG is an academic research project (5-person team) testing one claim: when an
LLM-extracted knowledge-graph triple fails verification, that failure is **actionable feedback**,
not a discard signal. Prior work detects bad triples and throws them away, which costs recall.
VeriKG re-extracts with a prompt that names the specific constraint the triple violated, up to a
budget.

**Delivery is compressed to six weeks (2026-08-19 to 2026-09-30).** The master guide's 26-week plan
in §6 is superseded on dates only.

**This `.planning/` tracks only Aditya Patil's work** — the Pipeline & Agent Lead. Tasks owned by
the other four members appear as external blockers, never as work items. See
`docs/VERIKG_MASTER_GUIDE.md` §6 for the whole team's plan.

## Core Value

The retry loop must beat untargeted resampling at the same budget. If targeted retry does not beat
`A4-random` on dev by the **Week 5 checkpoint (2026-09-22)**, the contribution does not exist and the
project descends the §1.6 ladder to a Rung-1 measurement study. Everything Aditya builds serves that
one comparison — and the call gets made with a week left to react, not on delivery day.

## Requirements

### Validated

<!-- Shipped and confirmed. -->

(None yet — no implementation code written. `src/verikg/` is empty stubs.)

### Active

- [ ] **FR-2** — LLM triple extraction agent, span-grounded, versioned prompts, `B0` baseline runnable
- [ ] **FR-6** — Verification-in-the-loop retry: reason-specific prompts, budget `k`, four termination conditions
- [ ] **ADR-009** — Temperature 0 plus a content-addressed response cache
- [ ] **ADR-010** — Cost meter with hard per-run budget caps
- [ ] **O4** — Retry-efficiency curve with the diminishing-returns inflection identified
- [ ] **O5** — A concrete retry-budget recommendation with cost-per-recovered-triple justification

### Out of Scope

- Everything owned by the other four leads — detector (Prathmesh, FR-4), ontology and constraint
  validator (Priyansh, FR-5/FR-7), corpus and metrics (Sakshant, FR-1/FR-8), platform and UI
  (Sanket, FR-9/FR-10). Tracked here only as blockers.
- Self-consistency sampling (FR-2.6) — `[C]` priority, off by default in v1.
- Multilingual extraction, incremental KG maintenance, KGQA, coreference, production service —
  master guide §1.4 puts all of these out of scope for v1.
- Training an extraction LLM from scratch — no budget and no hardware for it.

## Context

- **Repo:** `c:\Users\app27\Downloads\cc\edi\verikg`. One commit, `ae423b6` (scaffold only).
- **The spec is `docs/VERIKG_MASTER_GUIDE.md`** — charter, SRS, corpus spec, 18 ADRs, the 26-week
  plan, experimental protocol. It outranks this file on anything factual about the project.
- **Open choices live in `docs/DECISIONS.md`** (15 open, 7 blocked on teammates); settled ones move
  to `docs/adr/`. As of 2026-08-19 nothing has moved yet — all 18 ADRs are still inline in the
  master guide §5, and `docs/adr/` holds only a README and a template.
- **Aditya's code surface:** `src/verikg/extract/`, `src/verikg/retry/`, `prompts/`, plus the cache
  and cost meter.
- Language and tooling: Python >= 3.11, `uv`, `make ci` / `make smoke`, pre-commit, Semgrep.

## Constraints

- **Budget**: Rs 0 for APIs. Free tiers only (NVIDIA NIM, OpenRouter, Gemini AI Studio). The binding
  limit is **calls per day, not money** — this is the single most shaping constraint on the plan.
- **Hardware**: 6 GB VRAM, 16 GB RAM. Fits a base-size encoder; cannot serve a large model and run
  the pipeline at once.
- **Timeline**: **HARD DEADLINE 2026-09-30 — whole project plus paper. Six weeks.** This supersedes
  the master guide's 26-week calendar (which ended 2027-02-07). The guide still governs *what the
  system is*; it no longer governs *when*. See `.planning/ROADMAP.md` for the compression and the
  full list of what was cut.
- **Dependencies**: 7 external blockers (B-01..B-07) owned by the other four members. Three are
  Sakshant's and one of those (B-06, the 50-passage smoke corpus) blocks all work today.
- **Reproducibility**: temperature 0, content-addressed cache, every run records `model_id`,
  `prompt_id`, `config_hash` (FR-3.1). The cache is what makes free-tier results re-checkable.

## Key Decisions

| Date | Decision | Why it constrains future work |
|---|---|---|
| 2026-08-18 | Cost is metered in **tokens**, with a shadow USD at list price — proposed, not ratified (D-02) | O5 has no rupee axis at Rs 0. Changing the unit later invalidates the cost meter and §7.2 tables |
| 2026-08-18 | Master guide deviations recorded on the board, **not yet as ADRs** | O5's cost model, NFR-1's 500 passages/hour, and ADR-004's 8 GB GPU are all wrong as written. Until they are ADRs the team may plan against the stale text |
| — | Nothing else is ratified | `docs/DECISIONS.md` "Decided and moved out" table is empty as of 2026-08-19 |

**Two decisions are Hard to reverse and both are now due in Week 1 (by 2026-08-25):** D-03 (cache
key contents) and D-01 (which LLM plus exact version string). Both invalidate the entire cache if
changed late, and on a free tier the calls cannot be re-bought — only waited out. Under the six-week
plan there is no slack to absorb a re-run, so these must be right the first time.
