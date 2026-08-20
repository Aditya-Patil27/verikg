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
| 017 | Two domains, biomedical primary | Accepted |
| 018 | Conformal / calibrated abstention for the detector | **Proposed** |
| 019 | Free-tier hosted LLMs only; one provider and one pinned version per run | **Proposed** |
| 020 | Cost is measured in tokens; money is a derived shadow price | Accepted |
| 021 | The cache key is the whole request; "params" defined exhaustively | Accepted |

019-021 are the ₹0 amendments, split out as files because they revise decisions
that still live in Master Guide §5. Read 001 with 019, 009 with 021, and 010 with
020 -- each of the originals rests on a premise that has since moved.

**019 is Proposed, not Accepted.** It becomes Accepted when one live call is made
and `llm.model_id` is pinned in `configs/base.yaml`, which is still `???`.

New ADRs start at 022. Copy `TEMPLATE.md`.
