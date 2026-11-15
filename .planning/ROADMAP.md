# Roadmap: VeriKG — Aditya Patil's slice

> **⚠️ THIS ROADMAP IS A 6-WEEK COMPRESSION, NOT THE MASTER GUIDE'S PLAN.**
> Deadline: **2026-11-20.** Whole project plus paper. (Was 2026-09-30, hard; that date passed.)
> `docs/VERIKG_MASTER_GUIDE.md` §6 describes a **26-week** plan ending 2027-02-07. That plan is
> superseded for delivery purposes. The guide is still authoritative on *what the system is*
> (§1-§5, §7) — it is no longer authoritative on *when anything happens*.
> Written 2026-08-19. Every cut below is deliberate and listed in "What was cut and why".

## Overview

Six weeks, from zero code to a delivered project and a paper. This is Aditya's slice only —
extraction agent, prompt suite, retry controller, cache, cost meter. Teammates' tasks appear as
blockers with owners, never as work items.

The shape of the compression: **build against stubs early, integrate late.** Aditya's modules do not
have to wait for the detector or the validator to exist. They have to wait for the *interfaces* to be
agreed, which is a Week-1 conversation, not a Week-10 dependency.

## The one number that decides everything

Targeted retry must beat `A4-random` at matched budget. If that comparison does not land by
**Week 5 (2026-09-22)**, the paper becomes a Rung-1 measurement study and the retry loop is reported
as built-but-inconclusive. Decide that at the Week 5 checkpoint, not in the final week.

## Module legend

| Tag | Module | Path | Requirements |
|---|---|---|---|
| `[cache]` | Cache and cost meter | `src/verikg/common/` | INF-01..INF-06 |
| `[extract]` | Extraction agent | `src/verikg/extract/` | EXT-01..EXT-06 |
| `[prompts]` | Prompt suite | `prompts/`, `prompts/retry/` | EXT-04, RTY-01, RTY-08 |
| `[retry]` | Retry controller | `src/verikg/retry/` | RTY-01..RTY-07 |
| `[exp]` | Experiments and analysis | `configs/`, `EXPERIMENTS.md` | EXP-01..EXP-03 |
| `[paper]` | Paper content capture | `paper/NOTES.md` | O1..O5 |
| `[admin]` | Coursework | — | FF-180 |
| `[shared]` | Owed by all five | — | — |

## Phases

- [ ] **Phase 1: Week 1 — Unblock and decide** (Aug 19-25) - Every Hard-to-reverse decision made; cache and cost meter running
- [ ] **Phase 2: Week 2 — Extractor and B0** (Aug 26-Sep 1) - Extraction agent works; naive baseline produces the first number
- [ ] **Phase 3: Week 3 — The retry loop** (Sep 2-8) - Controller, retry prompts and the A4-random control, built against stubs
- [ ] **Phase 4: Week 4 — Integrate and annotate** (Sep 9-15) - Real detector and validator wired in; Aditya's annotation hours done
- [ ] **Phase 5: Week 5 — Experiments and freeze** (Sep 16-22) - The headline comparison runs; numbers frozen; **go/descope call**
- [ ] **Phase 6: Week 6 — Paper and delivery** (Sep 23-30) - Paper written from `paper/NOTES.md`; submission package clean

## Phase Details

### Phase 1: Week 1 — Unblock and decide (Aug 19-25)
**Goal**: Kill every Hard-to-reverse decision this week, because on a free tier a wrong choice costs days you do not have. Get one real cached call working.
**Depends on**: Nothing
**Requirements**: INF-01, INF-02, INF-03, INF-04
**Checkpoint (2026-08-25)**: one cached LLM call end-to-end · model version pinned in `configs/base.yaml` · reason codes frozen
**Success Criteria** (what must be TRUE):
  1. A repeated identical call returns from cache without touching the API
  2. `configs/base.yaml` names an exact version string, not a model family
  3. The cost meter reports `input_tokens`, `output_tokens`, `n_calls`
  4. The 8 reason codes are frozen and will not change again
