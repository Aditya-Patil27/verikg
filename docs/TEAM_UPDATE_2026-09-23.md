# VeriKG team update: 23 Sep 2026

**In short:** every experiment on the dev split is done, with real parts and no
stand-ins. Two things are left before **Wed 30 Sep**: one final run on the test
split, and the paper. I need **one paper section from each of you by Sun 27 Sep**.
The proposed split is in [part 5](#5-your-paper-section).

All the work is on the branch **`feat/planning-6-week-replan`**, not on `main`:

```
git fetch
git checkout feat/planning-6-week-replan
```

## 1. Where we are

- The full loop runs end to end:
  - extractor: Groq `gpt-oss-120b` (free tier)
  - detector: DeBERTa NLI model
  - verifier: a rule file with 10 entity types and 10 relations
  - retry loop: up to 3 tries for each failed fact
- All dev runs are finished (100 abstracts): B0, A0–A3, A4 targeted, A4-random
  and A4-placebo.
- The code has about 340 automated tests.
- **Not done**, and going into the paper as limitations: human labels, a trained
  detector, the Wikidata study, and baselines B1–B3.

## 2. Results in four lines

1. **Graph quality is the same for every version.** Strict F1 is between 12.2% and
   12.7%. The error range is about ±4 points, so these are ties.
2. **Our targeted retry fixes the same failures as simply asking again, at a lower
   cost.** Both fix 20 of 27. Targeted uses 32 calls instead of 45, and about 40K
   tokens instead of 110K.
3. **The reason is what makes the fix work.** When the AI is told only
   "rejected", it fixes just 5 of 27.
4. **The ready-made detector does not help.** No threshold does better than
   rejecting nothing. We report this as a negative result.

All the numbers, with the run each one comes from:
[VERIKG_EXPLAINED.md, part 9](VERIKG_EXPLAINED.md#9-our-numbers).

## 3. Please read

- [VERIKG_EXPLAINED.md](VERIKG_EXPLAINED.md): the whole project in plain English,
  in 16 short parts. **Parts 12 and 13 matter most:** what not to claim, and short
  answers to hard questions.
- [MIDSEM_REVIEW_TALKING_POINTS.md](MIDSEM_REVIEW_TALKING_POINTS.md): the review
  notes.
- The demo: run `uv run python scripts/make_demo_page.py`, then open
  `frontend/demo.html` in a browser.

We should all give the same answers, in reviews and in the paper.

## 4. Please do not claim

- that targeted retry gives a better graph than random. It ties; the gain is cost.
- the "~30% hallucination rate". We found no source for it.
- any "hallucinations reduced by X%". We have no human labels.
- that the detector helps.
- that the counts from the 27 failures are statistically significant.
- that a trained detector or an AI judge is ready. Only their names are in the
  config.

## 5. Your paper section

This is a proposed split, based on who owns what. **Reply by Thu 24 Sep if you
want to swap.**

| Who | Section | Start from |
|---|---|---|
| Aditya | Abstract, Introduction, Method (extraction and retry loop), Results, Analysis, Conclusion | `src/verikg/extract/`, `src/verikg/retry/`, explainer parts 5, 9 and 13 |
| Prathmesh | Method: the detector. Results: the threshold sweep, and why the detector fails | `src/verikg/detect/nli.py`, `scripts/tune_nli_threshold.py`, explainer parts 9e and 9f |
| Priyansh | Method: the verifier, the rule file and the 8 reason codes | `src/verikg/verify/shacl.py`, `configs/constraints/biored.v1.yaml`, explainer parts 4 and 9d |
| Sakshant | Related work. Experimental setup: BioRED, the splits, the matching rules, the error ranges | `docs/LITERATURE.md`, `docs/DATA_CARD.md`, `src/verikg/eval/pair_match.py`, explainer part 10 |
| Sanket | Reproducibility (cache, CI, how to re-run, the demo page) and Limitations | `Makefile`, `.github/workflows/ci.yml`, `scripts/make_demo_page.py`, `paper/NOTES.md` §8, explainer part 7 |

Rules for every section:

- Every number must come from a run in `runs/`. Name the run.
- Use short, plain sentences.
- Send your draft to me in any format.

## 6. Plan for the last week

| Date | Who | What |
|---|---|---|
| Thu 24 Sep | Everyone | Reply if you want a different section |
| Thu 24 – Fri 25 Sep | Aditya | Final run on the test split (we use it only once) |
| Sun 27 Sep | Everyone | Send your section draft to Aditya |
| Mon 28 Sep | Aditya | Join all the sections into one draft |
| Tue 29 Sep | Everyone | Read the full draft and send fixes |
| Wed 30 Sep | Aditya | Submit |

If anything blocks you, tell me the same day.

— Aditya
