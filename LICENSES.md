# Licences

What each part of VeriKG is released under, and the terms of what it uses
(ADR-016: release identifiers and code, never restricted content).
Model licences were checked on Hugging Face on 2026-11-22.

## What we release

| Artifact | Terms |
|---|---|
| Code (`src/`, `scripts/`, `tests/`, `frontend/`), configs, prompts, constraint files | MIT (`pyproject.toml`) |
| Run outputs we commit (`runs/*/results.json`), paper tables and figures | MIT, same as the code |
| Paper text (`paper/`) | All rights reserved by the authors until the venue's copyright terms apply |

We do **not** redistribute model weights, the response cache (`runs/.cache/`),
API keys, or UMLS content.

## Data

| Source | Terms | How we use it |
|---|---|---|
| BioRED (Luo et al., 2022), NCBI FTP `BIORED.zip` | Public domain, a "United States Government Work" (NCBI `README.txt`); the authors ask to be cited | Passages and reference relations, eval only (ADR-007). Not redistributed: download `BIORED.zip` from NCBI and run the ingest command in `docs/DATA_CARD.md` |
| PubMed abstracts (inside BioRED) | NLM terms for PubMed data; copyright of individual abstracts stays with their publishers | Read through BioRED only; we cite by PMID |
| UMLS (`configs/constraints/umls*.yaml`) | UMLS Metathesaurus Licence (UTS); redistribution of Metathesaurus content is not allowed | The constraint files hold Semantic Network type names and relations only, no Metathesaurus concepts or strings. The BioRED runs use `biored.v1.yaml`, not UMLS. Anyone adding Metathesaurus content needs their own UTS licence |

## Models

| Model | Licence | Where it ran | Role |
|---|---|---|---|
| `openai/gpt-oss-120b` | Apache 2.0 | Groq API | Extractor (main runs); detector-label voter (ADR-025) |
| `openai/gpt-oss-20b` | Apache 2.0 | Groq API | Extractor (small-model dev runs, ADR-028) |
| `Qwen/Qwen3.5-4B` (`qwen3.5:4b` on Ollama) | Apache 2.0 | Private Kaggle kernel | Extractor (small-model dev runs, ADR-028) |
| `Qwen/Qwen3-30B-A3B-Instruct-2507` | Apache 2.0 | Modal, vLLM | Detector-label voter (ADR-025) |
| Claude Haiku 5.5, Sonnet 5.5 | Proprietary; used through the Anthropic API under Anthropic's commercial terms | Anthropic API | Extractors (ADR-026); Haiku is a detector-label voter |
| `MoritzLaurer/DeBERTa-v3-base-mnli-fever-anli` | MIT | Local | Zero-shot NLI detector |
| `microsoft/BiomedNLP-BiomedBERT-base-uncased-abstract-fulltext` (PubMedBERT) | MIT | Kaggle (training), local (inference) | Base of the fine-tuned detector |

Our fine-tuned detector weights are derived from PubMedBERT (MIT) and trained on
labels from the models above. We do not release them at present.

## Citing

Cite BioRED (Luo et al., 2022, *Briefings in Bioinformatics*, bbac282) and the
models above as listed in `paper/references.bib`.
