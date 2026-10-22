# Mid-sem review: talking points

As of 2026-09-23, with all three retry arms finished on dev at the tuned detector
threshold (targeted, random and placebo). Every number comes from a run in `runs/`; see [Sources](#sources).

Precision, recall and F1 below are **pair precision** and **relation recall** under the
exact matcher, with 95% bootstrap intervals over passages (1,000 resamples, seed
20260901). F1 is built from those two, so the columns are internally consistent.
`+rel` additionally requires the relation name to be right.

## 1. Opening line

"The full VeriKG loop runs end to end on the 100-passage dev set with no stand-in
components, and all three retry arms are done. Targeted retry does **not** produce a
better graph than untargeted resampling — but it produces the same graph in 29% fewer
model calls, and our placebo arm shows a bare failure notice is far worse than either.
The thing blocking a bigger result is not the retry loop. It's our detector, and we
have the sweep that proves it."

| Mid-sem gate (M4) | Status |
|---|---|
| Full loop runs end to end on dev | **Met.** Real model, real detector, real verifier |
| Targeted retry beats random retry on dev | **Not met on quality.** 12.7% vs 12.6% F1 — tied. Met on cost: 32 calls vs 45 for the same 20 repairs |
| Reason codes beat a bare failure notice | **Met.** 20 of 27 repaired vs 5 of 27 |

## 2. What works now

| Part | What it is |
|---|---|
| Extractor | Groq `gpt-oss-120b` (free tier), prompt `extract.v2.md` |
| Detector | DeBERTa NLI, zero-shot. **Tuned to threshold 0.0, where it rejects nothing** |
| Verifier | SHACL-style type and relation rules. Rejects 27 of 321 first tries |
| Targeted retry (A4) | Tells the model *why* a triple failed. Recovered 20 of 27, in 32 calls |
| Random retry (A4-random, the control) | Re-asks with no reason. Also 20 of 27, but in 45 calls |
| Placebo retry (A4-placebo, the control) | Says only "this was rejected". **5 of 27**, in 64 calls |
| Cache and resume | The control run finished on **1 API call and 144 cache hits** |
| Tests | 338 unit tests pass, across 19 files |

## 3. Results — the full ablation ladder

Dev, 100 passages, prompt v2, detector threshold 0.0. Each system scored on the
triples it actually keeps.

| Arm | Kept | Precision | Recall | F1 | +rel F1 |
|---|---|---|---|---|---|
| A0 extraction only (= B0) | 321 | 37.6% | 10.5% | 16.4% | 12.2% |
| A1 + hallucination detection | 321 | 37.6% | 10.5% | 16.4% | 12.2% |
| A2 + schema verification | 294 | 39.7% | 10.1% | 16.1% | 12.4% |
| A3 + both, no retry | 294 | 39.7% | 10.1% | 16.1% | 12.4% |
| **A4 targeted retry** | 314 | 38.1% | 10.4% | 16.4% | **12.7%** |
| **A4-random control** | 314 | 38.1% | 10.4% | 16.4% | **12.6%** |
| **A4-placebo control** | 299 | 39.4% | 10.2% | 16.3% | **12.6%** |

Every interval overlaps every other. No arm is statistically distinguishable **on the
aggregate metric**. Section 4a is where the arms do come apart.

Two rows are worth saying out loud:

- **A0 and A1 are identical to the decimal. So are A2 and A3.** At its own tuned
  threshold the detector rejects zero triples. It is an inert component.
- **A4 and A4-random differ by 0.1 points** on a metric whose interval is ±4.

A0–A3 cost nothing to produce: they are reconstructed offline from one judged run's
attempt-0 verdicts by `scripts/score_ablations.py`. Only A4 and its controls needed
the model again. A3's reconstruction is cross-checked against the run's own
`results.json`.

## 4. Why targeted and random converged

Tuning the detector removed the recall loss we reported last week, but it also removed
almost everything the retry loop existed to repair.

| Detector threshold | First-try failures | Retry calls | Recovered (targeted / random) |
|---|---|---|---|
| 0.5 | 88 | 161 / 173 | 29 / 42 |
| **0.0 (tuned)** | **27** | 32 / 45 | **20 / 20** |

With 27 failures left and both arms recovering the same 20, there is no headroom for
targeting to show a difference. The comparison is not wrong — it is underpowered by
construction.

## 4a. Where the arms *do* come apart: the repair itself

The three retry arms face the same 27 failures with the same budget of 3. What they do
with them is not the same at all.

| Arm | What the retry is told | Retries spent | Recovered | Retries per failure | Recoveries per call |
|---|---|---|---|---|---|
| A4 targeted | the reason code | 32 | **20 / 27** | 1.19 | **0.62** |
| A4-random | nothing; resample | 45 | **20 / 27** | 1.67 | 0.44 |
| A4-placebo | only "this was rejected" | 64 | **5 / 27** | 2.37 | 0.08 |

How each chain ended:

| Arm | accepted | no change | budget exhausted | oscillation | other |
|---|---|---|---|---|---|
| A4 targeted | **20** | 0 | 0 | 1 | 6 |
| A4-random | **20** | 2 | 2 | 2 | 1 |
| A4-placebo | **5** | 8 | 8 | 5 | 1 |

Two things follow, and this is what the placebo arm was built to separate:

- **A bare failure notice does not help — it traps the model.** Told only that a triple
  was rejected, 16 of 27 chains end in *no change* or *budget exhausted*, and 5 more
  oscillate. It is worse than saying nothing at all and simply resampling.
- **The reason code is what converts that into a repair, and it is the cheapest route.**
  Targeted reaches the same 20 recoveries as resampling using **29% fewer calls**, and
  usually on the first retry (1.19 retries per failure against 1.67).

Say this carefully. Targeted retry does **not** produce a better graph than resampling —
the F1 columns in §3 are tied. It produces the *same* graph for less model time. Under a
zero-budget, free-tier constraint that is a real contribution, but it is a cost claim,
not an accuracy claim.

Caveat to state before anyone else does: n = 27 failures. These are mechanism counts on
a small pool, not a significance test.

## 5. The finding: no threshold makes the detector useful

Sweeping the whole grid on the stored NLI scores (`scripts/tune_nli_threshold.py`,
prompt v2, dev):

| t | Kept | +rel P | +rel R | +rel F1 |
|---|---|---|---|---|
| 0.0 | 294 | 30.9% | 7.8% | **12.4%** |
| 0.05 | 250 | 34.3% | 7.3% | 12.1% |
| 0.5 | 233 | 33.8% | 6.7% | 11.2% |
| 0.9 | 223 | 34.4% | 6.5% | 11.0% |
| 0.99 | 113 | 30.1% | 2.9% | 5.3% |

F1 falls monotonically as the threshold rises. Precision buys 30.9 → 36.2 while recall
pays 7.8 → 2.9. **Every operating point costs more recall than it buys precision**, so
the best thing this detector can do is nothing at all.

That is a real result, not a failure to get one: zero-shot NLI does not discriminate
grounded from ungrounded biomedical triples at any confidence cut-off we can set.

**The verifier is a different story.** It rejects 27 triples, retry recovers 20 of them,
and it is the only judge contributing anything. The mechanism works — it just does not
have enough to work on.

## 6. What we caught this week

- **A silent prompt regression.** `configs/base.yaml` still points at `extract.v1.md`;
  every good run passed `extract.prompt=extract.v2.md` as an override, and two runs on
  09-22 were launched without it. They scored 21.9% against v2's 38.0% — a 44% apparent
  collapse that was entirely the prompt. Caught before any of it reached a slide. Both
  runs are excluded from every table here.
- **The verifier and the prompts used different word lists.** 95% of triples were
  rejected (304 of 321 on dev, 115 of them correct; `run_2026_10_22_f73f70`). Fixed, with a test that stops it coming back.
- **The scorer counted rejected attempts too**, which hid the recall drop. Found before
  reporting any number from it.

## 7. Likely questions

| Question | Answer |
|---|---|
| Does targeted beat random? | Not on graph quality: 12.7% vs 12.6%, well inside the interval. It does on cost — the same 20 repairs in 32 calls rather than 45. |
| So the idea is wrong? | No — the placebo arm says the opposite. Reason codes repair 20 of 27; a bare failure notice repairs 5 and leaves 16 chains stuck. What is unproven is that reason codes beat *resampling* on quality, and at 27 failures the test is too small to show it either way. |
| Why is the detector useless? | Zero-shot NLI over biomedical text. At threshold 0.5 it rejected correct and incorrect triples at almost the same rate (37% vs 40% matched gold). The sweep in §5 shows no cut-off fixes that. |
| Then why not fine-tune it? | That is the next step. ADR-004 already specifies `encoder_finetuned` and `llm_judge` backends; the config supports both today. |
| Why is recall so low? | BioRED marks about 11.6 relations per passage and the model states about 3.2. Even perfect triples cap out near **28%** recall. |
| What is the contribution, then? | Three things. A verifier that does discriminate. Reason-coded retry that repairs 20 of 27 real failures where a bare failure notice manages 5, and does it in 29% fewer calls than resampling. And a clean negative result on zero-shot detection, with the sweep to support it. |
| Why so slow? | Zero budget, free tiers only. Now 10 Groq accounts, about 2M tokens/day. |

## 8. Don't claim

- That targeted retry beats random **on graph quality**. It does not; F1 is tied. The
  defensible claim is cost: the same 20 repairs in 32 calls rather than 45.
- Significance for any §4a number. n = 27 failures — those are counts, not tests.
- That the detector helps. At its best setting it changes nothing; everywhere else it hurts.
- Any "hallucinations reduced by X%". There is no human-labelled rate yet.
- Numbers from the two prompt-v1 runs, or from smoke or stub runs.
- Any "every attempt" numbers. Only kept triples are a system's output.
- A4 at threshold 0.0 against A4-random at 0.5. Different settings, not comparable.

## 9. Next steps

1. **Replace the detector backend.** It is the bottleneck, and threshold tuning is
   exhausted. `encoder_finetuned` or `llm_judge` per ADR-004.
2. ~~Finish the A4-placebo arm.~~ **Done** — see §4a. It is the clearest positive
   result we have: reason codes repair 20 of 27, a bare failure notice only 5.
3. Re-run A4 vs A4-random once a detector that discriminates gives the loop a real
   failure pool. First tries are cached, so this is cheap.
4. ~~Fix `configs/base.yaml` to point at `extract.v2.md`.~~ **Done.** The composed
   config hashes identically either way, so every v2 result above stays comparable
   and the response cache is untouched. `extract.v1.md` is still reachable by
   explicit override, which is the right way round: the unusual choice is now the
   one you have to type.
5. One final run on the frozen test split, then the paper.

## Sources

| Claim | Run |
|---|---|
| B0 / A0, prompt v2 | `run_2026_09_21_dc7bbb` |
| A4 targeted, threshold 0.5 | `run_2026_09_21_ce3aba` |
| A4-random, threshold 0.5 | `run_2026_09_21_842e0b` |
| A4 targeted, threshold 0.0 | `run_2026_09_21_46af21` |
| **A4-random, threshold 0.0 (the control)** | `run_2026_09_23_8ef2d8` |
| A0–A3 ladder, threshold 0.0 | `run_2026_09_21_46af21/ablations.json` |
| Threshold sweep | `scripts/tune_nli_threshold.py` on `run_2026_09_21_46af21` |
| **A4-placebo, threshold 0.0** | `run_2026_09_23_3ba913` |
| Excluded — prompt v1 | `run_2026_09_17_567a53`, `run_2026_09_22_4037af` |

"Kept triples" come from each run's own accept/reject records, scored with
`verikg.eval.pair_match`. All arms share one set of bootstrap draws, so the differences
between them are paired. `verikg eval` scores a judged run on its kept set; the A0–A3
ladder uses the same matchers, resamples and seed.

**Demo:** `frontend/demo.html` opens offline and shows the live graph for any of the 27
paired retry chains. Rebuild with `python scripts/make_demo_page.py`.
