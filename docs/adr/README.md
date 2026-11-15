# Architecture Decision Records

Format: **Context · Decision · Consequences · Alternatives.** Status is
`Accepted` unless noted.

**ADRs are appended, never rewritten.** When a decision changes, write a new ADR
that supersedes the old one and say why. The trail of reversed decisions is the
most useful thing in this repo a year from now — it's what stops the team
re-litigating a question that was already settled, and it's what you'll need when
a reviewer asks why you did it this way.

Revisit any ADR at a milestone gate.

## Index

ADR-001 … ADR-018 currently live in **Master Guide §5**. Split them into
individual files here as they get revisited — one file per ADR, `ADR-00N-slug.md`
— and leave a pointer in the guide.

| # | Decision | Status |
|---|---|---|
| 001 | Hosted API LLMs for extraction, behind a swappable interface | Accepted · **amended by 019** |
| 002 | Span-grounded triples are mandatory | Accepted |
| 003 | NetworkX + JSONL for the prototype; Neo4j behind a `GraphStore` interface | Accepted |
| 004 | Detector: fine-tuned encoder primary, NLI zero-shot fallback, LLM-judge as a *measured comparator only* | Accepted |
| 005 | Declarative constraints over the T-Box; SHACL-style semantics | Accepted |
| 006 | Retry loop: budget 3, reason-conditioned prompts, four termination conditions | Accepted |
| 007 | Strict T-Box/A-Box separation; the loop never sees ground truth | Accepted |
| 008 | Triple matching: report exact, alias-normalized, and embedding modes together | Accepted |
| 009 | Temperature 0 + content-addressed response cache | Accepted · **refined by 021** |
| 010 | Cost meter with hard per-run budget caps | Accepted · **amended by 020** |
| 011 | Human review queue: mandatory for annotation, optional in the pipeline | Accepted |
| 012 | Plain Python orchestration; no agent framework in v1 | Accepted |
| 013 | Next.js + Tailwind dashboard, built last | Accepted |
| 014 | Hydra configs + a plain-file experiment tracker | Accepted |
| 015 | Docker Compose + Makefile as the reproducibility contract | Accepted |
| 016 | Licence-aware release: identifiers and code, never restricted content | Accepted |
| 017 | Two domains, biomedical primary | **Superseded by 023** |
| 018 | Conformal / calibrated abstention for the detector | **Proposed** |
| 019 | Free-tier hosted LLMs only; one provider and one pinned version per run | Accepted · **pinned by 022** |
| 020 | Cost is measured in tokens; money is a derived shadow price | Accepted |
| 021 | The cache key is the whole request; "params" defined exhaustively | Accepted |
| 022 | The extraction model is Groq `openai/gpt-oss-120b` | Accepted |
| 023 | One domain: biomedical only; the Wikidata study is cut | Accepted |
| 024 | Two retry controls (random, placebo) replace B1–B3; A0–A3 scored offline | Accepted |
| 025 | Detector training labels from a 2-of-3 vote of large models | Rejected (2026-11-13) |
| 026 | Retry runs from 2026-11-13 use Claude Haiku 5.5 on donated credits | Accepted |
| 027 | An entities-given extractor with a second pass (`extract.v3` + `glean.v1`) | Accepted for dev |
| 028 | Repeat the dev runs on small models: gpt-oss-20b on Groq, then a local model under 9B | Accepted for dev |

019-021 are the ₹0 amendments, split out as files because they revise decisions
that still live in Master Guide §5. Read 001 with 019, 009 with 021, and 010 with
020 -- each of the originals rests on a premise that has since moved.

**019 was Proposed until 022 pinned the model** (2026-09-14). 022 also moved the
provider from Gemini to Groq.

022-027 record where the project left the Master Guide. Each one names the guide
section it changes.

New ADRs start at 029. Copy `TEMPLATE.md`.
