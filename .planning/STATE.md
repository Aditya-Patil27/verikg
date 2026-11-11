# Project State

## Project Reference

See: .planning/PROJECT.md (updated 2026-08-19)

**Core value:** Targeted retry must beat untargeted resampling at matched budget.
**Current focus:** Phase 6 — paper, plus touch 2 of 2 on the frozen test split
**Scope:** Aditya Patil's slice. Detector and verifier are now real (NLI detector `ae1bf96`,
real judges `d814b1d`, Kaggle fine-tuned detector `bf48cb3`), not stubs.

## Deadline

The original hard deadline (2026-09-30) passed. No new date is recorded here —
add it when the team fixes one.

## Current Position

Phase: 6 of 6 (paper and submission package)
Status: Experiments done on dev and on test (touch 1 of 2). Full paper draft exists with
generated tables and figures, including the test-split section.
Last activity: 2026-10-23 — frozen test split run (`run_2026_10_22_e99a78` B0,
`_bb2cf2` targeted, `_a0e320` random, `_9c2b00` placebo) and reported in the paper.

Headline (test): targeted and random each recover 14/30 (McNemar p=1); targeted uses about
half the tokens per recovery (3,734 vs 7,391). Both beat placebo (4/30). No F1 difference
between arms. Full numbers: `EXPERIMENTS.md` § Milestone results.

## Week calendar

| Phase | Week | Dates | Aditya delivers | Status |
|---|---|---|---|---|
| 1 | W1 | Aug 19-25 | Cache + cost meter; all Hard decisions made; reason codes frozen | **DONE** (commit `c9bbb5d`) |
| 2 | W2 | Aug 26-Sep 1 | Extraction agent, `B0` baseline, BioRED ingest | **DONE** (run `run_2026_09_13_a08451`) |
| 3 | W3 | Sep 2-8 | Retry controller, retry prompts, `A4-random` — against stubs | **DONE** (commit `9e1deb3`, `ef22045`) |
| 4 | W4 | Sep 9-15 | Real detector/validator wired; annotation hours | **DONE late** (commits `ae1bf96`, `d814b1d`, Sep 17-18) |
| 5 | W5 | Sep 16-22 | `k` sweep, headline comparison | **DONE** (dev controls `40c8205` Sep 23; test touch 1 `95c570c` Oct 23) |
| 6 | W6 | Sep 23-30 | Paper from `paper/NOTES.md`; submission package | **IN PROGRESS** (full draft `2e5a961`, test section `8beea00`) |

## Performance Metrics

**Velocity:**
- Total plans completed: 11 / 21
- Test coverage: 304 passed unit & property tests
- Benchmark runs: `run_2026_09_13_a08451` (B0 smoke: Exact P=10.9%, R=4.2%; Relaxed P=12.4%, R=4.8%; Contains P=48.8%, R=21.5%)

**By Phase:**

| Phase | Week | Plans | Done | Status |
|-------|---|-------|------|------|
| 1 | W1 | 4 | 4 | Complete (`[cache]`, `[prompts]`, `[common]`) |
| 2 | W2 | 4 | 4 | Complete (`[extract]`, `[ingest]`, `[eval]`) |
| 3 | W3 | 3 | 3 | Complete (`[retry]`, `[prompts]`) |
| 4 | W4 | 3 | — | Done late — real judges wired |
| 5 | W5 | 3 | — | Done (`[exp]`) |
| 6 | W6 | 4 | — | In progress (`[paper]`, `[admin]`) |

Plan counts for Phases 4-6 were not tracked per plan; see git history.

## Accumulated Context

> Note (2026-11-11): the Decisions and Blockers sections below are the 2026-08-19 snapshot,
> kept for history. `docs/DECISIONS.md` is the live record.

### Decisions

**Nothing is ratified.** `docs/DECISIONS.md` "Decided and moved out" table is empty as of
2026-08-19.

