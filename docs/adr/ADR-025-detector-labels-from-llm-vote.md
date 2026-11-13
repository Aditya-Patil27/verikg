# ADR-025 — Detector training labels come from a 2-of-3 vote of large models

- **Status:** Rejected (2026-11-13). See "Outcome" at the end. The
  distant-label detector stays.
- **Date:** 2026-11-11
- **Deciders:** Aditya Patil
- **Affects:** ADR-004, ADR-007, ADR-019, `scripts/label_detector_data.py`,
  `scripts/modal_vllm.py`, the detector training data

## Context

The fine-tuned detector (`bf48cb3`) ranks dev candidates at AUROC 0.565. That
is barely above chance. Its training labels come from distant supervision, and
many of them are wrong. In the gpt-oss pilot, 25 of 52 "entailment" pairs were
relabelled as neutral or contradiction.

One model's labels carry that model's own mistakes. Three models from different
families make fewer shared mistakes.

ADR-019 says every reported number comes from a free-tier model. Two of the
three labellers do not:

- **Claude** is paid from the organisation's donated credits. It uses only the
  approved models, through the Message Batches API at half price.
- **Qwen3-30B-A3B-Instruct-2507** runs on Modal, paid from donated credits. It
  is Apache 2.0 licensed.

## Decision

Each training pair gets three labels:

| Labeller | Where it runs | Paid from |
|---|---|---|
| `openai/gpt-oss-120b` | Groq | free tier |
| Claude Haiku 5.5 (`claude-haiku-5-5`) | Anthropic Message Batches API | donated credits |
| Qwen3-30B-A3B-Instruct-2507 | Modal, vLLM | donated credits |

The training label is the label that at least 2 of the 3 give. A pair with
three different labels is dropped.

Rules that do not change:

- **Train passages only** (ADR-007). The script refuses any other passage.
- **One model per labelling run** (D-01). Each model writes its own file.
- **Everything is cached** (D-03, ADR-021), so the vote can be rebuilt with no
  new calls.
- **The extractor is not changed.** ADR-019 still governs every extraction
  number.

## Consequences

- (+) Better labels are the most direct fix for a detector at 0.565.
- (+) Disagreement between models gives a free estimate of label noise.
- (−) This is a narrow exception to ADR-019. The paper must say which labels
  were bought, and that a ₹0 rerun would have only the gpt-oss labels.
- (−) It was added after the test freeze. It is not pre-specified, and the
  paper must report it that way.
- (−) The labellers can still share a bias, for example on hedged biomedical
  claims. A vote reduces noise, not bias.

**Revisit if:** the retrained detector does not beat 0.565 on dev. Then the
labels were not the problem, and the detector stays as it is.

## Alternatives considered

| Option | Why not (yet) |
|---|---|
| Keep distant-supervision labels | That is what gives 0.565 |
| One large model's labels | One family's mistakes go straight into training |
| Muse Spark Open on Baseten as the third labeller | Built and tested (`4439e6c`), but the endpoint is paused. Qwen on Modal uses credits we already have |
| Human labels | No spare annotators. The gold set has priority |

## Outcome (2026-11-13)

**Rejected.** The vote was not finished, and the one finished labeller made
the detector worse.

What ran:

- Qwen3-30B labelled all 5,511 positive train pairs. It changed 2,832 of them
  (2,581 to neutral, 251 to contradiction).
- gpt-oss and Haiku labelled only the 52-pair pilot. The 2-of-3 vote was
  never built.
- PubMedBERT and DeBERTa were retrained on the Qwen labels alone
  (`dcda735`, Kaggle run of 2026-11-11).

Dev AUROC, PubMedBERT, exact match (`runs/detector_eval_qwen_labels.json`
against `runs/detector_eval_distant_local.json`):

| Population | Distant labels | Qwen labels |
|---|---|---|
| B0, first try | 0.627 | 0.590 |
| Targeted, kept | 0.630 | 0.599 |
| Recovered | 0.685 | 0.562 |

The three seeds do not overlap: 0.619–0.627 before, 0.561–0.590 after.

The baseline to beat was 0.627 (PubMedBERT), not the 0.565 named above. 0.565
is the DeBERTa column.

Why we stop here, not finish the vote:

- One large model's labels moved the detector down, not up. Nothing we have
  measured suggests a vote would reverse that.
- The gpt-oss labels would take several days of Groq quota that touch 2 of
  the test split needs.

The paper reports this as a negative result added after the test freeze.
The relabelling scripts stay in the repo so the result can be rerun.