**Plans**: 4 plans

Plans:
- [ ] 01-01: `[cache]` Response cache (ADR-009) + cost meter (ADR-010). **Settle D-03 (cache key) before writing a single cached call** — a wrong key is a silent wrong answer, and you cannot re-buy free-tier calls.
- [ ] 01-02: `[prompts]` **Freeze the 8 failure reason codes with Priyansh — this week, not Week 10.** Accept the existing `prompts/retry/` scaffolds against Appendix C unless Priyansh objects with a concrete case.
- [ ] 01-03: `[cache]` `[exp]` Pin the model and version (D-01), settle JSON output mode (D-06) and the cost unit (D-02). Write all four into `configs/base.yaml` and an ADR.
- [ ] 01-04: `[admin]` P0.7 FF-180: group no., G.R. numbers, contacts, emails, **your own roll no. (blank in the current doc)**, internal guide details, signatures.

**Blocked by**: B-06 [[Sakshant]] smoke corpus — **needed 2026-08-21, not Aug 23.** Everything downstream is idle without it.
**Decisions due this week**: D-01, D-02, D-03, D-06, D-15. In the 26-week plan these had until Aug 30. They do not any more.
**Risk**: freezing reason codes before the validator exists is exactly what the master guide warns against (Appendix C predates the validator). Accepted deliberately — there is no week available to wait. If a code proves too coarse in Week 4, you rewrite one prompt, not eight.

### Phase 2: Week 2 — Extractor and B0 (Aug 26-Sep 1)
**Goal**: The naive one-shot extractor runs end-to-end and produces the first hallucination-rate estimate — the number the whole paper is measured against.
**Depends on**: Phase 1
**Requirements**: EXT-01, EXT-02, EXT-03, EXT-04, EXT-06, INF-05, INF-06
**Checkpoint (2026-09-01)**: `B0` runs on `dev`; first hallucination-rate number exists
**Success Criteria** (what must be TRUE):
  1. >=95% of responses on the smoke set parse without repair
  2. 100% of committed triples have spans resolving to real offsets
  3. `B0` is a first-class config, not a special case of the loop
  4. A run interrupted by a daily rate limit resumes without re-spending cached calls
  5. The first hallucination-rate estimate is written into `paper/NOTES.md` with its date and config hash
**Plans**: 4 plans

Plans:
- [ ] 02-01: `[extract]` `[prompts]` P1.2 extraction agent v1 + `prompts/extract.v1.md`
- [ ] 02-02: `[extract]` P1.3 span validation and fuzzy re-anchoring + match-quality metric (ADR-002)
- [ ] 02-03: `[extract]` `[exp]` `[paper]` P1.5 baseline `B0` on `dev`; **capture the number in `paper/NOTES.md` the day it lands**
- [ ] 02-04: `[cache]` Checkpoint/resume so a multi-day free-tier run survives rate limits (NFR-3)

**Blocked by**: B-05 [[Sakshant]] splits frozen by `doc_id` — **needed 2026-08-28**, was Sep 13.
**Note**: start the API calls running the moment 02-01 works. Free-tier throughput, not code, is now the schedule.

### Phase 3: Week 3 — The retry loop (Sep 2-8)
**Goal**: The contribution exists as code. Build it against **stub** detector and validator so it does not wait on Prathmesh or Priyansh.
**Depends on**: Phase 2
**Requirements**: RTY-01..RTY-08, EXP-01
**Checkpoint (2026-09-08)**: loop runs end-to-end against stubs; termination fuzz test green
**Success Criteria** (what must be TRUE):
  1. With `k=0`, output is bit-identical to verify-and-discard
  2. A fuzz test over 500 passages produces zero runs exceeding `k`
  3. All four termination conditions fire and are visible in the logs
  4. Every attempt is logged with prompt, response and verdict — the full trajectory survives (FR-3.2)
  5. `A4-random` runs at matched budget
  6. The controller demonstrably never reads ground truth
