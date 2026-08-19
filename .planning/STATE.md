# Project State

## Project Reference

See: .planning/PROJECT.md (updated 2026-08-19)

**Core value:** Targeted retry must beat untargeted resampling at matched budget.
**Current focus:** Phase 1 — Week 1, unblock and decide
**Scope:** Aditya Patil's slice only. The other four members' work is tracked as blockers.

## ⚠️ DEADLINE: 2026-09-30 — HARD

Whole project plus paper. **6 weeks from 2026-08-19.**

This supersedes the master guide's 26-week calendar, which ends 2027-02-07. The guide remains
authoritative on *what the system is* (§1-§5, §7). It is **no longer authoritative on dates.**

## Current Position

Phase: 1 of 6 (Week 1 — Unblock and decide)
Plan: 0 of 4 in current phase
Status: Blocked — waiting on B-06 (smoke corpus), needed 2026-08-21
Last activity: 2026-08-19 — roadmap recompressed from 26 weeks to 6

Progress: [░░░░░░░░░░] 0% (0 of 21 plans across 6 phases)

**Days remaining: 42.** Zero implementation code exists — `src/verikg/` is empty stubs.

## Week calendar

| Phase | Week | Dates | Aditya delivers | Checkpoint |
|---|---|---|---|---|
| 1 | W1 | Aug 19-25 | Cache + cost meter; **all Hard decisions made**; reason codes frozen | One cached call end-to-end |
| 2 | W2 | Aug 26-Sep 1 | Extraction agent, `B0` baseline | First hallucination-rate number |
| 3 | W3 | Sep 2-8 | Retry controller, retry prompts, `A4-random` — against stubs | Fuzz test green |
| 4 | W4 | Sep 9-15 | Real detector/validator wired; annotation hours | Loop runs on real components |
| 5 | W5 | Sep 16-22 | `k` sweep, headline comparison | **GO / DESCOPE CALL** |
| 6 | W6 | Sep 23-30 | Paper from `paper/NOTES.md`; submission package | **DELIVERY** |

## Performance Metrics

**Velocity:**
- Total plans completed: 0
- Average duration: —
- Total execution time: 0 h

**By Phase:**

| Phase | Week | Plans | Done | Module tags |
|-------|---|-------|------|------|
| 1 | W1 | 4 | 0 | `[cache]` `[prompts]` `[exp]` `[admin]` |
| 2 | W2 | 4 | 0 | `[extract]` `[prompts]` `[cache]` `[exp]` `[paper]` |
| 3 | W3 | 3 | 0 | `[retry]` `[prompts]` `[exp]` |
| 4 | W4 | 3 | 0 | `[retry]` `[exp]` `[shared]` |
| 5 | W5 | 3 | 0 | `[exp]` `[paper]` |
| 6 | W6 | 4 | 0 | `[paper]` `[admin]` `[shared]` |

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
