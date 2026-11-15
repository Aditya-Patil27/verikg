# Project State

## Project Reference

See: .planning/PROJECT.md (updated 2026-08-19)

**Core value:** Targeted retry must beat untargeted resampling at matched budget.
**Current focus:** Phase 6 — paper. Both test touches are used. Last open run: Qwen3.5-4B on dev (ADR-028)
**Scope:** Aditya Patil's slice. Detector and verifier are now real (NLI detector `ae1bf96`,
real judges `d814b1d`, Kaggle fine-tuned detector `bf48cb3`), not stubs.

## Deadline

**2026-11-20** — project delivered, paper submitted. Set 2026-11-15, after the original
hard deadline (2026-09-30) passed.

## Current Position

Phase: 6 of 6 (paper and submission package)
Status: The frozen test split is used up: touch 1 of 2 on gpt-oss-120b (2026-10-22), touch 2 of 2
on Claude (2026-11-15, ADR-026). The paper has sections for both, and one for small models (`sec:small`).
Last activity: 2026-11-15 — Claude test touch 2 and gpt-oss-20b dev arms (`0f9c747`). The
Qwen3.5-4B dev kernel was pushed to Kaggle the same day.

Headline (test, touch 1, gpt-oss-120b): targeted and random each recover 14/30 (McNemar p=1);
targeted uses about half the tokens per recovery (3,734 vs 7,391). Both beat placebo (4/30). No F1
difference between arms.

Test, touch 2 (Claude): Sonnet 5.5 recovers 20/8/3 of 152 (targeted/random/placebo), Haiku 5.5
24/16/8 of 181. Every retry arm stays below B0 on F1.

Dev, gpt-oss-20b (ADR-028): 106/69/10 of 160, targeted vs random p=7.4e-5, at about a quarter of the
tokens per recovery. F1 does not rise. Full numbers: `EXPERIMENTS.md` § Milestone results.

### In flight

- Nothing. The Qwen3.5-4B dev runs (ADR-028 am. 1) ended 2026-11-15 and are scored: B0 3c1195,
  targeted 4f9e3e, random 449424, placebo 2a20a6. Recovered 148/92/2 of 408 (targeted vs random
  McNemar p=6.5e-6); targeted lowers exact recall vs B0 (−1.5 [−3.3, −0.2]), F1 ns. Most failures
  are free-form predicates (RELATION_UNKNOWN 331/408). In `EXPERIMENTS.md`, `sec:small`, `tab:small`,
  abstract and conclusion. Paired files: `runs/paired_qwen4b_dev.json`, `runs/paired_f1_qwen4b_dev.json`.

## Week calendar

| Phase | Week | Dates | Aditya delivers | Status |
|---|---|---|---|---|
| 1 | W1 | Aug 19-25 | Cache + cost meter; all Hard decisions made; reason codes frozen | **DONE** (commit `c9bbb5d`) |
| 2 | W2 | Aug 26-Sep 1 | Extraction agent, `B0` baseline, BioRED ingest | **DONE** (run `run_2026_09_13_a08451`) |
| 3 | W3 | Sep 2-8 | Retry controller, retry prompts, `A4-random` — against stubs | **DONE** (commit `9e1deb3`, `ef22045`) |
| 4 | W4 | Sep 9-15 | Real detector/validator wired; annotation hours | **DONE late** (commits `ae1bf96`, `d814b1d`, Sep 17-18) |
| 5 | W5 | Sep 16-22 | `k` sweep, headline comparison | **DONE** (dev controls `40c8205` Sep 23; test touch 1 `95c570c` Oct 23; test touch 2 `0f9c747` Nov 15) |
| 6 | W6 | Sep 23-30 | Paper from `paper/NOTES.md`; submission package | **IN PROGRESS** (full draft `2e5a961`, test section `8beea00`, Claude and small-model sections `0f9c747`) |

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

- Final paper pass and submission package (see `docs/HANDOFF_2026-11-15.md`)
- Done: test touch 2 of 2 (`0f9c747`); Review-1 report drafted (`63b53be`) and uploaded
  2026-11-15; guide-deviation ADRs written (`63b53be`); fine-tuned detector run inside the loop on Claude dev (2026-11-13, lowers F1);
  ADR-025 relabelled detector rejected; dashboard behind `verikg serve` (FR-10, `4cc0537`, `0f7ba52`);
  `docs/DECISIONS.md`, `.planning/`, `paper/NOTES.md`, `docs/LITERATURE.md` (`b94390f`)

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
| Scope | Dashboard, KG browser, Neo4j demo | Dashboard built (`verikg serve`, FR-10); KG browser and Neo4j still cut | ADR-013: "critical path of nothing" |
| Scope | Baselines B1-B3, ablations A0-A3 | Cut | Keeping B0, A4-random, full VeriKG |
| Scope | Human-review workload study | Cut | Needs a review queue and spare people |
| Requirement | EXT-07 self-consistency sampling | v2 | `[C]` priority, already off by default |
| Requirement | RTY-09 conformal abstention (ADR-018) | v2 | ADR-018 is `[Proposed]` |

Full list with reasons: `.planning/ROADMAP.md` § "What was cut and why".

## Session Continuity

Last session: 2026-11-15 (STATE.md re-synced to `0f9c747`)
Stopped at: test touch 2 of 2 written into the paper. The Qwen3.5-4B kernel is running on Kaggle.

Next: final paper pass and submission package by 2026-11-20, split three ways in
`docs/HANDOFF_2026-11-15.md`. Qwen3.5-4B results are in.