**Plans**: 3 plans

Plans:
- [ ] 03-01: `[retry]` P4.1 controller state machine, budget `k`, four termination conditions (ADR-006)
- [ ] 03-02: `[prompts]` P4.2 reason-conditioned retry prompts, one file per frozen code
- [ ] 03-03: `[retry]` `[exp]` P4.5 `A4-random` control — untargeted resampling at matched budget. **This is the control that proves targeting works. Without it the paper has no claim.**

**Decisions due**: D-08 how much the retry prompt tells the model (**blocks the contribution**), D-09 budget `k`, D-10 no-change definition, D-11 oscillation definition, D-12 discard vs escalate. All five were Week 11-12 in the old plan.
**Why stubs**: agreeing the detector and validator *interfaces* in Week 1 costs one conversation. Waiting for their *implementations* costs three weeks you do not have.

### Phase 4: Week 4 — Integrate and annotate (Sep 9-15)
**Goal**: Swap stubs for the real detector and validator. Discharge Aditya's annotation hours, because no metric works without gold.
**Depends on**: Phase 3
**Requirements**: EXP-03
**Checkpoint (2026-09-15)**: real components wired; gold set usable; tuning started
**Success Criteria** (what must be TRUE):
  1. The loop runs against the real detector and real validator, not stubs
  2. Aditya's annotation share is complete
  3. Retry-policy tuning is running on `dev` only — never `test`
**Plans**: 3 plans

Plans:
- [ ] 04-01: `[retry]` Replace stub detector and validator with the real ones; re-run the fuzz test
- [ ] 04-02: `[shared]` Aditya's annotation hours — **compressed from the guide's 20 h**; see the note below
- [ ] 04-03: `[retry]` `[exp]` P4.6 retry-policy tuning on `dev`, with [[Prathmesh]]

**Blocked by**: B-03 [[Prathmesh]] detector + ABSTAIN band (**needed 2026-09-09**, was Week 8-12). B-01/B-02 [[Priyansh]] validator emitting reason codes with detail (**needed 2026-09-09**, was Oct 18). B-04 [[Sakshant]] gold labels (**needed 2026-09-11**, was Oct 11).
**⚠️ The hardest compression in this plan.** The master guide budgets Weeks 4-9 for gold annotation, calls it the long pole, and warns it is the gate most likely to slip. It is being squeezed into ~2 weeks. If κ < 0.7, the honest move is to report a smaller adjudicated set with the κ stated, not to annotate faster on a broken guideline.

### Phase 5: Week 5 — Experiments and freeze (Sep 16-22)
**Goal**: Run the headline comparison, freeze every number, and make the go/descope call while there is still a week to react.
**Depends on**: Phase 4
**Requirements**: EXP-02
**Checkpoint (2026-09-22)**: **GO / DESCOPE DECISION**
**Success Criteria** (what must be TRUE):
  1. The `k` sweep is complete and Figure 3 is generated by `make figures`, never by hand
  2. Targeted retry is compared against `A4-random` at matched budget, with a CI
  3. Every headline number is in `paper/NOTES.md` with its config hash and date
  4. `make reproduce` regenerates the numbers
**Plans**: 3 plans

Plans:
- [ ] 05-01: `[exp]` P5.4 retry-budget sweep — **reduced to `k` in {0,1,2,3}**, not {0..5}, to fit the free-tier call budget
- [ ] 05-02: `[exp]` `[paper]` Headline comparison: VeriKG vs `B0` vs `A4-random`, with bootstrap CIs
- [ ] 05-03: `[paper]` Freeze all numbers into `paper/NOTES.md`; generate every figure

