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

<!-- END GENERATED -->

## Conventions

- `system` is the config ID: `B0`–`B3`, `A0`–`A4`, `A4-random`.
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
| _(copy from §6)_ | | | | pending |
