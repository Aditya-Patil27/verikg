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
| run_2026_11_13_09e985 | 2026-11-13 | `cfg:7c109c9c6c78` | retry:targeted | dev | exact | 37.8% | 8.9% | — | — | 363.9k/93.5k tok | Claude Haiku 5.5 (ADR-026); fine-tuned detector t=0.5 |
| run_2026_11_13_09e985 | 2026-11-13 | `cfg:7c109c9c6c78` | retry:targeted | dev | relaxed | 37.9% | 8.9% | — | — | 363.9k/93.5k tok | Claude Haiku 5.5 (ADR-026); fine-tuned detector t=0.5 |
| run_2026_11_13_09e985 | 2026-11-13 | `cfg:7c109c9c6c78` | retry:targeted | dev | contains | 71.1% | 17.1% | — | — | 363.9k/93.5k tok | Claude Haiku 5.5 (ADR-026); fine-tuned detector t=0.5 |
| run_2026_11_13_09e985 | 2026-11-13 | `cfg:7c109c9c6c78` | retry:targeted | dev | exact+rel | 29.0% | 7.0% | — | — | 363.9k/93.5k tok | Claude Haiku 5.5 (ADR-026); fine-tuned detector t=0.5 |
| run_2026_11_13_09e985 | 2026-11-13 | `cfg:7c109c9c6c78` | retry:targeted | dev | contains+rel | 47.4% | 11.5% | — | — | 363.9k/93.5k tok | Claude Haiku 5.5 (ADR-026); fine-tuned detector t=0.5 |
| run_2026_11_13_0c033f | 2026-11-13 | `cfg:fffd32daa0a9` | B0 | smoke | exact | 76.5% | 73.0% | 0.0% | 0 | 177.9k/49.8k tok | Claude Haiku 5.5; ENTITIES GIVEN (ADR-027), two passes; train smoke |
| run_2026_11_13_0c033f | 2026-11-13 | `cfg:fffd32daa0a9` | B0 | smoke | relaxed | 76.5% | 73.0% | 0.0% | 0 | 177.9k/49.8k tok | Claude Haiku 5.5; ENTITIES GIVEN (ADR-027), two passes; train smoke |
| run_2026_11_13_0c033f | 2026-11-13 | `cfg:fffd32daa0a9` | B0 | smoke | contains | 77.5% | 74.5% | 0.0% | 0 | 177.9k/49.8k tok | Claude Haiku 5.5; ENTITIES GIVEN (ADR-027), two passes; train smoke |
| run_2026_11_13_0c033f | 2026-11-13 | `cfg:fffd32daa0a9` | B0 | smoke | exact+rel | 58.6% | 57.0% | 0.0% | 0 | 177.9k/49.8k tok | Claude Haiku 5.5; ENTITIES GIVEN (ADR-027), two passes; train smoke |
| run_2026_11_13_0c033f | 2026-11-13 | `cfg:fffd32daa0a9` | B0 | smoke | contains+rel | 59.2% | 57.6% | 0.0% | 0 | 177.9k/49.8k tok | Claude Haiku 5.5; ENTITIES GIVEN (ADR-027), two passes; train smoke |
| run_2026_11_13_2aff77 | 2026-11-13 | `cfg:cd1e73fee46f` | retry:targeted | smoke | — | — | — | — | — | 138.1k/33.8k tok | Claude Haiku 5.5; smoke check of the targeted arm (ADR-026) |
| run_2026_11_13_3317f2 | 2026-11-13 | `cfg:5d5f9610d8f4` | retry:placebo | dev | exact | 65.5% | 6.8% | — | — | 612.3k/58.6k tok | Claude Sonnet 5.5 (ADR-026 am. 1); fine-tuned detector t=0.9476 |
| run_2026_11_13_3317f2 | 2026-11-13 | `cfg:5d5f9610d8f4` | retry:placebo | dev | relaxed | 65.5% | 6.8% | — | — | 612.3k/58.6k tok | Claude Sonnet 5.5 (ADR-026 am. 1); fine-tuned detector t=0.9476 |
| run_2026_11_13_3317f2 | 2026-11-13 | `cfg:5d5f9610d8f4` | retry:placebo | dev | contains | 88.2% | 9.6% | — | — | 612.3k/58.6k tok | Claude Sonnet 5.5 (ADR-026 am. 1); fine-tuned detector t=0.9476 |
| run_2026_11_13_3317f2 | 2026-11-13 | `cfg:5d5f9610d8f4` | retry:placebo | dev | exact+rel | 60.5% | 6.3% | — | — | 612.3k/58.6k tok | Claude Sonnet 5.5 (ADR-026 am. 1); fine-tuned detector t=0.9476 |
| run_2026_11_13_3317f2 | 2026-11-13 | `cfg:5d5f9610d8f4` | retry:placebo | dev | contains+rel | 76.5% | 7.8% | — | — | 612.3k/58.6k tok | Claude Sonnet 5.5 (ADR-026 am. 1); fine-tuned detector t=0.9476 |
| run_2026_11_13_370fcf | 2026-11-13 | `cfg:f4e1dbb228ad` | B0 | dev | exact | 81.9% | 55.5% | 0.0% | 0 | 449.0k/129.4k tok | Claude Sonnet 5.5; ENTITIES GIVEN (ADR-027), one pass |
| run_2026_11_13_370fcf | 2026-11-13 | `cfg:f4e1dbb228ad` | B0 | dev | relaxed | 81.9% | 55.5% | 0.0% | 0 | 449.0k/129.4k tok | Claude Sonnet 5.5; ENTITIES GIVEN (ADR-027), one pass |
| run_2026_11_13_370fcf | 2026-11-13 | `cfg:f4e1dbb228ad` | B0 | dev | contains | 82.6% | 56.4% | 0.0% | 0 | 449.0k/129.4k tok | Claude Sonnet 5.5; ENTITIES GIVEN (ADR-027), one pass |
| run_2026_11_13_370fcf | 2026-11-13 | `cfg:f4e1dbb228ad` | B0 | dev | exact+rel | 63.9% | 43.9% | 0.0% | 0 | 449.0k/129.4k tok | Claude Sonnet 5.5; ENTITIES GIVEN (ADR-027), one pass |
| run_2026_11_13_370fcf | 2026-11-13 | `cfg:f4e1dbb228ad` | B0 | dev | contains+rel | 64.8% | 44.7% | 0.0% | 0 | 449.0k/129.4k tok | Claude Sonnet 5.5; ENTITIES GIVEN (ADR-027), one pass |
| run_2026_11_13_3dd261 | 2026-11-13 | `cfg:a870884f8bd1` | retry:targeted | dev | exact | 61.2% | 7.3% | — | — | 815.9k/76.4k tok | Claude Sonnet 5.5 (ADR-026 am. 1); fine-tuned detector t=0.9476 |
| run_2026_11_13_3dd261 | 2026-11-13 | `cfg:a870884f8bd1` | retry:targeted | dev | relaxed | 61.2% | 7.3% | — | — | 815.9k/76.4k tok | Claude Sonnet 5.5 (ADR-026 am. 1); fine-tuned detector t=0.9476 |
| run_2026_11_13_3dd261 | 2026-11-13 | `cfg:a870884f8bd1` | retry:targeted | dev | contains | 86.3% | 11.4% | — | — | 815.9k/76.4k tok | Claude Sonnet 5.5 (ADR-026 am. 1); fine-tuned detector t=0.9476 |
| run_2026_11_13_3dd261 | 2026-11-13 | `cfg:a870884f8bd1` | retry:targeted | dev | exact+rel | 55.7% | 6.6% | — | — | 815.9k/76.4k tok | Claude Sonnet 5.5 (ADR-026 am. 1); fine-tuned detector t=0.9476 |
| run_2026_11_13_3dd261 | 2026-11-13 | `cfg:a870884f8bd1` | retry:targeted | dev | contains+rel | 73.6% | 8.9% | — | — | 815.9k/76.4k tok | Claude Sonnet 5.5 (ADR-026 am. 1); fine-tuned detector t=0.9476 |
| run_2026_11_13_46f922 | 2026-11-13 | `cfg:306c428a62e8` | retry:random | dev | exact | 66.7% | 7.1% | — | — | 540.5k/91.1k tok | Claude Sonnet 5.5 (ADR-026 am. 1); fine-tuned detector t=0.9476 |
| run_2026_11_13_46f922 | 2026-11-13 | `cfg:306c428a62e8` | retry:random | dev | relaxed | 66.7% | 7.1% | — | — | 540.5k/91.1k tok | Claude Sonnet 5.5 (ADR-026 am. 1); fine-tuned detector t=0.9476 |
| run_2026_11_13_46f922 | 2026-11-13 | `cfg:306c428a62e8` | retry:random | dev | contains | 88.6% | 10.1% | — | — | 540.5k/91.1k tok | Claude Sonnet 5.5 (ADR-026 am. 1); fine-tuned detector t=0.9476 |
| run_2026_11_13_46f922 | 2026-11-13 | `cfg:306c428a62e8` | retry:random | dev | exact+rel | 60.2% | 6.5% | — | — | 540.5k/91.1k tok | Claude Sonnet 5.5 (ADR-026 am. 1); fine-tuned detector t=0.9476 |
| run_2026_11_13_46f922 | 2026-11-13 | `cfg:306c428a62e8` | retry:random | dev | contains+rel | 75.6% | 8.1% | — | — | 540.5k/91.1k tok | Claude Sonnet 5.5 (ADR-026 am. 1); fine-tuned detector t=0.9476 |
| run_2026_11_13_68cebd | 2026-11-13 | `cfg:17a54da976cd` | retry:placebo | dev | exact | 64.4% | 10.7% | — | — | — | Claude Sonnet 5.5 (ADR-026 am. 1); fine-tuned detector t=0.5 |
| run_2026_11_13_68cebd | 2026-11-13 | `cfg:17a54da976cd` | retry:placebo | dev | relaxed | 64.4% | 10.7% | — | — | — | Claude Sonnet 5.5 (ADR-026 am. 1); fine-tuned detector t=0.5 |
| run_2026_11_13_68cebd | 2026-11-13 | `cfg:17a54da976cd` | retry:placebo | dev | contains | 86.4% | 15.8% | — | — | — | Claude Sonnet 5.5 (ADR-026 am. 1); fine-tuned detector t=0.5 |
| run_2026_11_13_68cebd | 2026-11-13 | `cfg:17a54da976cd` | retry:placebo | dev | exact+rel | 55.0% | 9.1% | — | — | — | Claude Sonnet 5.5 (ADR-026 am. 1); fine-tuned detector t=0.5 |
| run_2026_11_13_68cebd | 2026-11-13 | `cfg:17a54da976cd` | retry:placebo | dev | contains+rel | 67.0% | 11.5% | — | — | — | Claude Sonnet 5.5 (ADR-026 am. 1); fine-tuned detector t=0.5 |
| run_2026_11_13_7ded40 | 2026-11-13 | `cfg:dfee5b2fcf3f` | retry:random | dev | exact | 40.9% | 9.0% | — | — | 7.1k/1.4k tok | Claude Haiku 5.5 (ADR-026); fine-tuned detector t=0.5 |
| run_2026_11_13_7ded40 | 2026-11-13 | `cfg:dfee5b2fcf3f` | retry:random | dev | relaxed | 41.0% | 9.0% | — | — | 7.1k/1.4k tok | Claude Haiku 5.5 (ADR-026); fine-tuned detector t=0.5 |
| run_2026_11_13_7ded40 | 2026-11-13 | `cfg:dfee5b2fcf3f` | retry:random | dev | contains | 69.6% | 16.3% | — | — | 7.1k/1.4k tok | Claude Haiku 5.5 (ADR-026); fine-tuned detector t=0.5 |
| run_2026_11_13_7ded40 | 2026-11-13 | `cfg:dfee5b2fcf3f` | retry:random | dev | exact+rel | 31.0% | 7.0% | — | — | 7.1k/1.4k tok | Claude Haiku 5.5 (ADR-026); fine-tuned detector t=0.5 |
| run_2026_11_13_7ded40 | 2026-11-13 | `cfg:dfee5b2fcf3f` | retry:random | dev | contains+rel | 48.1% | 11.3% | — | — | 7.1k/1.4k tok | Claude Haiku 5.5 (ADR-026); fine-tuned detector t=0.5 |
| run_2026_11_13_7f0324 | 2026-11-13 | `cfg:1b6a5a475839` | B0 | dev | exact | 37.6% | 10.4% | 0.0% | 0 | — | Claude Haiku 5.5; extract.v2 end-to-end (ADR-026) |
| run_2026_11_13_7f0324 | 2026-11-13 | `cfg:1b6a5a475839` | B0 | dev | relaxed | 37.7% | 10.4% | 0.0% | 0 | — | Claude Haiku 5.5; extract.v2 end-to-end (ADR-026) |
| run_2026_11_13_7f0324 | 2026-11-13 | `cfg:1b6a5a475839` | B0 | dev | contains | 65.5% | 19.6% | 0.0% | 0 | — | Claude Haiku 5.5; extract.v2 end-to-end (ADR-026) |
| run_2026_11_13_7f0324 | 2026-11-13 | `cfg:1b6a5a475839` | B0 | dev | exact+rel | 27.6% | 7.8% | 0.0% | 0 | — | Claude Haiku 5.5; extract.v2 end-to-end (ADR-026) |
| run_2026_11_13_7f0324 | 2026-11-13 | `cfg:1b6a5a475839` | B0 | dev | contains+rel | 42.7% | 12.6% | 0.0% | 0 | — | Claude Haiku 5.5; extract.v2 end-to-end (ADR-026) |
| run_2026_11_13_99a0b0 | 2026-11-13 | `cfg:1f770f20988f` | B0 | dev | exact | 60.3% | 13.8% | 0.0% | 0 | — | Claude Sonnet 5.5; extract.v2 end-to-end; all 100 calls replayed from the arms' cache |
| run_2026_11_13_99a0b0 | 2026-11-13 | `cfg:1f770f20988f` | B0 | dev | relaxed | 60.3% | 13.8% | 0.0% | 0 | — | Claude Sonnet 5.5; extract.v2 end-to-end; all 100 calls replayed from the arms' cache |
| run_2026_11_13_99a0b0 | 2026-11-13 | `cfg:1f770f20988f` | B0 | dev | contains | 80.9% | 20.6% | 0.0% | 0 | — | Claude Sonnet 5.5; extract.v2 end-to-end; all 100 calls replayed from the arms' cache |
| run_2026_11_13_99a0b0 | 2026-11-13 | `cfg:1f770f20988f` | B0 | dev | exact+rel | 48.5% | 11.1% | 0.0% | 0 | — | Claude Sonnet 5.5; extract.v2 end-to-end; all 100 calls replayed from the arms' cache |
| run_2026_11_13_99a0b0 | 2026-11-13 | `cfg:1f770f20988f` | B0 | dev | contains+rel | 61.5% | 14.9% | 0.0% | 0 | — | Claude Sonnet 5.5; extract.v2 end-to-end; all 100 calls replayed from the arms' cache |
| run_2026_11_13_a8391b | 2026-11-13 | `cfg:5a217a1b2dd8` | retry:random | dev | exact | 45.3% | 5.7% | — | — | 1116.0k/284.3k tok | Claude Haiku 5.5; fine-tuned detector t=0.9476 (ADR-026) |
| run_2026_11_13_a8391b | 2026-11-13 | `cfg:5a217a1b2dd8` | retry:random | dev | relaxed | 45.6% | 5.7% | — | — | 1116.0k/284.3k tok | Claude Haiku 5.5; fine-tuned detector t=0.9476 (ADR-026) |
| run_2026_11_13_a8391b | 2026-11-13 | `cfg:5a217a1b2dd8` | retry:random | dev | contains | 73.6% | 10.3% | — | — | 1116.0k/284.3k tok | Claude Haiku 5.5; fine-tuned detector t=0.9476 (ADR-026) |
| run_2026_11_13_a8391b | 2026-11-13 | `cfg:5a217a1b2dd8` | retry:random | dev | exact+rel | 34.9% | 4.5% | — | — | 1116.0k/284.3k tok | Claude Haiku 5.5; fine-tuned detector t=0.9476 (ADR-026) |
| run_2026_11_13_a8391b | 2026-11-13 | `cfg:5a217a1b2dd8` | retry:random | dev | contains+rel | 52.3% | 7.1% | — | — | 1116.0k/284.3k tok | Claude Haiku 5.5; fine-tuned detector t=0.9476 (ADR-026) |
| run_2026_11_13_ad2bcd | 2026-11-13 | `cfg:8d7821fe7e1d` | retry:placebo | dev | exact | 46.4% | 5.5% | — | — | 877.5k/344.9k tok | Claude Haiku 5.5; fine-tuned detector t=0.9476 (ADR-026) |
| run_2026_11_13_ad2bcd | 2026-11-13 | `cfg:8d7821fe7e1d` | retry:placebo | dev | relaxed | 46.7% | 5.5% | — | — | 877.5k/344.9k tok | Claude Haiku 5.5; fine-tuned detector t=0.9476 (ADR-026) |
| run_2026_11_13_ad2bcd | 2026-11-13 | `cfg:8d7821fe7e1d` | retry:placebo | dev | contains | 76.8% | 9.7% | — | — | 877.5k/344.9k tok | Claude Haiku 5.5; fine-tuned detector t=0.9476 (ADR-026) |
| run_2026_11_13_ad2bcd | 2026-11-13 | `cfg:8d7821fe7e1d` | retry:placebo | dev | exact+rel | 37.0% | 4.5% | — | — | 877.5k/344.9k tok | Claude Haiku 5.5; fine-tuned detector t=0.9476 (ADR-026) |
| run_2026_11_13_ad2bcd | 2026-11-13 | `cfg:8d7821fe7e1d` | retry:placebo | dev | contains+rel | 55.8% | 6.7% | — | — | 877.5k/344.9k tok | Claude Haiku 5.5; fine-tuned detector t=0.9476 (ADR-026) |
| run_2026_11_13_b0feb9 | 2026-11-13 | `cfg:f1037db78cbb` | B0 | dev | exact | 80.8% | 48.4% | 0.1% | 0 | 449.0k/134.5k tok | Claude Haiku 5.5; ENTITIES GIVEN (ADR-027), one pass |
| run_2026_11_13_b0feb9 | 2026-11-13 | `cfg:f1037db78cbb` | B0 | dev | relaxed | 80.7% | 48.4% | 0.1% | 0 | 449.0k/134.5k tok | Claude Haiku 5.5; ENTITIES GIVEN (ADR-027), one pass |
| run_2026_11_13_b0feb9 | 2026-11-13 | `cfg:f1037db78cbb` | B0 | dev | contains | 82.0% | 50.6% | 0.1% | 0 | 449.0k/134.5k tok | Claude Haiku 5.5; ENTITIES GIVEN (ADR-027), one pass |
| run_2026_11_13_b0feb9 | 2026-11-13 | `cfg:f1037db78cbb` | B0 | dev | exact+rel | 58.9% | 36.4% | 0.1% | 0 | 449.0k/134.5k tok | Claude Haiku 5.5; ENTITIES GIVEN (ADR-027), one pass |
| run_2026_11_13_b0feb9 | 2026-11-13 | `cfg:f1037db78cbb` | B0 | dev | contains+rel | 60.6% | 38.5% | 0.1% | 0 | 449.0k/134.5k tok | Claude Haiku 5.5; ENTITIES GIVEN (ADR-027), one pass |
| run_2026_11_13_b35425 | 2026-11-13 | `cfg:fa845e870af1` | B0 | smoke | exact | 75.6% | 55.8% | 0.0% | 0 | 216.9k/52.0k tok | Claude Haiku 5.5; ENTITIES GIVEN (ADR-027), one pass; train smoke |
| run_2026_11_13_b35425 | 2026-11-13 | `cfg:fa845e870af1` | B0 | smoke | relaxed | 75.6% | 55.8% | 0.0% | 0 | 216.9k/52.0k tok | Claude Haiku 5.5; ENTITIES GIVEN (ADR-027), one pass; train smoke |
| run_2026_11_13_b35425 | 2026-11-13 | `cfg:fa845e870af1` | B0 | smoke | contains | 76.9% | 57.9% | 0.0% | 0 | 216.9k/52.0k tok | Claude Haiku 5.5; ENTITIES GIVEN (ADR-027), one pass; train smoke |
| run_2026_11_13_b35425 | 2026-11-13 | `cfg:fa845e870af1` | B0 | smoke | exact+rel | 57.9% | 44.2% | 0.0% | 0 | 216.9k/52.0k tok | Claude Haiku 5.5; ENTITIES GIVEN (ADR-027), one pass; train smoke |
| run_2026_11_13_b35425 | 2026-11-13 | `cfg:fa845e870af1` | B0 | smoke | contains+rel | 58.8% | 45.5% | 0.0% | 0 | 216.9k/52.0k tok | Claude Haiku 5.5; ENTITIES GIVEN (ADR-027), one pass; train smoke |
| run_2026_11_13_b8027d | 2026-11-13 | `cfg:70bbd7f26b77` | retry:random | dev | exact | 64.6% | 11.1% | — | — | 5.2k/1.0k tok | Claude Sonnet 5.5 (ADR-026 am. 1); fine-tuned detector t=0.5 |
| run_2026_11_13_b8027d | 2026-11-13 | `cfg:70bbd7f26b77` | retry:random | dev | relaxed | 64.6% | 11.1% | — | — | 5.2k/1.0k tok | Claude Sonnet 5.5 (ADR-026 am. 1); fine-tuned detector t=0.5 |
| run_2026_11_13_b8027d | 2026-11-13 | `cfg:70bbd7f26b77` | retry:random | dev | contains | 86.4% | 16.3% | — | — | 5.2k/1.0k tok | Claude Sonnet 5.5 (ADR-026 am. 1); fine-tuned detector t=0.5 |
| run_2026_11_13_b8027d | 2026-11-13 | `cfg:70bbd7f26b77` | retry:random | dev | exact+rel | 55.1% | 9.5% | — | — | 5.2k/1.0k tok | Claude Sonnet 5.5 (ADR-026 am. 1); fine-tuned detector t=0.5 |
| run_2026_11_13_b8027d | 2026-11-13 | `cfg:70bbd7f26b77` | retry:random | dev | contains+rel | 68.2% | 12.1% | — | — | 5.2k/1.0k tok | Claude Sonnet 5.5 (ADR-026 am. 1); fine-tuned detector t=0.5 |
| run_2026_11_13_c9fe7d | 2026-11-13 | `cfg:3e667870c83c` | retry:targeted | dev | exact | 41.2% | 5.7% | — | — | 943.5k/232.7k tok | Claude Haiku 5.5; fine-tuned detector t=0.9476 (ADR-026) |
| run_2026_11_13_c9fe7d | 2026-11-13 | `cfg:3e667870c83c` | retry:targeted | dev | relaxed | 41.5% | 5.7% | — | — | 943.5k/232.7k tok | Claude Haiku 5.5; fine-tuned detector t=0.9476 (ADR-026) |
| run_2026_11_13_c9fe7d | 2026-11-13 | `cfg:3e667870c83c` | retry:targeted | dev | contains | 75.6% | 11.1% | — | — | 943.5k/232.7k tok | Claude Haiku 5.5; fine-tuned detector t=0.9476 (ADR-026) |
| run_2026_11_13_c9fe7d | 2026-11-13 | `cfg:3e667870c83c` | retry:targeted | dev | exact+rel | 33.5% | 4.7% | — | — | 943.5k/232.7k tok | Claude Haiku 5.5; fine-tuned detector t=0.9476 (ADR-026) |
| run_2026_11_13_c9fe7d | 2026-11-13 | `cfg:3e667870c83c` | retry:targeted | dev | contains+rel | 54.7% | 7.8% | — | — | 943.5k/232.7k tok | Claude Haiku 5.5; fine-tuned detector t=0.9476 (ADR-026) |
| run_2026_11_13_d1ba8d | 2026-11-13 | `cfg:76e6b43a3f0b` | retry:targeted | dev | exact | 57.0% | 11.3% | — | — | 291.8k/22.8k tok | Claude Sonnet 5.5 (ADR-026 am. 1); fine-tuned detector t=0.5 |
| run_2026_11_13_d1ba8d | 2026-11-13 | `cfg:76e6b43a3f0b` | retry:targeted | dev | relaxed | 57.0% | 11.3% | — | — | 291.8k/22.8k tok | Claude Sonnet 5.5 (ADR-026 am. 1); fine-tuned detector t=0.5 |
| run_2026_11_13_d1ba8d | 2026-11-13 | `cfg:76e6b43a3f0b` | retry:targeted | dev | contains | 84.3% | 18.3% | — | — | 291.8k/22.8k tok | Claude Sonnet 5.5 (ADR-026 am. 1); fine-tuned detector t=0.5 |
| run_2026_11_13_d1ba8d | 2026-11-13 | `cfg:76e6b43a3f0b` | retry:targeted | dev | exact+rel | 48.9% | 9.6% | — | — | 291.8k/22.8k tok | Claude Sonnet 5.5 (ADR-026 am. 1); fine-tuned detector t=0.5 |
| run_2026_11_13_d1ba8d | 2026-11-13 | `cfg:76e6b43a3f0b` | retry:targeted | dev | contains+rel | 63.6% | 13.1% | — | — | 291.8k/22.8k tok | Claude Sonnet 5.5 (ADR-026 am. 1); fine-tuned detector t=0.5 |
| run_2026_11_13_d63d76 | 2026-11-13 | `cfg:37ea760c6e11` | retry:placebo | dev | exact | 39.7% | 8.3% | — | — | — | Claude Haiku 5.5 (ADR-026); fine-tuned detector t=0.5 |
| run_2026_11_13_d63d76 | 2026-11-13 | `cfg:37ea760c6e11` | retry:placebo | dev | relaxed | 39.9% | 8.3% | — | — | — | Claude Haiku 5.5 (ADR-026); fine-tuned detector t=0.5 |
| run_2026_11_13_d63d76 | 2026-11-13 | `cfg:37ea760c6e11` | retry:placebo | dev | contains | 70.3% | 15.4% | — | — | — | Claude Haiku 5.5 (ADR-026); fine-tuned detector t=0.5 |
| run_2026_11_13_d63d76 | 2026-11-13 | `cfg:37ea760c6e11` | retry:placebo | dev | exact+rel | 30.5% | 6.5% | — | — | — | Claude Haiku 5.5 (ADR-026); fine-tuned detector t=0.5 |
| run_2026_11_13_d63d76 | 2026-11-13 | `cfg:37ea760c6e11` | retry:placebo | dev | contains+rel | 49.0% | 10.6% | — | — | — | Claude Haiku 5.5 (ADR-026); fine-tuned detector t=0.5 |
| run_2026_11_13_fa7de7 | 2026-11-13 | `cfg:1dd6ab65e1fb` | B0 | dev | exact | 79.5% | 62.5% | 0.1% | 0 | 383.9k/143.4k tok | Claude Haiku 5.5; ENTITIES GIVEN (ADR-027), two passes |
| run_2026_11_13_fa7de7 | 2026-11-13 | `cfg:1dd6ab65e1fb` | B0 | dev | relaxed | 79.4% | 62.5% | 0.1% | 0 | 383.9k/143.4k tok | Claude Haiku 5.5; ENTITIES GIVEN (ADR-027), two passes |
| run_2026_11_13_fa7de7 | 2026-11-13 | `cfg:1dd6ab65e1fb` | B0 | dev | contains | 80.9% | 64.9% | 0.1% | 0 | 383.9k/143.4k tok | Claude Haiku 5.5; ENTITIES GIVEN (ADR-027), two passes |
| run_2026_11_13_fa7de7 | 2026-11-13 | `cfg:1dd6ab65e1fb` | B0 | dev | exact+rel | 58.4% | 46.9% | 0.1% | 0 | 383.9k/143.4k tok | Claude Haiku 5.5; ENTITIES GIVEN (ADR-027), two passes |
| run_2026_11_13_fa7de7 | 2026-11-13 | `cfg:1dd6ab65e1fb` | B0 | dev | contains+rel | 59.8% | 48.8% | 0.1% | 0 | 383.9k/143.4k tok | Claude Haiku 5.5; ENTITIES GIVEN (ADR-027), two passes |
| run_2026_11_13_fa9666 | 2026-11-13 | `cfg:b659308e6f2a` | B0 | dev | exact | 77.1% | 66.7% | 0.0% | 0 | 385.0k/45.1k tok | Claude Sonnet 5.5; ENTITIES GIVEN (ADR-027), two passes |
| run_2026_11_13_fa9666 | 2026-11-13 | `cfg:b659308e6f2a` | B0 | dev | relaxed | 77.1% | 66.7% | 0.0% | 0 | 385.0k/45.1k tok | Claude Sonnet 5.5; ENTITIES GIVEN (ADR-027), two passes |
| run_2026_11_13_fa9666 | 2026-11-13 | `cfg:b659308e6f2a` | B0 | dev | contains | 78.1% | 67.6% | 0.0% | 0 | 385.0k/45.1k tok | Claude Sonnet 5.5; ENTITIES GIVEN (ADR-027), two passes |
| run_2026_11_13_fa9666 | 2026-11-13 | `cfg:b659308e6f2a` | B0 | dev | exact+rel | 59.8% | 52.3% | 0.0% | 0 | 385.0k/45.1k tok | Claude Sonnet 5.5; ENTITIES GIVEN (ADR-027), two passes |
| run_2026_11_13_fa9666 | 2026-11-13 | `cfg:b659308e6f2a` | B0 | dev | contains+rel | 60.7% | 52.9% | 0.0% | 0 | 385.0k/45.1k tok | Claude Sonnet 5.5; ENTITIES GIVEN (ADR-027), two passes |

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
| Fine-tuned detector, offline on `dev` | | PubMedBERT fine-tuned on distant labels (Kaggle, `bf48cb3`) ranks B0 first-try triples at AUROC 0.627 [0.549, 0.701] vs zero-shot 0.478; paired gain +0.149 [0.073, 0.228]. Rescored 2026-11-13 from the local checkpoint, which reproduces every number in `tab:detector`. Youden threshold on `val_llm` = 0.9476. Offline rescoring only: not yet run inside the loop. File: `runs/detector_eval_distant_local.json`. | dev triples of `run_2026_09_21_dc7bbb`, `_46af21` and the five retry runs | **done** |
| Detector relabel, ADR-025 | | Added after the test freeze, not pre-specified. Only Qwen3-30B labelled the full train set (5,511 pos pairs; 2,832 changed). gpt-oss and Haiku labelled only the 52-pair pilot, so the 2-of-3 vote never ran. Retrained on Qwen labels, PubMedBERT got **worse** on every dev population: 0.590 vs 0.627 (B0 first try), 0.599 vs 0.630 (targeted kept), 0.562 vs 0.685 (recovered). The three seeds do not overlap (0.561–0.590 vs 0.619–0.627). ADR-025 rejected; the distant-label detector stays. File: `runs/detector_eval_qwen_labels.json`. | Kaggle kernel `verikg-detector-train`, run 2026-11-11 | **rejected** |
| Switch to Claude Haiku 5.5, ADR-026 | | From 2026-11-13 the remaining runs use `claude-haiku-5-5` on donated credits, which end 2026-11-15. All arms and B0 are rerun on Claude, so no Claude number is compared with a gpt-oss number (D-01). Smoke check (targeted arm, fine-tuned detector at t=0.9476, k=3): 50 passages, 0 refused, 0 malformed, 127 first-try candidates, 76 failed, 8 recovered, 59 accepted, 201 retries. Terminations: budget_exhausted 43, oscillation 12, accepted 8, declined 5, duplicate_request 5, no_change 3. Cost: 255 Claude calls, about $0.10. An earlier smoke attempt (`run_2026_11_13_f37442`) crashed on one refused call; that crash is fixed (refusals are now recorded, not raised). The same passage was answered normally on the rerun. | `run_2026_11_13_2aff77` | **smoke passed**; dev arms done (next row) |
| Claude dev arms, cross-model check | | The same three arms on Claude Haiku 5.5 (fine-tuned detector at t=0.9476, k=3). 100 passages, 0 refused, 0 malformed, 326 first-try triples, 196 failed. **Recovered: targeted 31, random 19, placebo 8. Same order as on gpt-oss.** McNemar: targeted vs placebo p=0.0001, random vs placebo p=0.043, targeted vs random p=0.088 (not significant). Unlike gpt-oss, targeted is not cheaper here: 490 retry calls vs 334 for random (difference +156 [+109, +200]); the token difference, +96,039 [−17,154, +200,332], is not significant. **The loop does not make a better graph on dev:** pair F1 is 10.0 (targeted), 10.1 (random), 9.9 (placebo) against 16.3 [12.9, 19.9] for B0. Recall falls from 10.4% to 5.7%. Precision rises from 37.6% to 41.2–46.4%, but the intervals overlap. 61 of the 196 rejected first-try triples match gold, so the checks throw away correct triples. One passage (`psg:pubmed:1671881:0`) has a different first-try answer in each arm. The three arms started in the same second, so they most likely raced on the response cache for it; 194 of the 196 failures still pair up. | `run_2026_11_13_c9fe7d` (targeted), `run_2026_11_13_a8391b` (random), `run_2026_11_13_ad2bcd` (placebo), `run_2026_11_13_7f0324` (B0), `runs/paired_claude_dev.json` | **done** (dev only) |
| Entities-given extractor, ADR-027 | | A new extraction setting: the prompt is given every annotated entity of the passage (never the relations), uses BioRED's eight relation types, and a second call asks what the first one missed. Claude Haiku 5.5, no detector, no verifier, no retry. **Every number here is "entities given" and is not comparable with an end-to-end number.** Dev, one pass: P 80.8%, R 48.4%, pair F1 60.5% [54.8, 66.2]. **Dev, two passes: P 79.5%, R 62.5%, pair F1 70.0% [65.9, 73.9]** (949 triples, 228 from the second pass, 0 refused, 0 malformed). With the relation type required: F1 45.0% and 52.0%. For scale: end-to-end B0 on the same model scores 16.3%, and a no-model baseline that proposes every allowed type pair from the entity list scores 31.0% (P 18.3%, R 100%). Prompts were tuned on the 50 train smoke abstracts only (one pass 64.2%, two passes 74.7%); dev was scored once per configuration. A no-model type-pair filter (scratch script, not in the pipeline) lifts two-pass dev F1 to 70.9% with no recall loss. Not run with the checks or the retry loop: the constraints and retry prompts still use the v2 vocabulary. | `run_2026_11_13_b35425`, `run_2026_11_13_0c033f` (train smoke), `run_2026_11_13_b0feb9`, `run_2026_11_13_fa7de7` (dev) | **done** on dev; test not touched |
| Claude Sonnet 5.5 dev arms, ADR-026 amendment 1 | | The same configs as the Haiku rows above, with only `llm.model_id` changed (checked by diffing every composed config against its Haiku twin). Its own set: no Sonnet number is compared with a Haiku number as one result (D-01). 100 passages, 0 refused, 0 malformed, 262 first-try triples, 148 failed; the first try is identical in all three arms. **Recovered: targeted 26, random 9, placebo 5. Same order as on gpt-oss and Haiku.** McNemar: **targeted vs random p=0.00049** (on Haiku p=0.088, not significant), targeted vs placebo p=5.7e-06, random vs placebo p=0.39. Targeted costs more: 369 retry calls vs 211 for random (difference +158 [+123, +194]); tokens +129,237 [+62,983, +196,049]. **The loop still does not make a better graph:** pair F1 is 13.1 [9.8, 16.9] (targeted), 12.9 (random), 12.3 (placebo) against 22.4 [18.4, 27.0] for B0. Recall falls from 13.8% to 6.8–7.3%. Precision rises from 60.3% to 61.2–66.7%, but the intervals overlap. 83 of the 148 rejected first-try triples match gold. Entities given (ADR-027 setting, not comparable with end-to-end): one pass P 81.9%, R 55.5%, pair F1 66.1% [60.4, 71.6]; two passes P 77.1%, R 66.7%, **pair F1 71.5% [67.0, 75.8]** (Haiku 60.5% and 70.0%). With the relation type required: 52.1% and 55.8%. Sonnet B0 made no new calls (all 100 answers replayed from the arms' cache); the two-pass run replayed its first pass. Cost of the six runs about $10 at $2 / $10 per million tokens. | `run_2026_11_13_3dd261` (targeted), `run_2026_11_13_46f922` (random), `run_2026_11_13_3317f2` (placebo), `run_2026_11_13_99a0b0` (B0), `run_2026_11_13_370fcf`, `run_2026_11_13_fa9666` (entities given), `runs/paired_sonnet_dev.json` | **done** (dev only) |
| Detector threshold 0.5, retry arms on dev (Sonnet 5.5 and Haiku 5.5) | | The same configs as the two rows above, with only `detect.threshold` changed from 0.9476 to 0.5 (checked by diffing every composed config against its t=0.9476 twin). Why: an offline replay of the first try (no API calls) showed every threshold above 0 lowers first-try F1 (Sonnet 21.9 at t=0, 18.0 at t=0.5, 11.9 at t=0.9476), so the old threshold rejected many correct triples. The first try is identical across arms (replayed from cache). **Sonnet: 77 failed first try (was 148); recovered targeted 46, random 13, placebo 6.** McNemar targeted vs random p=1.0e-08, targeted vs placebo p=1.8e-12. **Haiku: 94 failed (was 196); recovered targeted 40, random 27, placebo 7.** Targeted vs random p=0.041, targeted vs placebo p=2.3e-10. Targeted costs more calls (Sonnet +59 [+37, +83], Haiku +65 [+36, +99]); the token difference is not significant on either model. **F1 rises 4 to 6 points in every arm, but the loop still does not beat B0, and targeted is no better than random on F1.** Sonnet pair F1: targeted 18.8 [15.1, 23.3], random 19.0 [15.1, 23.5], placebo 18.3 [14.6, 22.9]; B0 22.4 [18.4, 27.0]. Haiku: 14.4 [11.2, 18.2], 14.8 [11.4, 18.8], 13.7 [10.4, 17.6]; B0 16.3 [12.9, 19.9]. Targeted's extra recoveries are less often correct: on Sonnet only 12 of its 46 accepted triples match gold (random 8 of 13), and its pair precision is 57.0% against 64.6% for random. In 12 of the 46 the rejected triple matched gold and the edit lost the match; only 1 went from wrong to right (Haiku targeted: 9 lost, 4 gained; 8 of 40 accepted match). 38 of the 77 rejected Sonnet triples (27 of 94 on Haiku) match gold, so the detector still rejects many correct triples at t=0.5. The retry loop adds 0.1 to 1.2 F1 points over the first try at t=0.5 (offline 18.0 Sonnet, 13.6 Haiku). Cost at most about $3 (some retry prompts replayed from cache). | `run_2026_11_13_d1ba8d`, `run_2026_11_13_b8027d`, `run_2026_11_13_68cebd` (Sonnet), `run_2026_11_13_09e985`, `run_2026_11_13_7ded40`, `run_2026_11_13_d63d76` (Haiku), `runs/paired_threshold05.json` | **done** (dev only) |
