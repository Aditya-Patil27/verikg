# Contributing to VeriKG

The Master Guide (`docs/VERIKG_MASTER_GUIDE.md`) is the spec. This file is the
day-to-day workflow.

## Before you write code

1. Find your **FR number** in Master Guide §2.4. If what you're building has no
   FR, either it isn't in scope or the SRS needs an amendment — raise it, don't
   quietly build it.
2. Check whether an **ADR** already decided the question. ADRs are in
   `docs/adr/`. If you disagree with one, write a superseding ADR; don't just
   implement the other thing.
3. Check the **component contract** in the package's `__init__.py`. The "must
   not" line is not style advice.

## Branching and review

- Branch from `main`: `feat/<area>-<short>`, e.g. `feat/detect-nli-baseline`.
- `main` is always green. No merge on red CI.
- One reviewer per PR — normally the owner of the area you touched (see README).
- The PR template asks three questions. Answer all three:
  **which FR? which ADR? experiment logged?**

## Running CI locally

```bash
make ci     # lint -> types -> unit -> schema drift -> leakage lint
```

CI additionally runs integration tests against a stubbed LLM, Semgrep, and the
golden tests. Nothing in CI ever calls a real LLM API.

## Changing a schema

`src/verikg/common/schemas.py` is the source of truth.

```bash
# edit the Pydantic model, then:
make schemas          # regenerates docs/schemas/*.schema.json
git add src/verikg/common/schemas.py docs/schemas/
```

CI fails if the generated files are stale. A schema change is also a
**compatibility event**: the tables are append-only, so existing rows must still
validate. If they can't, that's a new table version and an ADR, not an edit.

## Changing a prompt

Prompts are versioned files under `prompts/`, hashed into `prompt_id`, which
feeds `config_hash`. **Editing a prompt in place invalidates comparability**
between runs before and after the edit. Create `extract.v2.md` instead and point
a config at it.

Same rule for anything that changes behaviour: if you changed something in order
to run it, commit the change *first*, then run. No experiment is ever launched
from edited-in-place code (§12.3).

## Logging an experiment

Every run appends one row to `EXPERIMENTS.md`, auto-generated from
`runs/<run_id>/results.json`. The `notes` column is the part that matters: *why*
you ran it and what you concluded. A run with no note is a run nobody — including
you, in Week 24 — will be able to interpret.

## Tests

| Kind | Marker | What it covers |
|---|---|---|
| unit | *(none)* | Pure logic. Fast. No I/O. |
| integration | `@pytest.mark.integration` | Pipeline end-to-end against a stubbed LLM. |
| golden | `@pytest.mark.golden` | Committed expected outputs. Regenerate deliberately, never to "make it pass". |
| live | `@pytest.mark.live` | Hits a real API. Never in CI, run manually. |

New behaviour needs a test. A bug fix needs a test that fails before the fix.

## Secrets

`.env` locally, repository secrets in CI. Never a key in a config, a notebook,
a test fixture, or a screenshot in a review slide. Pre-commit runs secret
scanning; if it fires, rotate the key rather than just amending the commit.

## Code style

- Ruff formats and lints; mypy runs strict. Both are pre-commit hooks.
- **Files stay under 500 lines.** Split before you cross it.
- Nothing working lives in the repo root.
- Validate input at system boundaries — LLM output is a boundary, and it is
  adversarial by default. Parse it into a Pydantic model before it touches
  anything else.
