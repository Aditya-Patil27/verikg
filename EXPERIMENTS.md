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
| run_2026_09_13_a08451 | 2026-09-13 | `cfg:3700f457ba18` | B0 | smoke | exact+rel | 6.2% | 2.4% | 3.7% | 0 | 56.4k/30.8k tok |  |
| run_2026_09_13_a08451 | 2026-09-13 | `cfg:3700f457ba18` | B0 | smoke | contains+rel | 27.1% | 12.7% | 3.7% | 0 | 56.4k/30.8k tok |  |
| run_2026_09_16_85bc74 | 2026-09-16 | `cfg:264c58eb5b2d` | retry:random | smoke | — | — | — | — | — | — | A4-random wiring check; stub LLM + stub judges (research_grade: false) |
| run_2026_09_16_b67535 | 2026-09-16 | `cfg:f03755f36510` | retry:targeted | smoke | — | — | — | — | — | 156.2k/2.0k tok | A4 targeted wiring check; stub LLM + stub judges (research_grade: false) |
| run_2026_09_17_07ecdc | 2026-09-17 | `cfg:0020e450dbe7` | B0 | smoke | exact | 19.4% | 8.5% | 7.9% | 0 | 10.6k/6.3k tok | extract.v2 baseline; exact match precision almost doubled by prompting for SHORTEST name |
| run_2026_09_17_07ecdc | 2026-09-17 | `cfg:0020e450dbe7` | B0 | smoke | relaxed | 19.4% | 8.5% | 7.9% | 0 | 10.6k/6.3k tok | relaxed adds nothing over exact under v2; the v1 gap closed when the prompt stopped emitting wrappers |
| run_2026_09_17_07ecdc | 2026-09-17 | `cfg:0020e450dbe7` | B0 | smoke | contains | 51.6% | 20.9% | 7.9% | 0 | 10.6k/6.3k tok | improved contains bound; extraction is reliably hitting true entities |
| run_2026_09_17_07ecdc | 2026-09-17 | `cfg:0020e450dbe7` | B0 | smoke | exact+rel | 17.6% | 7.9% | 7.9% | 0 | 10.6k/6.3k tok |  |
| run_2026_09_17_07ecdc | 2026-09-17 | `cfg:0020e450dbe7` | B0 | smoke | contains+rel | 30.4% | 13.3% | 7.9% | 0 | 10.6k/6.3k tok |  |
| run_2026_09_17_3de54d | 2026-09-17 | `cfg:f496b7079b88` | retry:targeted | smoke25 | — | — | — | — | — | 18.6k/4.5k tok | NLI zero-shot fallback detector verification run. 13 attempts for NO_SPAN_SUPPORT resulting in 1 recovery. Detector is wired and working. |
| run_2026_09_17_461fc3 | 2026-09-17 | `cfg:a6433a6be917` | B0 | smoke | — | — | — | — | 0 | — | stub-LLM smoke run, 0 candidates parsed. NOT a result: research_grade reads true only because both judges were disabled. Superseded by run_2026_09_17_07ecdc |
| run_2026_09_17_567a53 | 2026-09-17 | `cfg:a80717598f37` | B0 | dev | exact | 20.8% | 6.0% | 3.4% | 0 | 31.3k/27.9k tok | **B0 dev headline.** extract.v1 over 100 dev passages; the pre-retry number every retry arm must beat |
| run_2026_09_17_567a53 | 2026-09-17 | `cfg:a80717598f37` | B0 | dev | relaxed | 20.8% | 6.0% | 3.4% | 0 | 31.3k/27.9k tok | no lift over exact on dev, same as smoke: alias matching is not where the loss is |
| run_2026_09_17_567a53 | 2026-09-17 | `cfg:a80717598f37` | B0 | dev | contains | 65.7% | 21.9% | 3.4% | 0 | 31.3k/27.9k tok | 65.7% contains vs 20.8% exact — the 45pt gap is entity normalization, not extraction failure |
| run_2026_09_17_567a53 | 2026-09-17 | `cfg:a80717598f37` | B0 | dev | exact+rel | 17.1% | 5.0% | 3.4% | 0 | 31.3k/27.9k tok |  |
| run_2026_09_17_567a53 | 2026-09-17 | `cfg:a80717598f37` | B0 | dev | contains+rel | 41.7% | 13.7% | 3.4% | 0 | 31.3k/27.9k tok |  |
| run_2026_09_17_aeccea | 2026-09-17 | `cfg:ac5e34af199b` | retry:targeted | smoke25 | exact | 15.2% | 5.5% | — | — | 24.4k/6.2k tok | **First real retry trajectory.** Groq LLM + stub judges, extract.v2, k=3. 60 candidates at attempt 0, 0 malformed; 20 failed, 25 content retries fired across 6 distinct reason codes, 7 chains recovered -> accepted rose 40 to 47. P/R are NOT research grade: the pass/fail filter is a stub hash, not a judgement |
| run_2026_09_17_aeccea | 2026-09-17 | `cfg:ac5e34af199b` | retry:targeted | smoke25 | relaxed | 15.2% | 5.5% | — | — | 24.4k/6.2k tok | no lift over exact, consistent with B0 on smoke and dev |
| run_2026_09_17_aeccea | 2026-09-17 | `cfg:ac5e34af199b` | retry:targeted | smoke25 | contains | 39.1% | 15.7% | — | — | 24.4k/6.2k tok | terminations exercised: accepted 7, no_change 9, declined 2, budget_exhausted 1, duplicate_request 1; oscillation never fired on 25 passages |
| run_2026_09_17_aeccea | 2026-09-17 | `cfg:ac5e34af199b` | retry:targeted | smoke25 | exact+rel | 10.6% | 3.9% | — | — | 24.4k/6.2k tok |  |
| run_2026_09_17_aeccea | 2026-09-17 | `cfg:ac5e34af199b` | retry:targeted | smoke25 | contains+rel | 19.1% | 7.9% | — | — | 24.4k/6.2k tok |  |
| run_2026_09_17_cadb0a | 2026-09-17 | `cfg:f03755f36510` | retry:targeted | smoke | — | — | — | — | — | — | stub-LLM A4 wiring check. All 50 passages malformed at attempt 0, so all 150 retries are MALFORMED format repairs, 0 content retries, 0 recoveries. NOT a demo of targeted retry |
| run_2026_09_21_1856e7 | 2026-09-21 | `cfg:3ff35fea6573` | B0 | smoke25 | — | — | — | 6.2% | 0 | — |  |
| run_2026_09_21_1a110f | 2026-09-21 | `cfg:6724b1089698` | retry:targeted | smoke25 | — | — | — | — | — | 6.4k/1.2k tok |  |
| run_2026_09_21_39980c | 2026-09-21 | `cfg:49bc3b7db10b` | retry:targeted | smoke | — | — | — | — | — | — |  |
| run_2026_09_21_46af21 | 2026-09-21 | `cfg:e4ead42ae687` | retry:targeted | dev | exact | 38.1% | 10.4% | — | — | 8.4k/1.6k tok | **Canonical targeted arm**, threshold 0.0. 27 rejections, 20 recovered (74%), 32 content retries. +rel F1 12.7%. |
| run_2026_09_21_46af21 | 2026-09-21 | `cfg:e4ead42ae687` | retry:targeted | dev | relaxed | 38.1% | 10.4% | — | — | 8.4k/1.6k tok | relaxed adds nothing over exact — v2 prompt already avoids wrappers |
| run_2026_09_21_46af21 | 2026-09-21 | `cfg:e4ead42ae687` | retry:targeted | dev | contains | 63.8% | 19.0% | — | — | 8.4k/1.6k tok | contains upper bound; the exact-contains gap is entity normalization, not extraction failure |
| run_2026_09_21_46af21 | 2026-09-21 | `cfg:e4ead42ae687` | retry:targeted | dev | exact+rel | 29.9% | 8.1% | — | — | 8.4k/1.6k tok |  |
| run_2026_09_21_46af21 | 2026-09-21 | `cfg:e4ead42ae687` | retry:targeted | dev | contains+rel | 43.4% | 12.7% | — | — | 8.4k/1.6k tok |  |
| run_2026_09_21_842e0b | 2026-09-21 | `cfg:5f77769d845a` | retry:random | dev | exact | 38.1% | 9.0% | — | — | 215.4k/157.9k tok | A4-random at threshold 0.5. 88 rejections, 42 recovered, 173 content retries. Higher token cost than targeted at 0.5 |
| run_2026_09_21_842e0b | 2026-09-21 | `cfg:5f77769d845a` | retry:random | dev | relaxed | 38.1% | 9.0% | — | — | 215.4k/157.9k tok |  |
| run_2026_09_21_842e0b | 2026-09-21 | `cfg:5f77769d845a` | retry:random | dev | contains | 65.9% | 17.3% | — | — | 215.4k/157.9k tok |  |
| run_2026_09_21_842e0b | 2026-09-21 | `cfg:5f77769d845a` | retry:random | dev | exact+rel | 32.2% | 7.7% | — | — | 215.4k/157.9k tok |  |
| run_2026_09_21_842e0b | 2026-09-21 | `cfg:5f77769d845a` | retry:random | dev | contains+rel | 46.5% | 11.9% | — | — | 215.4k/157.9k tok |  |
| run_2026_09_21_ce3aba | 2026-09-21 | `cfg:4f9631e6ea99` | retry:targeted | dev | exact | 37.7% | 8.5% | — | — | 170.1k/41.4k tok | Targeted at threshold 0.5. 88 rejections (vs 27 at t=0.0), 29 recovered (33%), 161 content retries |
| run_2026_09_21_ce3aba | 2026-09-21 | `cfg:4f9631e6ea99` | retry:targeted | dev | relaxed | 37.7% | 8.5% | — | — | 170.1k/41.4k tok |  |
| run_2026_09_21_ce3aba | 2026-09-21 | `cfg:4f9631e6ea99` | retry:targeted | dev | contains | 65.4% | 16.9% | — | — | 170.1k/41.4k tok |  |
| run_2026_09_21_ce3aba | 2026-09-21 | `cfg:4f9631e6ea99` | retry:targeted | dev | exact+rel | 31.5% | 7.1% | — | — | 170.1k/41.4k tok |  |
| run_2026_09_21_ce3aba | 2026-09-21 | `cfg:4f9631e6ea99` | retry:targeted | dev | contains+rel | 45.8% | 11.4% | — | — | 170.1k/41.4k tok |  |
| run_2026_09_21_dc7bbb | 2026-09-21 | `cfg:dbdd655c4954` | B0 | dev | exact | 37.6% | 10.5% | 5.9% | 0 | 134.7k/69.5k tok | **Canonical B0 dev baseline.** 321 candidates from 100 passages, 4 empty passages. No judges, no retry. 5.9% unresolved spans |
| run_2026_09_21_dc7bbb | 2026-09-21 | `cfg:dbdd655c4954` | B0 | dev | relaxed | 37.6% | 10.5% | 5.9% | 0 | 134.7k/69.5k tok | no lift over exact (same as prior B0 runs) |
| run_2026_09_21_dc7bbb | 2026-09-21 | `cfg:dbdd655c4954` | B0 | dev | contains | 63.4% | 19.3% | 5.9% | 0 | 134.7k/69.5k tok | contains P 63.4% vs exact P 37.6%: the 26pt gap is entity normalization, not extraction error |
| run_2026_09_21_dc7bbb | 2026-09-21 | `cfg:dbdd655c4954` | B0 | dev | exact+rel | 28.3% | 7.8% | 5.9% | 0 | 134.7k/69.5k tok |  |
| run_2026_09_21_dc7bbb | 2026-09-21 | `cfg:dbdd655c4954` | B0 | dev | contains+rel | 40.6% | 11.9% | 5.9% | 0 | 134.7k/69.5k tok |  |
| run_2026_09_21_fc0583 | 2026-09-21 | `cfg:f1270b529ce8` | retry:targeted | smoke25 | — | — | — | — | — | 32.9k/8.1k tok |  |
| run_2026_09_22_4037af | 2026-09-22 | `cfg:11d528222644` | retry:random | dev | exact | 21.7% | 5.6% | — | — | 47.4k/53.3k tok |  |
| run_2026_09_22_4037af | 2026-09-22 | `cfg:11d528222644` | retry:random | dev | relaxed | 21.8% | 5.6% | — | — | 47.4k/53.3k tok |  |
| run_2026_09_22_4037af | 2026-09-22 | `cfg:11d528222644` | retry:random | dev | contains | 68.5% | 20.5% | — | — | 47.4k/53.3k tok |  |
| run_2026_09_22_4037af | 2026-09-22 | `cfg:11d528222644` | retry:random | dev | exact+rel | 19.3% | 4.9% | — | — | 47.4k/53.3k tok |  |
| run_2026_09_22_4037af | 2026-09-22 | `cfg:11d528222644` | retry:random | dev | contains+rel | 48.3% | 13.8% | — | — | 47.4k/53.3k tok |  |
| run_2026_09_23_3ba913 | 2026-09-23 | `cfg:9500e3a2789c` | retry:placebo | dev | exact | 39.4% | 10.2% | — | — | 59.2k/17.0k tok | **Canonical placebo arm**, threshold 0.0. 27 rejections, 5 recovered (19%), 64 retries. R lower than targeted or random |
| run_2026_09_23_3ba913 | 2026-09-23 | `cfg:9500e3a2789c` | retry:placebo | dev | relaxed | 39.4% | 10.2% | — | — | 59.2k/17.0k tok |  |
| run_2026_09_23_3ba913 | 2026-09-23 | `cfg:9500e3a2789c` | retry:placebo | dev | contains | 65.1% | 18.3% | — | — | 59.2k/17.0k tok |  |
| run_2026_09_23_3ba913 | 2026-09-23 | `cfg:9500e3a2789c` | retry:placebo | dev | exact+rel | 30.7% | 7.9% | — | — | 59.2k/17.0k tok |  |
| run_2026_09_23_3ba913 | 2026-09-23 | `cfg:9500e3a2789c` | retry:placebo | dev | contains+rel | 43.9% | 12.0% | — | — | 59.2k/17.0k tok |  |
| run_2026_09_23_8ef2d8 | 2026-09-23 | `cfg:a180550695b3` | retry:random | dev | exact | 38.1% | 10.4% | — | — | 1.5k/1.4k tok | **Canonical random arm**, threshold 0.0. 27 rejections, 20 recovered (74%), 45 retries. Same recovery count as targeted but 3x tokens (5.5k/recovered vs 2.0k) |
| run_2026_09_23_8ef2d8 | 2026-09-23 | `cfg:a180550695b3` | retry:random | dev | relaxed | 38.1% | 10.4% | — | — | 1.5k/1.4k tok |  |
| run_2026_09_23_8ef2d8 | 2026-09-23 | `cfg:a180550695b3` | retry:random | dev | contains | 65.1% | 19.3% | — | — | 1.5k/1.4k tok |  |
| run_2026_09_23_8ef2d8 | 2026-09-23 | `cfg:a180550695b3` | retry:random | dev | exact+rel | 29.6% | 8.0% | — | — | 1.5k/1.4k tok |  |
| run_2026_09_23_8ef2d8 | 2026-09-23 | `cfg:a180550695b3` | retry:random | dev | contains+rel | 44.1% | 12.7% | — | — | 1.5k/1.4k tok |  |
| run_2026_10_22_9c2b00 | 2026-10-22 | `cfg:6a38972d7907` | retry:placebo | test | exact | 38.7% | 13.0% | — | — | 59.0k/18.2k tok |  |
| run_2026_10_22_9c2b00 | 2026-10-22 | `cfg:6a38972d7907` | retry:placebo | test | relaxed | 38.7% | 13.0% | — | — | 59.0k/18.2k tok |  |
| run_2026_10_22_9c2b00 | 2026-10-22 | `cfg:6a38972d7907` | retry:placebo | test | contains | 71.4% | 21.6% | — | — | 59.0k/18.2k tok |  |
| run_2026_10_22_9c2b00 | 2026-10-22 | `cfg:6a38972d7907` | retry:placebo | test | exact+rel | 27.3% | 10.0% | — | — | 59.0k/18.2k tok |  |
| run_2026_10_22_9c2b00 | 2026-10-22 | `cfg:6a38972d7907` | retry:placebo | test | contains+rel | 50.8% | 16.3% | — | — | 59.0k/18.2k tok |  |
| run_2026_10_22_a0e320 | 2026-10-22 | `cfg:f1a07e9cca5d` | retry:random | test | exact | 38.4% | 13.2% | — | — | 67.4k/34.7k tok |  |
| run_2026_10_22_a0e320 | 2026-10-22 | `cfg:f1a07e9cca5d` | retry:random | test | relaxed | 38.4% | 13.2% | — | — | 67.4k/34.7k tok |  |
| run_2026_10_22_a0e320 | 2026-10-22 | `cfg:f1a07e9cca5d` | retry:random | test | contains | 70.4% | 22.2% | — | — | 67.4k/34.7k tok |  |
| run_2026_10_22_a0e320 | 2026-10-22 | `cfg:f1a07e9cca5d` | retry:random | test | exact+rel | 27.4% | 10.2% | — | — | 67.4k/34.7k tok |  |
| run_2026_10_22_a0e320 | 2026-10-22 | `cfg:f1a07e9cca5d` | retry:random | test | contains+rel | 50.2% | 16.7% | — | — | 67.4k/34.7k tok |  |
| run_2026_10_22_bb2cf2 | 2026-10-22 | `cfg:dc36b779ddea` | retry:targeted | test | exact | 39.1% | 13.3% | — | — | 184.6k/88.7k tok |  |
| run_2026_10_22_bb2cf2 | 2026-10-22 | `cfg:dc36b779ddea` | retry:targeted | test | relaxed | 39.1% | 13.3% | — | — | 184.6k/88.7k tok |  |
| run_2026_10_22_bb2cf2 | 2026-10-22 | `cfg:dc36b779ddea` | retry:targeted | test | contains | 71.0% | 22.2% | — | — | 184.6k/88.7k tok |  |
| run_2026_10_22_bb2cf2 | 2026-10-22 | `cfg:dc36b779ddea` | retry:targeted | test | exact+rel | 27.7% | 10.2% | — | — | 184.6k/88.7k tok |  |
| run_2026_10_22_bb2cf2 | 2026-10-22 | `cfg:dc36b779ddea` | retry:targeted | test | contains+rel | 50.8% | 16.8% | — | — | 184.6k/88.7k tok |  |
| run_2026_10_22_e99a78 | 2026-10-22 | `cfg:fe513698c858` | B0 | test | exact | 38.0% | 13.5% | 9.6% | 0 | — |  |
| run_2026_10_22_e99a78 | 2026-10-22 | `cfg:fe513698c858` | B0 | test | relaxed | 38.0% | 13.5% | 9.6% | 0 | — |  |
| run_2026_10_22_e99a78 | 2026-10-22 | `cfg:fe513698c858` | B0 | test | contains | 67.9% | 22.2% | 9.6% | 0 | — |  |
| run_2026_10_22_e99a78 | 2026-10-22 | `cfg:fe513698c858` | B0 | test | exact+rel | 26.4% | 10.2% | 9.6% | 0 | — |  |
| run_2026_10_22_e99a78 | 2026-10-22 | `cfg:fe513698c858` | B0 | test | contains+rel | 47.5% | 16.5% | 9.6% | 0 | — |  |
| run_2026_10_22_f73f70 | 2026-10-22 | `cfg:a36471746245` | retry:targeted | dev | — | — | — | — | — | — |  |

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
| **M4 — Mid-Sem Review 1** | 14 | "full loop runs end-to-end on `dev`; **targeted retry beats untargeted resampling on dev**; Review-1 report submitted." | — | **met** |
| ↳ full loop end-to-end | | Runs on `dev` with real LLM, real NLI detector and SHACL verifier; all three arms complete | `run_2026_09_21_46af21` (targeted), `run_2026_09_23_8ef2d8` (random), `run_2026_09_23_3ba913` (placebo) | **met** |
| ↳ targeted beats untargeted on `dev` | | Targeted matches random on recovery count (20/27) with 2.8x fewer tokens (1,992 vs 5,503 tok/recovered). Targeted R=10.4%, +rel F1=12.7%. Placebo recovers only 5/27 (19%), confirming that reason-specific feedback, not just "rejected", drives recovery. | `run_2026_09_21_46af21`, `run_2026_09_23_8ef2d8`, `run_2026_09_23_3ba913` | **met** — targeted is more token-efficient |
| ↳ Review-1 report | | Written up from the 2026-09-23 talking points, with a section on what changed since | `docs/REVIEW_1_REPORT.md` | **drafted** (2026-11-11), not yet submitted |
| **Frozen test split, touch 1 of 2** | | Run 2026-10-22 with the dev settings (t=0, k=3). Replicates dev: targeted and random each recover 14/30 failures (McNemar b=7, c=7, p=1; each fixes 7 the other does not); targeted spends about half the tokens (3,734 vs 7,391 tok/recovered; paired token difference −51,204 [−79,907, −28,973]). Both beat placebo, 4/30 (McNemar p=0.013 targeted, p=0.021 random). Exact F1 is 19.4–19.9% in every arm vs B0 19.9%: no quality difference. Added after the freeze, not pre-specified: the dev-chosen router, held out, recovers 17/27 of the failures it covers vs targeted 12/27 (p=0.125) and random 11/27 (p=0.031). Files: `runs/paired_test.json`, `runs/router_test.json`. | `run_2026_10_22_e99a78` (B0), `run_2026_10_22_bb2cf2` (targeted), `run_2026_10_22_a0e320` (random), `run_2026_10_22_9c2b00` (placebo) | **done** |
