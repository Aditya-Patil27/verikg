# Task assignments: 8 Oct 2026

**Context.** The original deadline passed. The experiments are done but the paper
lacks novelty — every arm ties on graph quality, and the cost claim alone is not
enough for a reviewer. Three new contributions have been identified, all backed
by numbers from the existing dev runs. This update assigns the work to get them
into the paper.

Everything below is on branch **`feat/planning-6-week-replan`**. Pull before you
start — there are new scripts, figures, tables, and a paper draft since 23 Sep.

```
git fetch && git checkout feat/planning-6-week-replan
```

---

## What changed since 23 Sep

| Item | Status |
|---|---|
| 3 new scripts: `scripts/score_k_sweep.py`, `scripts/score_regressions.py`, `scripts/make_tables.py` | Ready, tests pass (357 total) |
| 3 new figures: fig1 (architecture), fig3 (retry efficiency vs k), fig6 (cost per recovered vs k) | SVGs in `paper/figures/` |
| 7 generated table pairs (LaTeX + Markdown) | `paper/tables/` |
| Paper draft: `paper/main.tex` + `paper/references.bib` | First draft, compiles with inline fallback tables |
| README.md | Fixed the unsourced "~30%" claim → measured 37.6% |
| EXPERIMENTS.md | Filled notes for canonical runs, updated M4 |
| paper/NOTES.md | Sections 5, 6, 7, 9 filled; Table 1 filled |
| `make tables` and `make paper` | New Makefile targets |

---

## Three new contributions (the novelty)

### N1. Verifier-Satisfying Hallucination (VSH)

Recovered triples match gold at **15%** versus **40%** for first-try accepted
triples. The model drops entity types to null to pass the verifier — 14 of 20
targeted recoveries use this blank-type trick. Nobody in the literature has named
or measured this for KG extraction.

### N2. Complementary Arms + Per-Reason Router

Targeted and random each recover 20/27, but they share only **15 failures**.
Union oracle: **26/27**. At threshold 0.5, random reverses and beats targeted
(42 vs 29) because NO_SPAN_SUPPORT failures respond to diversity, not
specificity. A per-reason router (targeted for RELATION_UNKNOWN, random for
RANGE_VIOLATION) captures 24/27. The k-sweep shows targeted saturates at k=1
(85% of recoveries on the first retry).

### N3. Recall Ceiling Decomposition

Only **42 of 1040** missed gold relations (4%) have both entities already
extracted. The extraction bottleneck is 25× larger than the verification
bottleneck. The retry loop works on the right problem; the real ceiling is
upstream.

**Supporting findings** (for the Analysis section):
- Reason migration: placebo cascades to ENTITY_TYPE_INVALID in 13/27 chains.
- NLI score has zero ranking signal (AUROC = 0.49).
- Targeted costs 1,992 tokens/recovery vs placebo's 15,242 (7.7× gap).

---

## Task table

Every task has one owner. **Deadline: Sun 13 Oct.** Send your output to Aditya.

### Aditya — novelty analyses + paper integration

| # | Task | Input | Output | Time |
|---|---|---|---|---|
| A1 | Write the VSH analysis script | `runs/*/candidates.jsonl`, `runs/*/verdicts.jsonl`, gold via `verikg.eval` | `scripts/score_vsh.py` → `runs/*/vsh.json` (per-arm VSH rate, blank-type count, gold-match of recoveries, bootstrap CI) | 1 day |
| A2 | Write the per-reason router evaluation | `runs/*/trajectories.jsonl`, k_sweep.json, regressions.json | `scripts/score_router.py` → oracle policy table, Markov chain estimates, router vs uniform-arm comparison | 1 day |
| A3 | Write the recall decomposition script | `runs/*/candidates.jsonl`, gold via `verikg.ingest` | `scripts/score_recall_ceiling.py` → funnel table (both entities / one / neither), addressable recall | 0.5 day |
| A4 | Integrate N1–N3 into `paper/main.tex` | Scripts from A1–A3, the three finder reports (in the scratchpad) | New sections in the paper: "Constraint Gaming" in Analysis, "Per-Reason Policy" in Analysis, "Recall Decomposition" in Analysis; updated Abstract and Conclusion | 1 day |
| A5 | Decide on the test-split run | All novelty scripts done | One run on the frozen test split with all three arms (counts as touch 1 of 2). Do this AFTER A1–A3 so the novelty analyses apply to the test data too | Your call |

### Prathmesh — detector section + NLI ranker negative result

