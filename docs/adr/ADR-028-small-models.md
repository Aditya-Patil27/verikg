# ADR-028 — Repeat the dev runs on small models: gpt-oss-20b on Groq, then a local model under 9B

- **Status:** Accepted for dev
- **Date:** 2026-11-15
- **Deciders:** Aditya Patil
- **Affects:** ADR-022, ADR-026, D-01, `configs/baselines/B0.yaml`,
  `configs/ablations/A4*.yaml`

## Context

The main results use gpt-oss-120b on Groq (ADR-022). Claude Haiku 5.5 and
Sonnet 5.5 repeated the dev runs (ADR-026). All three are large models. Small
open models (under about 9B parameters) have improved quickly, and they are
what a lab with no API budget can run on its own GPU. A small model also makes
more first-try mistakes, so it is the case where a repair loop should help
most.

Two small options cost nothing:

- **gpt-oss-20b on Groq.** The same family, tokenizer, prompt format and
  provider as gpt-oss-120b, with about 3.6B parameters active per token. Only
  the size changes. Checked on 2026-11-15: all 10 keys can call it, at 1,000
  calls a day and 8,000 tokens a minute per key.
- **A local model under 9B through Ollama** on the RTX 3050 laptop GPU (6 GB).
  A 4B model fits in VRAM; a 9B model at 4-bit does not quite fit.

Groq no longer serves a general model under 9B (`llama-3.1-8b-instant` is gone).

## Decision

1. Run B0 and the three retry arms on dev with `llm.model_id=openai/gpt-oss-20b`
   on Groq. Every other setting equals the gpt-oss-120b dev runs
   (`run_2026_09_21_dc7bbb`, `run_2026_09_21_46af21`, `run_2026_09_23_8ef2d8`,
   `run_2026_09_23_3ba913`), including the zero-shot detector. Only the pacing
   fields (`llm.calls_per_minute`, `llm.calls_per_day`) may differ; they set
   the request rate and do not reach the model. The run script diffs every
   composed config against its 120b twin and stops on any other difference.
2. After that, the same four runs with a local model under 9B served by Ollama.
   That needs a local endpoint in the provider list; it gets its own amendment
   here, naming the model, before it runs.

These are dev runs only. The test split stays closed (touch 2 of 2 was the
Claude runs of 2026-11-15).

## Consequences

- (+) A size comparison inside one model family, at no cost.
- (+) It shows whether the recovery order holds on a weak model.
- (−) Each small model is its own set (D-01). No small-model number is compared
  with a large-model number as one result; the paper reports them side by side.
- (−) Groq free-tier quota makes the runs slow: a run that hits the daily limit
  waits and resumes from the response cache.
- (−) No test-split numbers for small models.

## Alternatives considered

| Option | Why not (yet) |
|---|---|
| `llama-3.1-8b-instant` on Groq | Removed from Groq; not in the model list on 2026-11-15 |
| A 9B model at 4-bit on the laptop | Needs about 6.6 GB; the GPU has 6 GB, so part runs on the CPU and a run takes many hours. A 4B model first |
| Small models on the test split | Both test touches are used |

## Amendment 1 (2026-11-15): Qwen3.5-4B, thinking off, on a Kaggle T4

Decision 2 names its model: **`qwen3.5:4b` on Ollama**.

- **Where it runs.** A private Kaggle kernel on a T4 GPU
  (`scripts/kaggle/smallmodel/`), not the laptop. The laptop would need several
  hours at full load. The kernel gets the code and the 100 dev passages only. It
  gets no gold and no test passages. The runs come back and are scored here
  (ADR-007).
- **Thinking is off** (`llm.thinking_level=none`). This is the one setting that
  differs from the gpt-oss-120b twins, apart from provider, model and pacing.
  The reason: Ollama maps `reasoning_effort=low` to "thinking on" for Qwen3.5,
  with no limit. On a one-sentence probe the model spent all 2,048 output tokens
  thinking and returned nothing (`finish_reason: length`). With thinking off it
  answered correctly in 20 tokens. gpt-oss cannot turn thinking off, so the
  twins cannot match this setting.
- **What a reader must know.** The Qwen runs answer without reasoning, while
  gpt-oss reasons at "low". The paper says this beside the numbers.
- **Code.** `ollama` is a provider (`OLLAMA_BASE_URL`, default
  `http://localhost:11434/v1`, no key). `none` is a thinking level. Both have
  unit tests.