**⚠️ GO / DESCOPE DECISION, 2026-09-22.** If targeted retry does not beat `A4-random`:
do **not** spend Week 6 hoping. Report it as a Rung-1 measurement study — "we reproduce the ~30%
figure and characterise why triples fail" — which §1.6 says is independently publishable. A null
result found in Week 5 is recoverable. The same result found on Sep 29 is not.

### Phase 6: Week 6 — Paper and delivery (Sep 23-30)
**Goal**: Turn `paper/NOTES.md` into the paper, and ship a clean submission package.
**Depends on**: Phase 5
**Requirements**: none new — writing and packaging
**Deadline (2026-11-20; was 2026-09-30)**: project delivered, paper submitted
**Success Criteria** (what must be TRUE):
  1. Aditya's paper sections are written from captured notes, not reconstructed from memory
  2. Every table and figure is regenerated by `make figures` from `results.json`
  3. The submission package passes formatting and the similarity check
  4. The artifact (code, configs, prompts, cache) is packaged per ADR-015/016
**Plans**: 4 plans

Plans:
- [ ] 06-01: `[paper]` Method and Experimental Setup sections — from `paper/NOTES.md`
- [ ] 06-02: `[shared]` Internal review round with the team and the guide
- [ ] 06-03: `[admin]` Camera-ready formatting, plagiarism and similarity check (P6.6)
- [ ] 06-04: `[shared]` Final delivery: artifact packaging, data card, `LICENSES.md`

## What was cut and why

Every one of these is a real loss. They are listed so nobody rediscovers them as a surprise in Week 5.

| Cut | Master guide reference | Why |
|---|---|---|
| Cross-domain Wikidata study | ADR-017, §1.6 Rung 3 | The guide itself says this is cut first. Biomedical only |
| Fine-tuned encoder detector | ADR-004, P3.2 | Zero-shot NLI only. Training plus calibration does not fit 6 weeks on 6 GB VRAM |
| Dashboard, KG browser, Neo4j demo | ADR-013, P6.1 | ADR-013 says it is "on the critical path of nothing" |
| Full ablation ladder A0-A4 | P5.3 | Keeping only `B0`, `A4-random`, full VeriKG — the minimum that supports the claim |
| `k` sweep {0..5} | P5.4 | Reduced to {0,1,2,3}. Free-tier calls, not time, are the limit |
| Gold set >=1,500 adjudicated | Gate M2 | Compressed. Report the actual size and κ honestly rather than claiming the target |
| Human-review workload study | P5.7, FR-8.3 | Needs the review queue and spare people. Neither exists |
| Baselines B1, B2, B3 | P5.2 | `B0` is the one the ~30% claim rests on |
| Self-consistency sampling | FR-2.6 `[C]` | Was already off by default |

## External blockers — all dates pulled forward

| ID | Owner | What | **New date** | Old date | Blocks |
|---|---|---|---|---|---|
| B-06 | [[Sakshant]] | 50-passage smoke corpus | **Aug 21** | Aug 23 | Phase 1, everything |
| B-05 | [[Sakshant]] | Splits frozen by `doc_id` | **Aug 28** | Sep 13 | Phase 2 |
| B-07 | [[Sanket]] | Where the cache lives on disk | **Aug 25** | Aug 30 | Phase 1 |
| B-01 | [[Priyansh]] | Final reason codes, max 8 | **Aug 22** | Oct 18 | Phase 1 — 8 weeks earlier |
| B-02 | [[Priyansh]] | Verifier failure detail per code | **Sep 9** | Oct 18 | Phase 4 |
| B-03 | [[Prathmesh]] | Detector + ABSTAIN band | **Sep 9** | Wk 8-12 | Phase 4 |
| B-04 | [[Sakshant]] | Gold labels on dev | **Sep 11** | Oct 11 | Phase 4, Phase 5 |

**Every one of these moved.** This plan is only real if the other four agree to the new dates.
That is a team conversation this week, not an assumption Aditya can make alone.