| # | Task | Input | Output | Time |
|---|---|---|---|---|
| P1 | Write your paper section: Method (detector) and Results (threshold sweep) | `src/verikg/detect/nli.py`, `scripts/tune_nli_threshold.py`, `paper/tables/threshold_sweep.tex` | Your section draft (LaTeX or plain text) | 2 days |
| P2 | Add the NLI-as-ranker negative result | NLI scores from `runs/run_2026_09_21_46af21/verdicts.jsonl`, gold via `verikg.eval` | AUROC = 0.49 against gold-correctness. One paragraph + one table. The data finder's script is at `scratchpad/finder_data/extra_analysis.py` — reuse or rewrite | 0.5 day |
| P3 | Check the Verma 2026 citation | `docs/LITERATURE.md` entry for arXiv 2607.26117 | Verify it exists on arXiv. If not, replace with Iscan 2026 (arXiv 2607.12962, PoPE). Update LITERATURE.md and references.bib | 0.5 day |

### Priyansh — verifier section + VSH discussion

| # | Task | Input | Output | Time |
|---|---|---|---|---|
| R1 | Write your paper section: Method (verifier, rule file, 8 reason codes) | `src/verikg/verify/shacl.py`, `configs/constraints/biored.v1.yaml`, `paper/tables/per_reason.tex` | Your section draft | 2 days |
| R2 | Add the blank-type loophole discussion | VSH numbers from A1 (or the data finder's report: 14/20 targeted recoveries have null object type) | One paragraph in your section explaining the loophole and proposing the non-null guard. State the number and the run | 0.5 day |
| R3 | Review the reason-code appendix in `paper/main.tex` (Appendix A) | The table of 8 codes with source and meaning | Correct any inaccuracies in the code descriptions | 0.5 day |

### Sakshant — related work + experimental setup + new citations

| # | Task | Input | Output | Time |
|---|---|---|---|---|
| S1 | Write your paper section: Related Work and Experimental Setup | `docs/LITERATURE.md`, `docs/DATA_CARD.md`, `paper/tables/ablation_ladder.tex` | Your section draft | 2 days |
| S2 | Add 3–5 new citations for the novelty claims | The literature finder's report lists: KARMA (2502.06472), Chavan (2609.23742), Rajput (2609.01345), Iscan (2606.31511, 2607.12962), Jha (2609.00854), MarkovScale (2603.11228) | Verify each on arXiv. Add the relevant ones to `docs/LITERATURE.md` and `paper/references.bib`. Position VeriKG against them in Related Work | 1 day |
| S3 | Position N1 (VSH) and N2 (complementary arms) in Related Work | Chavan 2026 for VSH, Jha 2026 / Iscan 2026 for repair-vs-resample | Two paragraphs in Related Work | 0.5 day |

### Sanket — reproducibility + limitations + figures

| # | Task | Input | Output | Time |
|---|---|---|---|---|
| K1 | Write your paper section: Reproducibility and Limitations | `Makefile`, `.github/workflows/ci.yml`, `paper/NOTES.md` §8 | Your section draft. Include the 10 limitations already in NOTES.md §8. Add: "the test split has not yet been run" (remove this line after A5 if it happens) | 2 days |
| K2 | Convert SVGs to PDF for the paper | `paper/figures/*.svg` (5 files) | `paper/figures/*.pdf` using `rsvg-convert` or Inkscape CLI. Update `paper/main.tex` to `\includegraphics` them | 0.5 day |
| K3 | Verify `make paper` runs cleanly | Makefile, all scripts | Run `make paper` from a clean checkout. Report any errors | 0.5 day |

---

## Rules (same as before, plus new ones)

1. Every number must come from a run in `runs/`. Name the run.
2. Use short, plain sentences.
3. **Do not claim** targeted beats random on graph quality. It ties; the gain is cost.
4. **Do not claim** the "~30% hallucination rate". We have no source. Use 37.6%
   (B0 pair precision, run_2026_09_21_dc7bbb).
5. **Do not claim** any counts from the 27 failures are statistically significant.
   Say n=27 next to every count.
6. **Do not claim** the detector helps. Report it as a negative result.
7. **New:** when discussing recovered triples, state that recovery precision is
   15% (vs 40% for first-try accepted). The retry loop recovers triples that
   satisfy the schema but are mostly not gold-correct.
8. **New:** no pipeline code reads gold. The leakage lint (`make leakage-lint`)
   must stay green.
9. Send your draft to Aditya by **Sun 13 Oct** in any format.

## Timeline

| Date | Who | What |
|---|---|---|
| Wed 8 Oct | Aditya | Shared this update. New scripts, figures, tables, paper draft are on the branch |
| Thu 9 – Sat 11 Oct | Everyone | Work on your tasks |
| Sun 13 Oct | Everyone | Send your section draft to Aditya |
| Mon 13 – Tue 14 Oct | Aditya | A1–A3 (novelty scripts), then A4 (integrate into paper) |
| Wed 15 Oct | Aditya | A5: test-split run (if ready) |
| Thu 16 Oct | Everyone | Read the full draft, send fixes |
| Fri 17 Oct | Aditya | Final version |

If anything blocks you, tell me the same day.

— Aditya
