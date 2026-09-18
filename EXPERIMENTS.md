# Experiment log

One row per run, generated from `runs/<run_id>/results.json` by
`scripts/update_experiments.py`. Every member logs their own runs (§12.5).

The `notes` column is where the value is: *why* you ran it, and what you
concluded. A run with no note is a run you will not be able to interpret in
Week 24. Fill it at the time, not later.

<!-- BEGIN GENERATED -->

| run_id | date | config_hash | system | split | matcher | P | R | halluc. | k | cost | notes |
|---|---|---|---|---|---|---|---|---|---|---|---|
| run_2026_09_13_a08451 | 2026-09-13 | `cfg:3700f457ba18` | B0 | smoke | exact | 10.9% | 4.2% | 3.7% | 0 | 56.4k/30.8k tok | extract.v1 baseline; 34% of extracted entities wrap mentions in descriptive phrases |
| run_2026_09_13_a08451 | 2026-09-13 | `cfg:3700f457ba18` | B0 | smoke | relaxed | 12.4% | 4.8% | 3.7% | 0 | 56.4k/30.8k tok | relaxed matcher (+1.5% P, +0.6% R over exact) |
| run_2026_09_13_a08451 | 2026-09-13 | `cfg:3700f457ba18` | B0 | smoke | contains | 48.8% | 21.5% | 3.7% | 0 | 56.4k/30.8k tok | lenient upper bound capturing wrapped mentions |
| run_2026_09_16_85bc74 | 2026-09-16 | `cfg:264c58eb5b2d` | retry:random | smoke | — | — | — | — | — | — | A4-random wiring check; stub LLM + stub judges (research_grade: false) |
| run_2026_09_16_b67535 | 2026-09-16 | `cfg:f03755f36510` | retry:targeted | smoke | — | — | — | — | — | 156.2k/2.0k tok | A4 targeted wiring check; stub LLM + stub judges (research_grade: false) |
| run_2026_09_17_07ecdc | 2026-09-17 | `cfg:0020e450dbe7` | B0 | smoke | exact | 19.4% | 8.5% | 7.9% | 0 | 10.6k/6.3k tok | extract.v2 baseline; exact match precision almost doubled by prompting for SHORTEST name |
| run_2026_09_17_07ecdc | 2026-09-17 | `cfg:0020e450dbe7` | B0 | smoke | relaxed | 19.4% | 8.5% | 7.9% | 0 | 10.6k/6.3k tok | relaxed adds nothing over exact under v2; the v1 gap closed when the prompt stopped emitting wrappers |
| run_2026_09_17_07ecdc | 2026-09-17 | `cfg:0020e450dbe7` | B0 | smoke | contains | 51.6% | 20.9% | 7.9% | 0 | 10.6k/6.3k tok | improved contains bound; extraction is reliably hitting true entities |
| run_2026_09_17_3de54d | 2026-09-17 | `cfg:f496b7079b88` | retry:targeted | smoke25 | — | — | — | — | — | 18.6k/4.5k tok | NLI zero-shot fallback detector verification run. 13 attempts for NO_SPAN_SUPPORT resulting in 1 recovery. Detector is wired and working. |
| run_2026_09_17_461fc3 | 2026-09-17 | `cfg:a6433a6be917` | B0 | smoke | — | — | — | — | 0 | — | stub-LLM smoke run, 0 candidates parsed. NOT a result: research_grade reads true only because both judges were disabled. Superseded by run_2026_09_17_07ecdc |
| run_2026_09_17_567a53 | 2026-09-17 | `cfg:a80717598f37` | B0 | dev | exact | 20.8% | 6.0% | 3.4% | 0 | 31.3k/27.9k tok | **B0 dev headline.** extract.v1 over 100 dev passages; the pre-retry number every retry arm must beat |
| run_2026_09_17_567a53 | 2026-09-17 | `cfg:a80717598f37` | B0 | dev | relaxed | 20.8% | 6.0% | 3.4% | 0 | 31.3k/27.9k tok | no lift over exact on dev, same as smoke: alias matching is not where the loss is |
| run_2026_09_17_567a53 | 2026-09-17 | `cfg:a80717598f37` | B0 | dev | contains | 65.7% | 21.9% | 3.4% | 0 | 31.3k/27.9k tok | 65.7% contains vs 20.8% exact — the 45pt gap is entity normalization, not extraction failure |
| run_2026_09_17_aeccea | 2026-09-17 | `cfg:ac5e34af199b` | retry:targeted | smoke25 | exact | 17.7% | 8.7% | — | — | 24.4k/6.2k tok | **First real retry trajectory.** Groq LLM + stub judges, extract.v2, k=3. 60 candidates at attempt 0, 0 malformed; 20 failed, 25 content retries fired across 6 distinct reason codes, 7 chains recovered -> accepted rose 40 to 47. P/R are NOT research grade: the pass/fail filter is a stub hash, not a judgement |
| run_2026_09_17_aeccea | 2026-09-17 | `cfg:ac5e34af199b` | retry:targeted | smoke25 | relaxed | 17.7% | 8.7% | — | — | 24.4k/6.2k tok | no lift over exact, consistent with B0 on smoke and dev |
| run_2026_09_17_aeccea | 2026-09-17 | `cfg:ac5e34af199b` | retry:targeted | smoke25 | contains | 38.7% | 19.7% | — | — | 24.4k/6.2k tok | terminations exercised: accepted 7, no_change 9, declined 2, budget_exhausted 1, duplicate_request 1; oscillation never fired on 25 passages |
| run_2026_09_17_cadb0a | 2026-09-17 | `cfg:f03755f36510` | retry:targeted | smoke | — | — | — | — | — | — | stub-LLM A4 wiring check. All 50 passages malformed at attempt 0, so all 150 retries are MALFORMED format repairs, 0 content retries, 0 recoveries. NOT a demo of targeted retry |

