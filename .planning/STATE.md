# Project State

## Project Reference

See: .planning/PROJECT.md (updated 2026-08-19)

**Core value:** Targeted retry must beat untargeted resampling at matched budget.
**Current focus:** Phase 5 — Week 5, Experiments and freeze (headline comparison)
**Scope:** Aditya Patil's slice only. Teammates' detector and validator run as stubs.

## ⚠️ DEADLINE: 2026-09-30 — HARD

Whole project plus paper. **14 days remaining from 2026-09-16.**

## Current Position

Phase: 5 of 6 (Week 5 — Experiments and freeze)
Plan: 0 of 3 in Phase 5 (11 of 21 plans completed across Phases 1–3)
Status: Active — Phases 1–3 complete (304 tests green); B0 baseline smoke evaluated; Phase 4 in stub fallback
Last activity: 2026-09-16 — B0 evaluated, lenient contains matcher added, extract.v2 drafted

Progress: [█████░░░░░] 52% (11 of 21 plans across 6 phases)

**Days remaining: 14.** All core modules in Aditya's slice (cache, extract, retry, eval) are implemented and green.

## Week calendar

| Phase | Week | Dates | Aditya delivers | Status |
|---|---|---|---|---|
| 1 | W1 | Aug 19-25 | Cache + cost meter; all Hard decisions made; reason codes frozen | **DONE** (commit `c9bbb5d`) |
| 2 | W2 | Aug 26-Sep 1 | Extraction agent, `B0` baseline, BioRED ingest | **DONE** (run `run_2026_09_13_a08451`) |
| 3 | W3 | Sep 2-8 | Retry controller, retry prompts, `A4-random` — against stubs | **DONE** (commit `9e1deb3`, `ef22045`) |
| 4 | W4 | Sep 9-15 | Real detector/validator wired; annotation hours | **Stub fallback** (blocked on Prathmesh/Priyansh) |
| 5 | W5 | Sep 16-22 | `k` sweep, headline comparison | **IN PROGRESS** (Week 5 checkpoint: Sep 22) |
| 6 | W6 | Sep 23-30 | Paper from `paper/NOTES.md`; submission package | **PENDING** |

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
| 4 | W4 | 3 | 0 | Blocked on external B-01/B-02/B-03 (stub judges operational) |
| 5 | W5 | 3 | 0 | In progress (`[exp]`, `[paper]`) |
| 6 | W6 | 4 | 0 | Pending (`[paper]`, `[admin]`) |

**Recent Trend:** no execution history yet.

## Accumulated Context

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

- Commit `docs/DECISIONS.md`, `.planning/`, `paper/NOTES.md` — all untracked
- Consider gitignoring `.semgrep/` — plugin OAuth state, not project content
- Write the master-guide deviations as ADRs — they must appear in the paper's limitations either way
- **`docs/LITERATURE.md` does not exist.** Zero citations verified. Task P0.2, Sakshant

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
| Scope | Fine-tuned encoder detector | Cut | 6 GB VRAM, no time. NLI only |
| Scope | Dashboard, KG browser, Neo4j demo | Cut | ADR-013: "critical path of nothing" |
| Scope | Baselines B1-B3, ablations A0-A3 | Cut | Keeping B0, A4-random, full VeriKG |
| Scope | Human-review workload study | Cut | Needs a review queue and spare people |
| Requirement | EXT-07 self-consistency sampling | v2 | `[C]` priority, already off by default |
| Requirement | RTY-09 conformal abstention (ADR-018) | v2 | ADR-018 is `[Proposed]` |

Full list with reasons: `.planning/ROADMAP.md` § "What was cut and why".

## Session Continuity

Last session: 2026-08-19
Stopped at: Roadmap recompressed from 26 weeks to 6 after the Sep 30 deadline surfaced.
`paper/NOTES.md` created as the capture file — content and citations only, no paper prose, per
explicit instruction not to write the paper yet.

Next: (1) get the team to accept the pulled-forward blocker dates, (2) chase B-06,
(3) settle D-03 and D-01 before writing any cached call.
