# VeriKG — Mid-Semester Review 1 report

**Gate:** M4, Mid-Semester Review 1 (Master Guide §6.6)
**Results as of:** 2026-09-23 (all three retry arms finished on `dev`)
**Report written:** 2026-11-11. Section 9 adds what changed after the review.

Every number here comes from a run in `runs/`. The run IDs are in [Sources](#sources).

---

## 1. Summary

- The full VeriKG loop runs end to end on the 100-passage `dev` set. Every part is
  real: a real model, a real detector and a real verifier. Nothing is a stand-in.
- **Targeted retry does not give a better graph than random retry.** F1 is 12.7%
  against 12.6%. That is a tie.
- **Targeted retry gives the same graph for less model time.** It repairs the same
  20 of 27 failures in 32 calls. Random retry needs 45 calls.
- **The reason code is what makes a retry work.** A retry told only "this was
  rejected" repairs 5 of 27. A retry told *why* repairs 20 of 27.
- **The zero-shot detector does nothing useful.** No threshold improves F1. This is
  a negative result, and we report it as one.

## 2. The gate and our status

The M4 criterion, from Master Guide §6.6: *"full loop runs end-to-end on `dev`;
targeted retry beats untargeted resampling on `dev`; Review-1 report submitted."*

| Criterion | Status |
|---|---|
| Full loop runs end to end on `dev` | **Met.** All three retry arms complete |
| Targeted beats untargeted on `dev` | **Met on cost, not on quality.** Same repairs, 29% fewer calls. F1 is tied |
| Reason codes beat a bare failure notice | **Met.** 20 of 27 repaired against 5 of 27 |
| Review-1 report | This document |

## 3. What the system is

VeriKG extracts knowledge-graph triples from biomedical abstracts. It checks each
triple, and retries the ones that fail.

| Part | What it does | Status at the review |
|---|---|---|
| Extractor | Reads a passage and writes triples, each with the text span it came from | Groq `gpt-oss-120b`, free tier, prompt `extract.v2.md` |
| Detector | Asks: does the span really support this triple? | DeBERTa NLI, zero-shot. Tuned threshold 0.0 |
| Verifier | Checks entity types and relation rules (SHACL style) | Rejects 27 of 321 first tries |
| Targeted retry (A4) | Re-asks the model and says *why* the triple failed | Budget 3 retries |
| Random retry (A4-random) | Re-asks with no reason. The control | Same budget |
| Placebo retry (A4-placebo) | Says only "this was rejected". The second control | Same budget |
| Cache and resume | Stores every model answer on disk | A control run finished on 1 API call and 144 cache hits |

## 4. How we measured

- **Data:** BioRED. `dev` is 100 passages. The `test` split is frozen and was not
  touched before the review.
- **Model:** one model for every run, pinned by exact version (decision D-01).
- **Metrics:** pair precision and relation recall under the exact matcher. `+rel F1`
  also needs the relation name to be right.
- **Intervals:** 95% bootstrap over passages, 1,000 resamples, seed 20260901. All
  arms share one set of draws, so the differences between arms are paired.
- **Kept triples only.** Each system is scored on the triples it keeps, not on every
  attempt.

## 5. Results

### 5.1 The ablation ladder (`dev`, threshold 0.0)

| Arm | Kept | Precision | Recall | F1 | +rel F1 |
|---|---|---|---|---|---|
| A0 extraction only (= B0) | 321 | 37.6% | 10.5% | 16.4% | 12.2% |
| A1 + hallucination detection | 321 | 37.6% | 10.5% | 16.4% | 12.2% |
| A2 + schema verification | 294 | 39.7% | 10.1% | 16.1% | 12.4% |
| A3 + both, no retry | 294 | 39.7% | 10.1% | 16.1% | 12.4% |
| **A4 targeted retry** | 314 | 38.1% | 10.4% | 16.4% | **12.7%** |
| A4-random control | 314 | 38.1% | 10.4% | 16.4% | 12.6% |
| A4-placebo control | 299 | 39.4% | 10.2% | 16.3% | 12.6% |

- Every interval overlaps every other. No arm is better on these aggregate numbers.
- A0 and A1 are identical. So are A2 and A3. At its tuned threshold the detector
  rejects nothing.
- A0 to A3 were rebuilt offline from one run's first-try verdicts
  (`scripts/score_ablations.py`). Only the A4 arms needed new model calls.

### 5.2 Where the retry arms differ: the repair itself

All three arms face the same 27 failures with the same budget.

| Arm | What the retry is told | Retry calls | Repaired | Retries per failure |
|---|---|---|---|---|
| A4 targeted | the reason code | **32** | **20 / 27** | **1.19** |
| A4-random | nothing; resample | 45 | 20 / 27 | 1.67 |
| A4-placebo | only "this was rejected" | 64 | 5 / 27 | 2.37 |

- **A bare failure notice traps the model.** In the placebo arm, 16 of 27 chains end
  with no change or with the budget used up.
- **The reason code turns the retry into a repair, at the lowest cost.** Targeted
  reaches the same 20 repairs as random, with 29% fewer calls.
- **Caution:** n = 27. These are counts, not a significance test.

### 5.3 Why targeted and random tie: too few failures

| Detector threshold | First-try failures | Retry calls (targeted / random) | Repaired (targeted / random) |
|---|---|---|---|
| 0.5 | 88 | 161 / 173 | 29 / 42 |
| **0.0 (tuned)** | **27** | 32 / 45 | **20 / 20** |

Tuning the detector removed most of the failures the retry loop exists to repair.
With 27 failures, the comparison has too little room to show a difference.

### 5.4 The detector: no threshold helps

| Threshold | Kept | +rel P | +rel R | +rel F1 |
|---|---|---|---|---|
| 0.0 | 294 | 30.9% | 7.8% | **12.4%** |
| 0.05 | 250 | 34.3% | 7.3% | 12.1% |
| 0.5 | 233 | 33.8% | 6.7% | 11.2% |
| 0.9 | 223 | 34.4% | 6.5% | 11.0% |
| 0.99 | 113 | 30.1% | 2.9% | 5.3% |

F1 falls as the threshold rises. Every setting loses more recall than it gains in
precision. Zero-shot NLI cannot tell grounded triples from ungrounded ones here.

## 6. Problems we found and fixed

- **A silent prompt mistake.** The base config still pointed at the old prompt
  (`extract.v1.md`). Two runs used it and scored 21.9% against 38.0%. We excluded
  both runs and made `extract.v2.md` the default.
- **The verifier and the prompts used different word lists.** This made the verifier
  reject almost everything. Fixed, with a test that stops it coming back.
- **The scorer counted rejected attempts too.** This hid a drop in recall. Fixed
  before any number was reported.

## 7. Changes from the original plan

| Planned | What we did | Why |
|---|---|---|
| Paid API model | Free tiers only (Groq) | Zero budget |
| Two domains (biomedical and Wikidata) | Biomedical only | Not enough time; ADR-017 lists it as the first cut |
| Baselines B1–B3 | B0 only, plus the A4-random and A4-placebo controls | The controls answer the main question directly |
| A0–A3 as separate runs | Rebuilt offline from one run | Same answer, no extra model calls |
| Dashboard, review queue, review-time study | Cut | Not on the path to the main result (ADR-013) |
| Fine-tuned detector | Zero-shot at the review | Fine-tuned later; see §9 |

These belong in the paper's limitations.

## 8. What we do not claim

- That targeted retry gives a better graph than random retry. F1 is tied.
- Significance for any count in §5.2. n = 27.
- That the detector helps.
- Any "hallucinations reduced by X%". There is no human-labelled rate yet.
- Any number from the two old-prompt runs, or from smoke or stub runs.

## 9. Since the review (added 2026-11-11)

- **Frozen test split, touch 1 of 2 (2026-10-22).** The dev result held:
  - Targeted and random each repair 14 of 30 failures (McNemar p = 1).
  - Targeted uses about half the tokens per repair: 3,734 against 7,391.
  - Both beat placebo, which repairs 4 of 30.
  - Exact F1 is 19.4–19.9% in every arm, against B0 at 19.9%. No quality difference.
- **Fine-tuned detector.** Two detectors were trained on a free Kaggle GPU. On B0's
  first-try dev triples, PubMedBERT ranks at AUROC 0.627 and DeBERTa at 0.565.
  Zero-shot is 0.478. Better than zero-shot, but still a weak ranker.
- **Tried and dropped: better training labels for the detector (ADR-025).** Qwen3-30B
  relabelled the training pairs. Retrained on those labels, PubMedBERT got worse:
  0.590 against 0.627. The planned 2-of-3 vote was not finished. Added after the
  test freeze, and reported that way.
- **Remaining:** run the fine-tuned detector inside the loop on dev, then test
  touch 2 of 2 with it, then the paper.

## Sources

| Claim | Run |
|---|---|
| B0 / A0, prompt v2 | `run_2026_09_21_dc7bbb` |
| A4 targeted, threshold 0.5 | `run_2026_09_21_ce3aba` |
| A4-random, threshold 0.5 | `run_2026_09_21_842e0b` |
| A4 targeted, threshold 0.0 | `run_2026_09_21_46af21` |
| A4-random, threshold 0.0 | `run_2026_09_23_8ef2d8` |
| A4-placebo, threshold 0.0 | `run_2026_09_23_3ba913` |
| A0–A3 ladder | `run_2026_09_21_46af21/ablations.json` |
| Threshold sweep | `scripts/tune_nli_threshold.py` on `run_2026_09_21_46af21` |
| Test split, touch 1 | `run_2026_10_22_e99a78` (B0), `_bb2cf2` (targeted), `_a0e320` (random), `_9c2b00` (placebo) |
| Excluded (old prompt) | `run_2026_09_17_567a53`, `run_2026_09_22_4037af` |