<!-- END GENERATED -->

## Conventions

- `system` is the config ID: `B0`–`B3`, `A0`–`A4`, `A4-random`.
- `split` values come from `data/biored/splits.json`, which is **gitignored**
  (§4.4: data is DVC- or manifest-tracked, and no manifest exists yet). Splits
  are therefore reconstructible only from their rules, recorded here:
  - `smoke` — first 50 train documents by ascending numeric PMID, one passage each.
  - `smoke25` — first 25 passages of `smoke`, in `smoke` order. A quota-bounded
    subset so a retry run finishes inside one day of free-tier budget. Never a
    source of reported metrics.
  - `dev` (100) / `test` (100) / `train` (400) — as ingested from BioRED.
- `matcher` is one of `exact` / `alias` / `embedding` — report all three
  together (ADR-008); a single-matcher number is not interpretable.
- `halluc.` is **text-side** hallucination rate (unsupported by the cited span),
  which is not the complement of precision. See §7.2.
- `k` is the retry budget actually consumed, not the configured cap.
- `cost` is USD from the cost meter, not an estimate.

## Milestone results

Numbers that were reported at a gate go here, with the run_id they came from, so
a claim in the paper can always be traced back to a run.

The eight gates and their pass criteria are defined in Master Guide §6. Copy each
gate's criterion here verbatim as you reach it, and record the run that satisfied
it. The one that decides the project is the **Week 14 go/no-go: does the targeted
retry loop (`A4`) beat untargeted resampling (`A4-random`) on recall?**

| Gate | Week | Claim | run_id | Status |
|---|---|---|---|---|
| **M4 — Mid-Sem Review 1** | 14 | "full loop runs end-to-end on `dev`; **targeted retry beats untargeted resampling on dev**; Review-1 report submitted." | — | **partial** |
| ↳ full loop end-to-end | | Runs on `smoke25` with the real LLM and stub judges; `B0` runs on `dev` | `run_2026_09_17_aeccea`, `run_2026_09_17_567a53` | met, with stubs |
| ↳ targeted beats untargeted on `dev` | | **Not claimable.** The detector (FR-4) and verifier (FR-5) are stubs, so which candidates fail is a hash, not a judgement. `A4` vs `A4-random` measures nothing until real judges land. | — | **blocked** on FR-4/FR-5 |
| ↳ Review-1 report | | | — | pending |
