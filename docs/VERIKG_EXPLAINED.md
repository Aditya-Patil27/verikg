# VeriKG, explained in plain English

As of **23 September 2026**. Written for the whole team.

- Every number here comes from a run saved in `runs/`. The [Sources](#16-sources)
  table at the end says which run.
- Each part stands on its own. Read one part at a time.
- For the full design, see [VERIKG_MASTER_GUIDE.md](VERIKG_MASTER_GUIDE.md). This
  page is the short, simple version.

## Contents

1. [The project in three sentences](#1-the-project-in-three-sentences)
2. [The problem](#2-the-problem)
3. [Our idea](#3-our-idea)
4. [How the system works](#4-how-the-system-works)
5. [One real repair, step by step](#5-one-real-repair-step-by-step)
6. [How we test the idea](#6-how-we-test-the-idea)
7. [The workplan](#7-the-workplan)
8. [What we have done](#8-what-we-have-done)
9. [Our numbers](#9-our-numbers)
10. [What is different from other work](#10-what-is-different-from-other-work)
11. [Future scope](#11-future-scope)
12. [Be careful: what not to claim](#12-be-careful-what-not-to-claim)
13. [Hard questions, short answers](#13-hard-questions-short-answers)
14. [Words used on this page](#14-words-used-on-this-page)
15. [Where to read more](#15-where-to-read-more)
16. [Sources](#16-sources)

---

## 1. The project in three sentences

- VeriKG builds a **knowledge graph** (a big collection of facts) from medical
  research abstracts, using an AI model.
- The AI sometimes writes wrong facts. Other methods **throw away** any fact that
  fails a check.
- VeriKG **tells the AI why the fact failed and asks it to fix it**, up to 3 times.

## 2. The problem

Each fact in a knowledge graph has 3 parts. This is called a **triple**:

| Subject | Relation | Object |
|---|---|---|
| aspirin | treats | headache |
| BRCA1 | causes | breast cancer |

- Writing these by hand is too slow. So people use an **LLM** (large language
  model, an AI like ChatGPT) to read papers and write the triples.
- The LLM makes two kinds of mistakes:
  - facts the text **does not say** (made up)
  - facts written **in the wrong form**, for example with a relation name that is
    not allowed
- In medicine, a wrong fact is dangerous.
- Today's methods check each triple and **throw away** the ones that fail. This
  removes bad facts. But it also removes good facts that were only written badly.
  So the graph **misses facts**.

## 3. Our idea

A failed check also tells you **why** the fact failed. We send that reason back to
the AI:

> "Your triple was rejected. Reason: 'antagonizes' is not an allowed relation.
> Fix it, or say that no valid fact exists."

- The AI gets up to **3 tries**. Only after that do we throw the fact away.
- The AI can always answer "no valid fact exists here". Without that option it
  would invent a fact just to pass the check.

**The research question:** does telling the AI the reason work better than simply
asking again?

The full title is *Verification-in-the-Loop LLM Agents for Hallucination-Resistant
Knowledge Graph Construction*. In plain words: the checking happens **inside** the
building loop, not only at the end.

## 4. How the system works

```
abstract → 1 Extract → 2 Detector → 3 Verifier → pass → graph
                          │ fail        │ fail
                          └──→ 4 Retry with the reason (max 3 tries)
```

| Step | What it asks | What we use |
|---|---|---|
| 1. Extract | The AI writes triples. Each one must **quote the exact sentence** that supports it | `openai/gpt-oss-120b` on Groq (free tier), prompt [extract.v2.md](../prompts/extract.v2.md) |
| 2. Detector | "Does the quoted sentence really say this?" | DeBERTa, a small NLI model (it checks whether one sentence supports another) |
| 3. Verifier | "Does the fact follow the rules?" For example, *treats* must go from a drug to a disease | A rule file, [biored.v1.yaml](../configs/constraints/biored.v1.yaml) |
| 4. Retry | Sends the reason back and asks for a fix | Our retry controller |
| 5. Score | Compares the finished graph with the human answer key | BioRED labels |

A retry stops when any of these happens:

- the fact passes both checks
- 3 tries are used
- the AI gives back the same fact
- the AI goes in circles (returns to a fact it already tried)
- the AI says no valid fact exists

**The rules** allow 10 entity types and 10 relations:

| | Allowed |
|---|---|
| Entity types | Chemical, Drug, Disease, Gene, Protein, Variant, Organism, CellLine, Anatomy, Procedure |
| Relations | treats, causes, prevents, inhibits, activates, increases, decreases, interacts_with, associated_with, biomarker_of |

**The 8 reason codes.** A failed check always gives one of these fixed names:

| Code | Plain meaning | Given by |
|---|---|---|
| `NO_SPAN_SUPPORT` | The quote does not say this fact | Detector |
| `SPAN_UNRESOLVABLE` | The quote cannot be found in the abstract | Detector |
| `ENTITY_TYPE_INVALID` | An entity type is not one of the 10 | Verifier |
| `RELATION_UNKNOWN` | The relation is not one of the 10 | Verifier |
| `DOMAIN_VIOLATION` | The subject's type is wrong for this relation | Verifier |
| `RANGE_VIOLATION` | The object's type is wrong for this relation | Verifier |
| `CARDINALITY_VIOLATION` | The fact breaks an "only one allowed" rule | Verifier (not checked yet) |
| `MALFORMED` | The answer is broken JSON | Extractor |

Each code has its own retry prompt in [prompts/retry/](../prompts/retry/). In our
main runs, only two codes caused failures: `RELATION_UNKNOWN` (17 facts) and
`RANGE_VIOLATION` (10 facts).

**Two strict rules:**

- **The loop never sees the answer key.** Only the scoring step reads it. An
  automatic check in CI (the tests that run on every code change) fails if the
  loop's code tries to load the answer key.
- **Every number can be re-created.** Every AI answer is saved in a cache. Running
  the same request again costs nothing.

## 5. One real repair, step by step

This is a real case from our dev runs (abstract PubMed 15991002).

**The AI's first try:**

| Subject | Relation | Object |
|---|---|---|
| Nicotine (Drug) | antagonizes | anxiety (Disease) |

Quote: *"Nicotine antagonizes caffeine- but not pentylenetetrazole-induced
anxiogenic effect in mice."*

**The verifier rejected it** with `RELATION_UNKNOWN`: *"Relation 'antagonizes' is
not defined in the schema constraints."* The word "antagonizes" is not one of our
10 relations.

**What each retry style did with this same failure:**

| Style | Tries | What the AI answered | Result | Tokens |
|---|---|---|---|---|
| Targeted (told the reason) | 1 | Nicotine — **prevents** — anxiety | Passed. It also matches the answer key | 1,181 |
| Random (asked again) | 1 | Nicotine — inhibits — caffeine-induced anxiety | Passed the checks. But "caffeine-induced anxiety" is not the exact name, so exact scoring counts it as a miss | 2,060 |
| Placebo (told only "rejected") | 3 | Nicotine — **blocked** — anxiety; then the same with "caffeine-induced anxiety"; then with the object's type removed | Failed all 3 tries | 3,300 |

What this shows:

- With the reason, the AI changed the **right part** (the relation) in one try.
- Without the reason, the AI did not know which part was wrong. It changed the
  object and the type, but kept a relation that is not allowed.

One example is not proof. The totals are in [part 9](#9-our-numbers).

## 6. How we test the idea

We compare three retry styles. All get the **same budget**: at most 3 tries per
failed fact.

| Name | What the retry tells the AI | Role |
|---|---|---|
| **A4 targeted** | "Rejected, **here is why**, and here is how to fix this kind of problem" | Our method |
| **A4-random** | Nothing. The original question is asked again, with some randomness | Control |
| **A4-placebo** | Only "This triple was rejected." No reason | Control |

- A **control** is a run with one part removed, so we can see what that part does.
- Random tests: "Is asking again enough?"
- Placebo tests: "Is saying *wrong* enough?"
- All three styles start from the **same first tries**: the same 321 facts and the
  same 27 failures. Only the retry differs, so the comparison is fair.
- Random uses a little randomness (temperature 0.7). Without it, asking again
  would return the same saved answer every time.

We also turn on one part at a time. This is called an **ablation ladder**:

| Step | Parts turned on |
|---|---|
| A0 (same as the B0 baseline) | Extraction only |
| A1 | + detector |
| A2 | + verifier |
| A3 | + both, no retry |
| A4 | + retry (full VeriKG) |

A0 to A3 need no extra AI calls. We rebuild them from the first tries of one run.

## 7. The workplan

### Who owns what

| Area | Owner |
|---|---|
| Extraction, prompts, retry loop | Aditya Patil |
| Detector | Prathmesh Vishwakarma |
| Rules, verifier, graph store | Priyansh Gaur |
| Data, answer labels, scoring | Sakshant Salke |
| Platform, demo, CI | Sanket Kolhe |

### From 26 weeks to 6

- **First plan:** 26 weeks, Aug 2026 to Feb 2027 (master guide §6).
- **Real deadline:** **30 Sep 2026**, for the whole project and the paper. So the
  plan was cut to **6 weeks** ([ROADMAP.md](../.planning/ROADMAP.md)).

| Week | Dates | Planned | Status on 23 Sep |
|---|---|---|---|
| 1 | Aug 19–25 | Cache, cost meter, key decisions | Done |
| 2 | Aug 26–Sep 1 | Extractor, first baseline (B0), data | Done, late (Sep 13–14) |
| 3 | Sep 2–8 | Retry loop and the controls | Done, late (Sep 14) |
| 4 | Sep 9–15 | Real detector and verifier; human labels | Detector and verifier done (Sep 17–22). **Human labels not done** |
| 5 | Sep 16–22 | Main experiments; go/no-go check | Done (Sep 21–23) |
| 6 | Sep 23–30 | Final test run, then the paper | **In progress.** Paper not written; test run not done |

### The go/no-go check

The plan asked one question by Sep 22: "Does targeted retry beat random?"

- **On graph quality: no.** They tie.
- **On cost: yes.** The same repairs for fewer calls and tokens.
- The plan's fallback for a "no" was a smaller paper that only measures why facts
  fail.
- The [mid-sem talking points](MIDSEM_REVIEW_TALKING_POINTS.md) instead present
  three results: the cost saving, the placebo result, and the detector result.

### Two limits that shaped everything

- **₹0 budget.** We use free AI services only. One free Groq account allows about
  200,000 **tokens** (small pieces of words) per day. That is about 90 AI calls.
  So large runs take days.
- **A laptop with a 6 GB GPU.** That is enough for a small checker model, but not
  for a big one.

### What we cut to fit

| Cut | Why |
|---|---|
| Second topic area (general knowledge, Wikidata) | Time. Some loading code exists, but no results use it |
| A trained detector | It needs labelled data and GPU time, so we used a ready-made one |
| Baselines B1–B3 (other methods) | Time |
| The full dashboard | Replaced by one simple offline demo page |
| Human answer labels (about 1,500 facts, 2 people each) | Time |

## 8. What we have done

| Area | Done |
|---|---|
| Data | BioRED: 600 PubMed abstracts. Split: train 400, dev 100, test 100. Plus a 50-abstract "smoke" set for quick checks |
| Extractor | Prompt v2 asks for the shortest entity name. Exact-match precision went from 20.8% to 37.6% |
| Detector | DeBERTa NLI model. Its threshold was tuned on dev |
| Verifier | The rule file uses the same 10 types and 10 relations as the prompts |
| Retry loop | All 3 styles, budget 3, every try saved with its prompt, answer and verdict |
| Scoring | 3 matching rules, a stricter "+rel" version, and 95% error ranges |
| Infrastructure | Response cache, token counter, switching between free accounts, resume after a crash |
| Runs on dev | B0, A0–A3, A4, A4-random and A4-placebo. All with real parts, no stand-ins |
| Tests | About 340 automated tests |
| Demo | An offline page that shows each of the 27 retry chains as a graph. Build it with `uv run python scripts/make_demo_page.py`, then open `frontend/demo.html` |
| Docs | Master guide, decision records, literature review, mid-sem talking points, this page |

We caught three bugs before they reached a slide:

- The verifier and the prompt used **different word lists**, so 95% of facts were
  rejected (304 of 321 on dev, 115 of them correct; `run_2026_10_22_f73f70`). Fixed, with a test that stops it coming back.
- The scorer counted **rejected** tries as output. Fixed.
- Two runs used the **old prompt** by mistake. They are excluded, and v2 is now
  the default.

## 9. Our numbers

All numbers below: dev split (100 abstracts), prompt v2, detector threshold 0.0.

### 9a. The words

- **Precision:** of the facts we kept, how many are right.
- **Recall:** of the facts in the answer key, how many we found.
- **F1:** one score that combines the two.
- **Strict F1:** F1 where the relation name must also be right.
- **Error range:** the 95% range the true value probably lies in. If two error
  ranges overlap a lot, the difference may be luck.

### 9b. Main table

| System | Facts kept | Precision | Recall | F1 | Strict F1 |
|---|---|---|---|---|---|
| A0 extraction only (= B0) | 321 | 37.6% | 10.5% | 16.4% | 12.2% |
| A1 + detector | 321 | 37.6% | 10.5% | 16.4% | 12.2% |
| A2 + verifier | 294 | 39.7% | 10.1% | 16.1% | 12.4% |
| A3 + both, no retry | 294 | 39.7% | 10.1% | 16.1% | 12.4% |
| **A4 targeted (ours)** | 314 | 38.1% | 10.4% | 16.4% | **12.7%** |
| A4-random | 314 | 38.1% | 10.4% | 16.4% | 12.6% |
| A4-placebo | 299 | 39.4% | 10.2% | 16.3% | 12.6% |

- **All rows are tied.** The error range on F1 is about ±4 points, and every
  difference is smaller than that.
- **A0 equals A1, and A2 equals A3, exactly.** At its best setting the detector
  rejects nothing, so it does no work.
- Precision, recall and F1 use the exact matching rule (see
  [part 14](#14-words-used-on-this-page)).

### 9c. Where the styles differ: fixing the failures

27 facts failed the first check. Each style tried to fix them.

| Style | Fixed | Retry calls | Tokens used |
|---|---|---|---|
| **Targeted (ours)** | **20 of 27** | **32** | **about 40K** |
| Random | 20 of 27 | 45 | about 110K |
| Placebo | 5 of 27 | 64 | about 76K |

- Targeted fixes **the same number** as random, with **29% fewer calls** and
  **about 64% fewer tokens**.
- Saying only "rejected" is **much worse**: 5 of 27. In 21 of the 27 cases the AI
  got stuck. It gave back the same fact, went in circles, or used up its 3 tries.
- So **the reason is what makes the repair work.** Being told "wrong" does not
  help.
- These are counts on only 27 failures. They show how the styles behave. They are
  not a statistical test.

How each style's 27 retries ended:

| Style | Fixed | Same fact again | 3 tries used | In circles | Other |
|---|---|---|---|---|---|
| Targeted | 20 | 0 | 0 | 1 | 6 |
| Random | 20 | 2 | 2 | 2 | 1 |
| Placebo | 5 | 8 | 8 | 5 | 1 |

"Other" means the AI withdrew the fact, or gave an answer we could not use.

### 9d. It depends on the reason

| Failure reason | Cases | Targeted fixed | Random fixed | Placebo fixed |
|---|---|---|---|---|
| Relation not on the list | 17 | **17** | 13 | 2 |
| Wrong object type | 10 | 3 | **7** | 3 |

- For a wrong relation name, giving the reason fixed **every** case.
- For a wrong object type, asking again did better. Random re-reads the whole
  abstract, so its "fix" can be a different fact from the same sentence.
- With a wrong object type, the targeted AI often withdrew the fact (2 cases) or
  gave an answer we could not use (4 cases).
- **A warning about some fixes.** Some facts passed only because the AI left an
  entity type blank. The verifier does not check a blank type. This happened 3
  times for targeted, 4 for random and 3 for placebo. Without those, the fixes are
  17, 16 and 2. The picture stays the same.
- This suggests a future idea: **choose the retry style for each reason.**

### 9e. The detector result

The **threshold** is the score cut-off. Below it, the detector rejects a fact. We
tried every value on dev:

| Threshold | Facts kept | Strict precision | Strict recall | Strict F1 |
|---|---|---|---|---|
| 0.0 | 294 | 30.9% | 7.8% | **12.4%** |
| 0.05 | 250 | 34.3% | 7.3% | 12.1% |
| 0.5 | 233 | 33.8% | 6.7% | 11.2% |
| 0.9 | 223 | 34.4% | 6.5% | 11.0% |
| 0.99 | 113 | 30.1% | 2.9% | 5.3% |

- A higher threshold makes the kept facts only slightly more accurate, but it
  loses many more right facts. The trade is always bad.
- So **this ready-made detector cannot tell supported medical facts from
  unsupported ones.** Its best setting is "reject nothing."
- At 0.5, it threw away right and wrong facts at almost the same rate.
- This is still a useful result. It shows what to improve next.

### 9f. Why targeted and random tie on quality

The detector setting changed how many facts failed:

| Detector threshold | First-try failures | Retry calls (targeted / random) | Fixed (targeted / random) |
|---|---|---|---|
| 0.5 (old) | 88 | 161 / 173 | 29 / 42 |
| **0.0 (tuned)** | **27** | 32 / 45 | **20 / 20** |

- Tuning the detector removed most failures. Only 27 were left.
- With so few failures, there is little room for the two styles to differ. The
  test is too small.
- At 0.5, random fixed more (42 vs 29). But at 0.5 the detector rejected right and
  wrong facts alike, so passing it meant little.

### 9g. Why recall is low (about 10%)

- The answer key (BioRED) has about **11.6 relations** per abstract. The AI states
  about **3.2**.
- So even if every fact were perfect, recall could not go above about **28%**.
- The task is hard for everyone. BioRED's own trained system scores 47.7% F1 on
  new relations.

## 10. What is different from other work

| Other work | What it does | How we differ |
|---|---|---|
| LUCID (Zhu et al., 2026) | Detects wrong facts | It stops at detection, so the fact is thrown away. We try to fix it |
| GraphEval (Sansford et al., 2024) | Uses NLI to find which fact in an answer is unsupported | It only scores. We use a similar check to start a repair |
| Self-Refine (Madaan et al., 2023) | The AI checks and fixes its own work | It has no outside checker. Huang et al. (2024) showed that self-fixing without outside feedback often makes answers worse. Our feedback comes from outside checkers |
| CRITIC (Gou et al., 2024) | The AI uses tools to check itself and gets free-text feedback | Our feedback is one of 8 fixed reasons, each with its own fix prompt. So we can count which reasons are worth a retry |

Full citations and links: [LITERATURE.md](LITERATURE.md).

Other things that are unusual in our project:

1. **Two controls at the same budget** (random and placebo). They separate "the
   reason helps" from "asking again helps."
2. **The loop never sees the answer key**, and an automatic test enforces it.
3. **Every fact must quote its evidence**, so every failure can be traced to a
   sentence.
4. **Built at ₹0.** Cost is counted in tokens, and every number can be re-created
   from the cache.

## 11. Future scope

**Before 30 Sep:**

1. One final run on the **test** split. It may be used only once.
2. Write the paper.

**After that:**

1. **A better detector.** Train one on labelled data, or use an AI judge. The
   detector is now the weakest part. The config already names both options, but
   neither is built yet.
2. **Re-run targeted vs random** with that detector. It will find more failures,
   so the comparison becomes fair. First tries are cached, so this is cheap.
3. **A different retry style for each reason** (see
   [9d](#9d-it-depends-on-the-reason)).
4. **Decide how to treat a blank entity type.** Today it skips the type check (see
   9d).
5. **Human labels.** Two people label each fact, so we can measure the real rate
   of made-up facts. The plan is in [ANNOTATION_GUIDE.md](ANNOTATION_GUIDE.md).
6. **A retry-budget sweep** (0 to 3 tries) to find how many retries are worth it.
   Not run yet.
7. **A second topic area** (Wikidata general knowledge).
8. **A cheap model for the first try, and a stronger model only for retries.**

**Longer term:**

- Update the graph as new papers come out.
- Measure how graph quality affects question answering.
- Support other languages.

## 12. Be careful: what not to claim

| Don't say | Say instead |
|---|---|
| "Targeted retry builds a better graph than random" | "The same graph, with fewer calls and tokens" |
| "LLMs make up about 30% of facts" | Nobody found a source for this, so don't use it. The first paragraph of the [README](../README.md) still says it |
| "We reduced made-up facts by X%" | We have no human labels yet, so we cannot measure this |
| "The results in 9c and 9d are significant" | Only 27 failures. These are counts, not a statistical test |
| "The detector helps" | At its best setting it does nothing |
| Numbers from smoke runs, stub runs or prompt-v1 runs | Only the dev runs listed in [Sources](#16-sources) |
| A4 at threshold 0.0 against A4-random at 0.5 | Compare only runs with the same settings |

## 13. Hard questions, short answers

| Question | Short answer |
|---|---|
| Does targeted retry beat random? | Not on graph quality: strict F1 is 12.7% vs 12.6%, a tie. Yes on cost: the same 20 fixes in 32 calls instead of 45, and about 40K tokens instead of 110K |
| So is the idea wrong? | No. The placebo run shows the reason matters: 20 of 27 fixed with the reason, 5 of 27 with only "rejected". What we cannot show yet is a quality win over asking again. With 27 failures the test is too small |
| Why does the detector not help? | It is a ready-made model, not trained on medical facts. At threshold 0.5 it rejected right and wrong facts at almost the same rate. No threshold fixes that |
| Why not train a better detector? | No labelled data and no time in 6 weeks. It is the first item in our future scope |
| Why is recall so low? | The answer key has about 11.6 relations per abstract; the AI states about 3.2. So recall cannot go above about 28%. The task is hard: BioRED's own trained system scores 47.7% F1 |
| At threshold 0.5, random fixed more (42 vs 29). Why? | At 0.5 the detector rejected right and wrong facts alike, so passing it meant little |
| Did some fixes pass without really fixing anything? | A few passed because the AI left an entity type blank, which the verifier skips: 3 targeted, 4 random, 3 placebo. Without them: 17, 16 and 2. Same picture |
| What does the `halluc.` column in EXPERIMENTS.md mean? | The share of quotes that could not be found in the abstract (5.9% for B0). It is not a full made-up-fact rate |
| Why did the runs take so long? | ₹0 budget. A free Groq account gives about 90 calls a day. The cache means a run never pays twice for the same call |
| What is the contribution, then? | (1) Reason-coded retry fixes 20 of 27 failures where "rejected" alone fixes 5, with 29% fewer calls than asking again. (2) A rule checker whose failure reasons are specific enough to fix. (3) A clear negative result: a ready-made NLI detector cannot judge medical facts. (4) A ₹0 test setup that anyone can re-run, with two controls |

## 14. Words used on this page

| Word | Meaning |
|---|---|
| Knowledge graph | A big collection of facts, stored as triples |
| Triple | One fact in 3 parts: subject, relation, object |
| LLM | Large language model, an AI like ChatGPT. Ours is `gpt-oss-120b` |
| Quote (span) | The exact sentence from the abstract that supports a fact |
| Detector | Checks whether the quote really says the fact |
| NLI | Natural language inference: checking whether one sentence supports another |
| Verifier | Checks the fact against our rules (allowed types and relations) |
| Reason code | A fixed name for why a fact failed, like `RELATION_UNKNOWN` |
| Retry | Asking the AI again to fix a failed fact |
| Budget (k) | The most retries per failed fact. Ours is 3 |
| Control | A run with one part removed, to see what that part does |
| Placebo | A retry that says only "rejected", with no reason |
| Ablation | Turning parts on one at a time, to see what each adds |
| Baseline (B0) | The simplest system: extraction only, no checks |
| Answer key (gold) | The human labels we score against. Ours come from BioRED |
| Dev / test split | Dev is for tuning. Test is kept apart and used once, at the end |
| Precision | Of the facts we kept, how many are right |
| Recall | Of the facts in the answer key, how many we found |
| F1 | One score that combines precision and recall |
| Strict (+rel) | Scoring where the relation name must also be right |
| Exact match | A fact counts as right if its subject and object names match a pair in the answer key exactly (ignoring case, spacing and punctuation at the ends) |
| Error range | The 95% range the true value probably lies in (a bootstrap confidence interval) |
| Threshold | The detector's score cut-off. Below it, a fact is rejected |
| Token | A small piece of a word. AI services count usage in tokens |
| Cache | Saved AI answers, so the same request never costs twice |

## 15. Where to read more

| File | What is in it |
|---|---|
| [VERIKG_MASTER_GUIDE.md](VERIKG_MASTER_GUIDE.md) | The full design: goals, requirements, decisions, the original plan |
| [MIDSEM_REVIEW_TALKING_POINTS.md](MIDSEM_REVIEW_TALKING_POINTS.md) | The review notes, with error ranges |
| [LITERATURE.md](LITERATURE.md) | Related work. Each citation is tied to the claim it supports |
| [EXPERIMENTS.md](../EXPERIMENTS.md) | One row for every run |
| [ROADMAP.md](../.planning/ROADMAP.md) | The 6-week plan and the full list of cuts |
| [DATA_CARD.md](DATA_CARD.md) | The BioRED data: source, licence, counts |

## 16. Sources

| Claim | Run or file |
|---|---|
| B0 / A0, prompt v2 | `run_2026_09_21_dc7bbb` |
| Prompt v1 baseline (20.8% precision) | `run_2026_09_17_567a53` |
| A0–A3 ladder | `run_2026_09_21_46af21/ablations.json` |
| A4 targeted, threshold 0.0 | `run_2026_09_21_46af21` |
| A4-random, threshold 0.0 | `run_2026_09_23_8ef2d8` |
| A4-placebo, threshold 0.0 | `run_2026_09_23_3ba913` |
| A4 targeted and A4-random, threshold 0.5 | `run_2026_09_21_ce3aba`, `run_2026_09_21_842e0b` |
| Threshold sweep (9e) | `scripts/tune_nli_threshold.py`, on the stored detector scores of the dev runs |
| Tokens and per-reason counts (9c, 9d) | `extra_input_tokens`, `extra_output_tokens` and `per_reason` in each run's `results.json` |
| The Nicotine example (part 5) | `trajectories.jsonl` in the three threshold-0.0 runs |
| Blank-type fixes (9d) | Accepted retries in `trajectories.jsonl` whose final triple has a blank type |
| 11.6 relations per abstract | [DATA_CARD.md](DATA_CARD.md): 1,162 dev relations over 100 abstracts |
| 47.7% F1 for BioRED's own system | Luo et al. (2022), in [LITERATURE.md](LITERATURE.md) |

All scores come from `verikg.eval.pair_match`, with 1,000 bootstrap resamples and
seed 20260901.

Left out of the result tables in part 9: the two prompt-v1 dev runs
(`run_2026_09_17_567a53`, `run_2026_09_22_4037af`), and every smoke and stub run.
