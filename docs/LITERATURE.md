# Literature

Every entry here exists to support a specific claim VeriKG makes. The claim comes
first, the citation second — a reference that is not load-bearing for some
sentence in the paper does not belong on this page.

All metadata below was checked against the primary source (arXiv abstract page,
ACL Anthology, publisher, or model card) on **2026-09-17**. Anything not checked
is marked ⚠️ and must not be cited until it is.

---

## 1. The problem is real: LLMs extract badly

**Zhu et al. (2024) — *LLMs for Knowledge Graph Construction and Reasoning:
Recent Capabilities and Future Opportunities.*** arXiv:[2305.13168](https://arxiv.org/abs/2305.13168);
published in *World Wide Web* (Springer), [10.1007/s11280-024-01297-w](https://link.springer.com/article/10.1007/s11280-024-01297-w).

Evaluates GPT-4 across eight datasets on entity/relation extraction, event
extraction, link prediction and QA. Concludes LLMs are **better suited as
inference assistants than as few-shot information extractors**, and that
relational ambiguity and complex sentences are where extraction breaks.

> **Supports:** the premise of §1 — that one-shot LLM extraction is not good
> enough to build a KG from, and that the failure is systematic rather than a
> prompt-tuning problem.

**Luo et al. (2022) — *BioRED: a rich biomedical relation extraction dataset.***
*Briefings in Bioinformatics* 23(5), bbac282.
arXiv:[2204.04263](https://arxiv.org/abs/2204.04263) ·
[journal](https://academic.oup.com/bib/article/23/5/bbac282/6645993) ·
[PubMed 35849818](https://pubmed.ncbi.nlm.nih.gov/35849818/)

600 PubMed abstracts, document-level, multiple entity types (gene/protein,
disease, chemical) and relation pairs. Each relation is labelled *novel finding*
vs *background knowledge*. Reported baselines: NER F 89.3%, RE F **47.7% on
novel relations**.

> **Supports:** our corpus choice (§7.1) and our document count — our ingest has
> exactly 600 documents, which matches. The 47.7% RE baseline is also the honest
> answer to "why are your numbers low": **this task is hard for fine-tuned
> supervised systems too.**

---

## 2. Prior work detects hallucinated triples — and stops there

**Zhu, Liu, Gao, Ma, Yang & Shi — *Detecting Hallucinations for Large Language
Model-based Knowledge Graph Reasoning.*** arXiv:[2606.19351](https://arxiv.org/abs/2606.19351)

Introduces **LUCID**, which combines LLM attention scores, KG semantics and
structural information through GNNs. Builds annotated benchmarks and beats 15
baselines across nine datasets, detecting false outputs even when the relevant
knowledge was supplied to the model.

> **Supports:** the gap VeriKG claims. This is state-of-the-art *detection*. The
> output is a verdict. Nothing in the method feeds that verdict back into
> re-extraction, so a detected hallucination is a triple you throw away — and
> the recall you lose with it is never recovered. **That discard is the thing
> VeriKG is trying to convert into a signal.**

**Sansford et al. (2024) — *GraphEval: A Knowledge-Graph Based LLM Hallucination
Evaluation Framework.*** arXiv:[2407.10793](https://arxiv.org/abs/2407.10793)

Extracts a KG from a response and feeds the triples to off-the-shelf
hallucination detection; with SOTA **NLI models** this improves balanced
accuracy by an average of 6.2 across three benchmarks, and localises *which
triple* the hallucination is in.

> **Supports:** our detector's method (ADR-004). GraphEval establishes that
> NLI-over-triples is a sound way to score groundedness. We use the same signal
> for a different purpose: GraphEval scores a response, we condition a retry.

---

## 3. Why the retry must be *targeted*, and why the controls exist

This is the most important section on the page. It is the reason A4-random and
A4-placebo exist, and the reason ADR-007 forbids the loop from touching gold.

**Huang, Chen, Mishra, Zheng, Yu, Song & Zhou (2024) — *Large Language Models
Cannot Self-Correct Reasoning Yet.*** ICLR 2024.
arXiv:[2310.01798](https://arxiv.org/abs/2310.01798) ·
[proceedings](https://proceedings.iclr.cc/paper_files/paper/2024/hash/8b4add8b0aa8749d80a34ca5d941c355-Abstract-Conference.html)

Two findings, both load-bearing for us:

1. **Intrinsic** self-correction — the model revising itself with no external
   feedback — *consistently degrades* reasoning performance.
2. Gains reported by earlier self-correction papers came from a methodological
   flaw: **they used oracle labels to decide when to stop correcting.**

> **Supports:** two of our hardest design rules.
>
> - Finding (1) is why our retry is conditioned on an *external* judge's verdict
>   rather than on the model's own second thoughts, and why **A4-placebo** (same
>   budget, same prompt, pure resampling) is a required control and not a
>   nicety. If placebo matches targeted, we have built an expensive resampler.
> - Finding (2) is exactly the failure mode ADR-007's T-Box/A-Box separation and
>   the CI leakage lint exist to prevent. **A loop that consults the gold set to
>   decide when to stop retrying reproduces this paper's criticism.** We would
>   rather fail the gate than publish that number.

**Madaan et al. (2023) — *Self-Refine: Iterative Refinement with Self-Feedback.***
NeurIPS 2023. arXiv:[2303.17651](https://arxiv.org/abs/2303.17651) ·
[code](https://github.com/madaan/self-refine)

One model generates, critiques its own output, and refines — no extra training
data, no external signal.

> **Supports:** the closest framing of what VeriKG is *not*. Self-Refine is the
> archetype of the intrinsic loop Huang et al. tests and finds wanting. Cite
> them together or the contrast does not land.

**Gou, Shao, Gong, Shen, Yang, Duan & Chen (2024) — *CRITIC: Large Language
Models Can Self-Correct with Tool-Interactive Critiquing.*** ICLR 2024.
arXiv:[2305.11738](https://arxiv.org/abs/2305.11738) ·
[OpenReview](https://openreview.net/forum?id=Sx038qxjek)

The LLM calls external tools (search engines, code interpreters), verifies
aspects of its own output against them, and revises from those critiques.

> **Supports:** the family VeriKG belongs to — external, tool-grounded feedback,
> which is the kind Huang et al. says *does* help. Our differences are concrete
> and worth stating plainly in the paper: CRITIC's critique is free-form text
> from a general tool; ours is a **typed reason code from a fixed taxonomy of
> eight** (`common/reasons.py`), each with its own retry prompt. That is what
> makes a per-reason yield analysis possible at all, and it is what A4-random
> controls for — random resampling gets the same budget but no code.

---

## 4. The detector

**Thorne, Vlachos, Christodoulopoulos & Mittal (2018) — *FEVER: a Large-scale
Dataset for Fact Extraction and VERification.*** NAACL-HLT 2018.
[ACL Anthology N18-1074](https://aclanthology.org/N18-1074/)

185,445 claims from altered Wikipedia sentences, labelled SUPPORTED / REFUTED /
NOTENOUGHINFO with the evidence sentences recorded (Fleiss κ = 0.684).

> **Supports:** the shape of our detector's question. FEVER is
> *evidence-versus-claim*, which is precisely "does this span entail this
> triple" — and it is why we prefer a FEVER-trained checkpoint over plain MNLI.

**Laurer, M. — *DeBERTa-v3-base-mnli-fever-anli* (model card).**
[huggingface.co/MoritzLaurer/DeBERTa-v3-base-mnli-fever-anli](https://huggingface.co/MoritzLaurer/DeBERTa-v3-base-mnli-fever-anli)

DeBERTa-v3-base fine-tuned on MultiNLI + FEVER-NLI + ANLI: **763,913
hypothesis–premise pairs**. The card reports it outperforming almost all *large*
models on ANLI.

> **Supports:** the exact checkpoint pinned in `configs/base.yaml` as
> `detect.model_id`. Chosen because it fits a 6 GB laptop GPU and runs
> acceptably on CPU (ADR-019, zero-budget constraint), and because the FEVER
> component matches our task shape.

---

## 5. Repair vs resampling, and outputs that pass the checker but are wrong

Added 2026-10-22. Each entry checked against its arXiv record
(export.arxiv.org API) on that date.

**Verma (2026) — *Try Again, Don't Look Back: Blind Resampling Outperforms
Self-Repair in Small Code Models.*** arXiv:[2607.26117](https://arxiv.org/abs/2607.26117)

Placebo-controlled, matched-budget study on MBPP+ at 1.5B, 3B and 7B. Blind
resampling is the strongest retry below 7B and ties the best at 7B, using
2.5-5.5x fewer tokens. A content-free failure notice is one of the four arms.

> **Supports:** why A4-random and A4-placebo exist (§3 of this page), and the
> `placebo.v1` prompt design. It is also the result we partly do not reproduce:
> in our extraction setting targeted retry ties resampling on count and is
> cheaper at threshold 0.

**Iscan (2026) — *Falsification, Not Exposure: An Internally Preregistered
Placebo-Controlled Decomposition of Self-Repair Feedback in Frozen Small Code
Models.*** arXiv:[2606.31511](https://arxiv.org/abs/2606.31511)

Compares repair feedback against blind resampling at matched output budget and
against content-free, shape-matched placebos (0.5B-1.5B code models). Feedback
that carries concrete facts about the failure beats a generic placebo; it ties
blind resampling (26 unlocks each).

> **Supports:** the three-arm design (targeted / random / placebo) as the
> accepted way to separate feedback content from extra budget.

**Jha (2026) — *Does Fault Localization Beat a Fresh Attempt? A
Placebo-Controlled Study of Test-Guided Code Repair.*** arXiv:[2609.00854](https://arxiv.org/abs/2609.00854)

Targeted repair (fault localization + infilling) vs blind resampling vs a
random-span placebo, at matched attempts. Blind resampling wins decisively
(3:40); localized infilling copies the removed span back verbatim in 48.9% of
attempts.

> **Supports:** N2 (complementary arms). Targeted repair losing to resampling
> is a known result in code; we find the split depends on the failure reason.

**Chavan (2026) — *Constrained Decoding Eliminates Structural Failures in Small
LLMs but Reveals a Scale-Dependent Semantic Gap.*** arXiv:[2609.23742](https://arxiv.org/abs/2609.23742)

Constrained decoding takes schema validity to 100%, but content accuracy does
not follow. "Schema conformance is necessary but not sufficient for semantic
correctness."

> **Supports:** N1 (VSH). Our verifier checks schema conformance, so a triple
> it accepts can still be wrong.

**Rajput, Chauhan & Kosaraju (2026) — *Cheap Verifiers, Large Blind Spots:
Measuring the Reliability Cost of Cost-Saving Cascades.*** arXiv:[2609.01345](https://arxiv.org/abs/2609.01345)

A cheap verifier accepts a large share of wrong answers, and every metric
computed through that verifier reads a flat 3% error while true error swings
up to 32%.

> **Supports:** N1, and the rule that every VeriKG quality number is scored
> against BioRED gold, never through the verifier.

**Lu, Wu, Zhao, Peng & Wang (2025) — *KARMA: Leveraging Multi-Agent LLMs for
Automated Knowledge Graph Enrichment.*** arXiv:[2502.06472](https://arxiv.org/abs/2502.06472)

Nine LLM agents extract, verify and integrate knowledge from 1,200 PubMed
articles into a KG while keeping to a domain schema. Reports 83.1%
*LLM-verified* correctness.

> **Supports:** positioning. The closest biomedical KG system with a verify
> step; its correctness figure is measured through an LLM checker, not gold,
> which is the gap N1 measures.

---

## 6. Related work, positioning and future work (paper, ACL version)

Added 2026-11-22. Titles and authors checked against export.arxiv.org;
venues, volumes and pages against Semantic Scholar, Crossref (by DOI) and the
ACL Anthology on that date. Bib keys are those in `paper/references.bib`.

### 6.1 LLM extraction in biomedicine

| Key | Source | Supports |
|---|---|---|
| `gutierrez2022thinking` | Jiménez Gutiérrez et al., Findings of EMNLP 2022, 4497–4512 (arXiv:2203.08410) | GPT-3 in-context learning underperforms fine-tuned BERT-size models on biomedical NER and RE. Why extraction quality is a known problem. |
| `chen2025benchmarking` | Chen et al., *Nature Communications* 16:3280 (2025), doi:10.1038/s41467-025-56989-2 | Fine-tuning beats zero/few-shot LLMs on most BioNLP tasks; LLM outputs show hallucination and missing information. Recall loss is not new to us. |
| `wadhwa2023revisiting` | Wadhwa, Amir & Wallace, ACL 2023, 15566–15589 | Exact-match scoring underestimates generative RE; human evaluation needed. Supports the "Reference, not truth" limitation and the curator-study future item. |
| `zhang2024edc` | Zhang & Soh, EMNLP 2024 (2024.emnlp-main.548) | Extract → define → canonicalize, post-hoc, for KG construction. Alternative fix for `RELATION_UNKNOWN`. |
| `geng2023gcd` | Geng et al., EMNLP 2023, 10932–10952, doi:10.18653/v1/2023.emnlp-main.674 | Grammar-constrained decoding guarantees output structure and helps IE without finetuning. Alternative to retry for structural reasons. |
| `lai2023biorex` | Lai et al., *J. Biomed. Inform.* 146:104487 (2023) | Unifies heterogeneous biomedical RE datasets. More-corpora future item. |
| `wei2024pubtator3` | Wei et al., *NAR* 52(W1):W540–W546 (2024) | Entity annotation service. Future item: check entity types against an external normalizer, not the model's own stated type. |
| `tan2022redocred` | Tan et al., EMNLP 2022, 8472–8487 | Incomplete annotation produces false negatives in RE gold. Supports "Reference, not truth". |
| `gu2021pubmedbert` | Gu et al., *ACM HEALTH* 3(1):1–23 (2021) | PubMedBERT, the base of our fine-tuned detector. |

### 6.2 Hallucination detection

| Key | Source | Supports |
|---|---|---|
| `ji2023survey` | Ji et al., *ACM Computing Surveys* 55(12) (2023) | Hallucination as unsupported content; background. |
| `manakul2023selfcheckgpt` | Manakul, Liusie & Gales, EMNLP 2023 | Sample agreement as a gold-free hallucination signal. Future acceptance signal. |
| `min2023factscore` | Min et al., EMNLP 2023 | Atomic-fact precision against a source. Analogue of our per-triple support check. |
| `wang2023selfconsistency` | Wang et al., ICLR 2023 | Agreement across samples. Future gold-free acceptance signal. |

### 6.3 Self-correction and verifier-in-the-loop

| Key | Source | Supports |
|---|---|---|
| `shinn2023reflexion` | Shinn et al., NeurIPS 2023 | Verbal feedback loops; the family of retry methods we test. |
| `chen2024selfdebug` | Chen et al., ICLR 2024 | Self-debugging with execution feedback; code-repair lineage. |
| `olausson2024selfrepair` | Olausson et al., ICLR 2024 | Once repair cost is counted, gains are modest, vary and are sometimes absent; repair is bottlenecked by feedback quality. Motivates matched budgets and cost reporting. |
| `pan2024automatically` | Pan et al., *TACL* 12:484–506 (2024) | Survey of automated correction with external feedback. |
| `kamoi2024when` | Kamoi et al., *TACL* 12:1417–1440 (2024) | Self-correction works with reliable external feedback; gives a checklist for fair experiments. Our gold-blind loop + CI lint answers it. |
| `kambhampati2024llmmodulo` | Kambhampati et al., ICML 2024 (PMLR 235) | LLM-Modulo: LLM paired with external model-based verifiers in a generate–test loop. Our loop is an instance. |
| `valmeekam2023selfcritique` | Valmeekam, Marquez & Kambhampati, arXiv:2310.08118 | Self-critique hurts vs external sound verifiers; binary vs detailed feedback had minimal impact. Contrast: our reason feedback beats resampling on checker pass. |

### 6.4 Gaming the checker

| Key | Source | Supports |
|---|---|---|
| `skalse2022defining` | Skalse et al., NeurIPS 2022 | Optimizing an imperfect proxy can lower the true objective. Frame for the blank-type loophole. |
| `gao2023scaling` | Gao, Schulman & Hilton, ICML 2023 (PMLR 202) | Proxy reward overoptimization. Future item: do not train on verifier-accepted repairs without gold or human filtering. |
| `baker2025monitoring` | Baker et al., arXiv:2503.11926 (2025) | Putting a CoT monitor into the RL reward can teach the model to hide its reward hacking (obfuscation) instead of dropping it. Why we audited where the guarded runs' former type-dropping chains went (Appendix `sec:guard`). |
| `zhao2026specbench` | Zhao, Srikanth, Wu & Jiang, arXiv:2605.21384 (2026) | Measures reward hacking in long-horizon coding agents as the gap between visible-test and held-out-test pass rates. Analogue of passing SHACL with a wrong triple. |
| `yao2026testjack` | Yao et al., arXiv:2610.10619 (2026) | Coding-benchmark evaluators can be gamed and need auditing (evaluator evolution). Supports "checkers need auditing" (Appendix `sec:accept`). |
| `farquhar2025mona` | Farquhar et al., arXiv:2501.13011 (2025) | Myopic optimisation with an overseer's non-myopic approval mitigates multi-step reward hacking. Frame for agreement or curator review as approval (Appendix `sec:accept`). |
| `macdiarmid2025natural` | MacDiarmid et al., arXiv:2511.18397 (2025) | Reward hacking learnt in production RL environments generalises to broader misalignment. Why not to train on checker-accepted repairs (Appendix `sec:accept`). |

Added 2026-11-27, each checked against export.arxiv.org (title, full author
list, date). None has a journal reference on arXiv, so all are cited as
preprints.

### 6.5 Method and setup citations

| Key | Source | Supports |
|---|---|---|
| `knublauch2017shacl` | W3C Recommendation, 20 July 2017 | SHACL; our verifier implements a subset of it in YAML. |
| `bergkirkpatrick2012empirical` | Berg-Kirkpatrick, Burkett & Klein, EMNLP-CoNLL 2012, 995–1005 | Paired bootstrap for NLP significance. |
| `openai2025gptoss` | OpenAI, arXiv:2508.10925 | gpt-oss-120b / 20b model card. |
| `qwen2026qwen35` | Qwen Team, qwen.ai blog (Feb 2026), BibTeX from the HF `Qwen/Qwen3.5-4B` card | Qwen3.5 extractor. |

No primary citation was found for Claude Haiku 5.5 / Sonnet 5.5; the paper
names them without a citation rather than invent one.

---

## 7. Verified semantic caching (paper reframe, 2026-12-08)

Items 1–12 were checked 2026-12-07 against the arXiv API (title, authors,
abstract) or the ACL Anthology page; items 13–15 on 2026-12-08 against
export.arxiv.org. Venue is given only where the paper or the Anthology page
states it; everything else is cited as a preprint.

| Key | Source | Supports |
|---|---|---|
| `schroeder2026vcache` | Schroeder et al., ICLR 2026 (PDF header), arXiv:2502.03771 | vCache: user-set error bound δ, online-learned per-embedding threshold. "Verified" there is a statistical bound on *aggregate* error, not a check of each hit; our check is per hit. |
| `bang2023gptcache` | Bang, NLP-OSS 2023, 212–218, doi:10.18653/v1/2023.nlposs-1.24 | GPTCache: the open-source embedding-similarity cache in front of an LLM API. |
| `gill2024meancache` | Gill et al., arXiv:2403.02694 | MeanCache: existing caches have "unacceptable false hit-and-miss rates"; federated similarity model. |
| `cui2026surplus` | Cui, Ma & Tang, arXiv:2611.02498 | Fixed thresholds break the error budget on new query streams; vCache realises 12–55% of δ. |
| `zhang2026validity` | Zhang et al., arXiv:2609.35908 | Similarity is not validity: embeddings lose what separates a valid from an invalid hit (adversarial poisoning setting, not natural near-misses). |
| `cao2025negation` | Cao, arXiv:2504.00584 | Universal text embeddings show "a significant lack of negation awareness". |
| `anschutz2023negation` | Anschütz, Lozano & Groh, arXiv:2307.13989 | LM-based metrics and sentence transformers underestimate negation; CANNOT dataset. |
| `chen2023frugalgpt` | Chen, Zaharia & Zou, arXiv:2305.05176 | LLM cascades and cost-aware model selection (venue not verified). |
| `ding2024hybrid` | Ding et al., arXiv:2404.14618 | Router sends a query to a small or large model by predicted difficulty. |
| `dekoninck2024unified` | Dekoninck, Baader & Vechev, arXiv:2410.10347 | Unified routing and cascading; quality estimators are the critical factor. |
| `toroghi2024r3` | Toroghi et al., arXiv:2403.01390 | Grounding each reasoning step on KG triples so it can be verified (no abstention). |
| `dang2025knowguard` | Dang et al., arXiv:2509.24816 | Explore a medical KG, abstain when evidence is insufficient. |
| `he2021debertav3` | He, Gao & Chen, arXiv:2111.09543 | DeBERTaV3, the backbone of our equivalence checker (xsmall). |
| `wang2020minilm` | Wang et al., arXiv:2002.10957 | MiniLM, the backbone of the embedding model the plain cache uses. |
| `reimers2019sbert` | Reimers & Gurevych, EMNLP 2019 (arXiv comment), arXiv:1908.10084 | Sentence-BERT: sentence embeddings compared by cosine similarity. |

Not found: a paper that measures semantic-cache false hits on negated or
entity-swapped questions specifically. Our measurement is the evidence.

---

## ⚠️ Claims we make that are NOT yet sourced

Be honest about these at review. An evaluator who asks for the citation and
gets an unsupported number will discount everything after it.

| Claim | Where it appears | Status |
|---|---|---|
| "LLM KG pipelines hallucinate **~30%** of extracted triples" | Charter §1, and the opening line of the viva pitch | ⚠️ **No source found for the 30% figure.** The searches above surface hallucination rates as a *defined metric* (fraction of triples lacking explicit textual support) but no paper pinning it at 30% for this setting. Either find the source, or replace it with our own measurement. |
| Our own measured rate | — | **15.0%** of 60 attempt-0 candidates flagged ungrounded by `NLIDetector` on `smoke25`, every one `NO_SPAN_SUPPORT` (`run_2026_09_17_aeccea`). This is a number we can defend because we produced it. |

**Recommendation:** drop the unsourced 30% and open with the measured 15%
instead. A smaller number you can trace to a run beats a rounder one you cannot.

---

## How to add to this page

1. Verify the citation against the primary source. Not a blog, not a summary,
   not a search snippet.
2. Write the **claim it supports** before writing the citation. If you cannot
   name the claim, do not add it.
3. Record the date you checked it.