**Six decisions are now due this week** — they had until Aug 30 under the old plan:

| ID | Choice | Reverse | Why it cannot wait |
|---|---|---|---|
| D-03 | What goes inside the cache key | **Hard** | A wrong key is a silent wrong answer. Free-tier calls cannot be re-bought |
| D-01 | Which LLM, exact version string | **Hard** | Every cached response is filed under the model name. Change it later and the cache dies |
| D-06 | Forced JSON output vs repair step | Medium | Blocks the extractor. Settles itself if D-01 picks a Gemini Flash-class model |
| D-02 | What "cost" means at Rs 0 | Easy | Must be fixed before the meter is written |
| D-04 | How a run survives daily rate limits | Medium | Runs now span the whole schedule |
| D-15 | Local model for offline code testing | Easy | Dev speed |

**Five more move from Week 11-12 to Week 3:** D-08 (how much the retry prompt tells the model —
this one shapes the result), D-09, D-10, D-11, D-12.

### Pending Todos

- Run touch 2 of 2 on the frozen test split
- Finish the Review-1 report (still "pending" in `EXPERIMENTS.md` § Milestone results)
- Write the master-guide deviations as ADRs — they must appear in the paper's limitations either way
- Done since 2026-08-19: `docs/DECISIONS.md`, `.planning/`, `paper/NOTES.md` committed;
  `.semgrep/` gitignored; `docs/LITERATURE.md` written (`b94390f`)

### Blockers/Concerns

**Hard-blocking right now:**
- **B-06** — 50-passage smoke corpus from Sakshant. Needed **2026-08-21**. Nothing starts without it.

**The three things most likely to sink this:**

1. **The team has not agreed to the new dates.** Every one of the seven external blockers moved
   earlier — B-01 jumped 8 weeks, from Oct 18 to Aug 22. This plan is fiction until the other four
   accept it. That is a conversation this week.
2. **Gold annotation.** The master guide budgets Weeks 4-9, calls it the long pole, and warns it is
   the gate most likely to slip. It now has ~2 weeks. If κ < 0.7, report the real κ and a smaller
   set — do not annotate faster on a broken guideline.
3. **Free-tier call throughput is now the schedule, not the code.** ~10-12k calls absorb in roughly
   12-20 days of continuous running. There are ~28 usable days. That works **only if nothing needs
   re-running.** Which is exactly why D-01 and D-03 must be right the first time.

**Risk R3 (Aditya's) got worse:** the reason codes must freeze in Week 1, against Appendix C, before
Priyansh's validator exists. The master guide explicitly warns Appendix C predates the validator.
Accepted deliberately — there is no week available to wait.

## Deferred Items

| Category | Item | Status | Deferred At |
|----------|------|--------|-------------|
| Scope | Cross-domain Wikidata study | Cut | ADR-017 says it goes first |
| Scope | Fine-tuned encoder detector | Un-cut — built on a free Kaggle GPU (`bf48cb3`) | was: 6 GB VRAM, no time |
| Scope | Dashboard, KG browser, Neo4j demo | Cut | ADR-013: "critical path of nothing" |
| Scope | Baselines B1-B3, ablations A0-A3 | Cut | Keeping B0, A4-random, full VeriKG |
| Scope | Human-review workload study | Cut | Needs a review queue and spare people |
| Requirement | EXT-07 self-consistency sampling | v2 | `[C]` priority, already off by default |
| Requirement | RTY-09 conformal abstention (ADR-018) | v2 | ADR-018 is `[Proposed]` |

Full list with reasons: `.planning/ROADMAP.md` § "What was cut and why".

## Session Continuity

Last session: 2026-11-11 (STATE.md re-synced; last real work 2026-10-23)
Stopped at: frozen test split touch 1 of 2 run and written into the paper (`8beea00`).

Next: (1) run test-split touch 2 of 2, (2) finish the Review-1 report,
(3) record the new deadline here once the team sets it.
