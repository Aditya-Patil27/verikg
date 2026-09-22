# Mid-sem review: talking points

As of 2026-09-22, after both retry arms finished on dev. Every number comes from a run
in `runs/`; see [Sources](#sources).

## 1. Opening line

"The full VeriKG loop runs end to end on the 100-passage dev set, with no stand-in
components left, and we ran the main comparison. On dev, targeted retry does not beat
random retry yet. We know the main cause, and we have a plan."

| Mid-sem gate (M4) | Status |
|---|---|
| Full loop runs end to end on dev | **Met.** Real model, real detector, real verifier |
| Targeted retry beats random retry on dev | **Not met.** Tied within noise, with random slightly ahead |

## 2. What works now

| Part | What it is |
|---|---|
| Extractor | Groq `gpt-oss-120b` (free tier) |
| Detector | DeBERTa NLI model, zero-shot. Rejects 21% of triples |
| Verifier | SHACL-style type and relation rules. Rejects 8% |
| Targeted retry (A4) | Tells the model *why* a triple failed. Recovered 29 triples |
| Random retry (A4-random, the control) | Re-asks with no reason. Recovered 42 triples |
| Cache and resume | A run that hits the quota restarts without losing work |
| Tests | 330 unit tests pass |

## 3. Results (dev, 100 passages)

**A prompt change worked.** Asking for the shortest entity name nearly doubled exact-match scores:

| Baseline B0 | Precision | Recall |
|---|---|---|
| Prompt v1 | 20.8% | 6.0% |
| Prompt v2 | **38.0%** | **10.5%** |

**The main comparison** (counting only the triples each system keeps):

| System | Precision | Recall | F1 |
|---|---|---|---|
| B0, no checks | 38.0% | **10.5%** | 16.4% |
| A4, targeted retry | 37.8% | 8.5% | 13.9% |
| A4-random | 38.2% | 9.0% | 14.6% |

| Paired difference in recall | Points | 95% CI |
|---|---|---|
| A4 vs A4-random | −0.5 | [−1.1, 0.0] |
| A4 vs B0 | −2.0 | [−3.2, −1.0] |
| A4-random vs B0 | −1.5 | [−2.6, −0.5] |

Precision differences are all within noise. The lenient "contains" matcher shows the same pattern.

**Where each arm fixes things** (rejected triples fixed by a retry):

| Why it was rejected | Triples | Targeted fixed | Random fixed |
|---|---|---|---|
| Wrong relation name | 12 | **12** | 9 |
| Not supported by its sentence | 68 | 15 | **27** |
| Wrong object type | 8 | 2 | **6** |

Targeted retry is best exactly where its reason is precise: relation names. It also
**withdrew** 13 triples instead of guessing; random withdrew 1.

## 4. Why both arms lose recall

The detector causes most rejections (68 of 88). Used zero-shot at the default threshold,
it barely tells right from wrong:

| First-try triples | Count | Match a gold pair |
|---|---|---|
| Rejected by the detector | 68 | 37% |
| Rejected by the verifier | 27 | 15% |
| Kept | 233 | 40% |

So the detector throws away correct triples almost as often as wrong ones, and retries
win back only part of them. The verifier does discriminate.

One caveat: the metric ignores the relation. A triple with the right pair but the wrong
relation counts as correct here, so the detector may be right about some of those 37%.
This is why a relation-aware match is on the plan.

## 5. What we caught this week

- **The verifier and the prompts used different word lists.** 92% of triples were
  wrongly rejected, and no retry could fix them. It's now fixed, and a test stops it
  from coming back.
- **The scorer counted rejected attempts too**, which hid the recall drop. We found this
  before reporting any number from it.

## 6. Likely questions

| Question | Answer |
|---|---|
| Does targeted beat random? | Not on dev yet: −0.5 points, within noise. Targeted wins only on relation names (12 of 12 vs 9 of 12). |
| So is the idea wrong? | Not settled. The test so far used an untuned detector and a metric that ignores relations, the two places where targeting should matter most. Both get fixed before the final run. |
| Why is recall so low? | BioRED marks about 12 relations per passage and the model states about 3. So even perfect triples could reach at most **28%** recall. |
| Is the detector reliable? | Not yet. At the default threshold it rejects right and wrong pairs at almost the same rate (37% vs 40%). Tuning it on dev is the next step. |
| Why so slow? | Zero budget, free tiers only. Now 7 accounts, about 1.4M tokens a day. |

## 7. Don't claim

- That targeted retry beats random. It doesn't, on dev.
- Any "hallucinations reduced by X%". There's no human-labelled rate yet.
- Numbers from smoke or stub runs.
- Any "every attempt" numbers. Only kept triples are a system's output.

## 8. Next steps to Sep 30

1. Tune the detector threshold on dev. It causes most false rejections.
2. Add a relation-aware match, so relation fixes count.
3. Re-run A4 vs A4-random on dev with the tuned detector. This is cheap, because first tries are cached.
4. A placebo arm if still useful. It tests whether the *reason* helps, or just being told "it failed".
5. One final run on the frozen test split, then the paper.

## Sources

| Claim | Run |
|---|---|
| B0, prompt v1 | `run_2026_09_17_567a53` |
| B0, prompt v2 | `run_2026_09_21_dc7bbb` |
| A4 targeted retry | `run_2026_09_21_ce3aba` |
| A4-random | `run_2026_09_21_842e0b` |
| Verifier word-list fix (smoke, before / after) | `run_2026_09_21_fc0583` / `run_2026_09_21_1a110f` |

Precision and recall are exact match, with 95% bootstrap intervals over passages. The
paired differences use the same 1,000 passage resamples for every system (seed 20260901).
"Kept triples" come from each run's own accept/reject records, scored with
`verikg.eval.pair_match`'s functions. `verikg eval` itself still scores every attempt.
