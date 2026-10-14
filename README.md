# VeriKG

**Verification-in-the-loop LLM agents for hallucination-resistant knowledge graph construction.**

LLM-based KG construction pipelines produce many incorrect triples. On our dev
split B0 baseline (`run_2026_09_21_dc7bbb`, exact entity-pair match), only
37.6% of extracted pairs match a gold relation. Existing methods detect bad
triples and *discard* them. VeriKG's claim is that a failed
verification is not a discard signal — it is **actionable feedback**. When a
triple fails, we re-extract with a prompt that names the specific constraint it
violated, up to a budget. Recall is the headline metric, because recovering
triples that prior work throws away is the whole point.

Full context: **[docs/VERIKG_MASTER_GUIDE.md](docs/VERIKG_MASTER_GUIDE.md)** —
charter, SRS, corpus spec, 18 ADRs, 26-week plan, experimental protocol. Read
§1 (Charter) and §4 (Architecture) before writing code. It is the spec; this
README is only the entry point.

---

## Quickstart

```bash
git clone <repo-url> && cd verikg
cp .env.example .env        # fill in your keys — see §12.4, never commit this
make setup                  # uv sync + pre-commit hooks
make ci                     # lint, types, tests, schema drift, leakage lint
make smoke                  # 50 passages against a stubbed LLM
```

Requires Python ≥3.11 and [uv](https://docs.astral.sh/uv/). No key is needed for
`make smoke` — the smoke path uses a stubbed LLM by design, so CI never spends money.

---

## Who owns what

One accountable owner per area — not a committee. Tag the owner on any PR
touching their area.

| Area | Owner | Requirements | Code |
|---|---|---|---|
| Extraction agent, prompt suite, retry controller | **Aditya Patil** | FR-2, FR-6 | `src/verikg/extract/`, `src/verikg/retry/`, `prompts/` |
| Hallucination detector, training & calibration | **Prathmesh Vishwakarma** | FR-4 | `src/verikg/detect/` |
| Ontology ingest, constraint validator, graph store | **Priyansh Gaur** | FR-5, FR-7 | `src/verikg/verify/`, `src/verikg/graph/` |
| Corpora, gold annotation, metrics, statistics | **Sakshant Salke** | FR-1, FR-8 | `src/verikg/ingest/`, `src/verikg/eval/` |
| API, dashboard, review queue, Docker/CI, release | **Sanket Kolhe** | FR-9, FR-10 | `src/verikg/api/`, `frontend/`, `.github/` |

Shared and non-negotiable: **every member logs their own runs** in
[EXPERIMENTS.md](EXPERIMENTS.md), and every member writes one section of the paper.

---

## The data contract

Six append-only JSONL tables. Nothing is ever updated in place — a correction is
a new row. This is what makes any run replayable.

| Table | One row is | Written by |
|---|---|---|
| `documents.jsonl` | a source document as retrieved | `ingest` |
| `passages.jsonl` | a segment, with offsets into the document | `ingest` |
| `candidates.jsonl` | one *attempt* at a triple for one passage | `extract` |
| `verdicts.jsonl` | one verifier's judgement on one candidate | `detect`, `verify` |
| `graph_edges.jsonl` | a triple that passed every gate | `graph` |
| `gold.jsonl` | a human-adjudicated ground-truth label | annotation |

**Source of truth: [`src/verikg/common/schemas.py`](src/verikg/common/schemas.py).**
The JSON Schema files in [`docs/schemas/`](docs/schemas/) are generated from it —
edit the Python, run `make schemas`, commit both. CI fails on drift.

Three invariants worth memorising, because breaking any of them corrupts results
silently rather than loudly:

1. **`passage.text == document.text[start:end]`.** If this drifts, every span
   offset downstream is wrong and nothing throws.
2. **A retry is a new `Candidate` with `attempt_index + 1`**, linked via
   `retry_of` and tagged with `triggering_reason`. Never mutate the original —
   the attempt chain *is* the retry-yield analysis.
3. **`grounded` and `correct` are separate axes** (text-side vs KG-side). A
   triple can be perfectly grounded in the source and still absent from the gold
   KG, because the KG is incomplete. The gap between them is a genuine
   contribution. Never collapse them into one label.

---

## Two rules that protect the result

**No pipeline component may read the gold set** (ADR-007). `detect` and `verify`
must not import from `eval`; only `eval` touches `gold.jsonl`. `make leakage-lint`
enforces the import boundary and runs in CI. T-Box (ontology/schema) is fair
game for `verify`; A-Box (instance ground truth) is not.

**All tuning happens on `dev`** (§7.5). The `test` split is frozen and may be
touched at most twice for the whole project. `make reproduce` is deliberately
guarded — clear it with the Data & Evaluation Lead before running it.

---

## Layout

```
configs/      Hydra configs. One run = one composed config = one config_hash.
prompts/      Versioned prompt files. Never inline a prompt in code.
src/verikg/   ingest extract detect verify retry graph eval api + common
docs/         Master guide, ADRs, generated schemas, annotation guide, data card
tests/        unit | integration (stubbed LLM) | golden
data/ runs/   Gitignored. Manifest-tracked; results.json is committed.
```

Each package's `__init__.py` states its responsibility and its **must not** —
that's the component contract from Master Guide §4.3, and it's enforced in review.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Short version: branch as
`feat/<area>-<short>`, one reviewer, `make ci` green before you push, and every
PR answers *which FR? which ADR? experiment logged?*
