# ADR-025 — Detector training labels come from a 2-of-3 vote of large models

- **Status:** Proposed — becomes Accepted when the full vote file exists and a
  retrained detector is compared with the AUROC 0.565 baseline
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
