# VeriKG — the reproducibility contract (ADR-015).
# Anything a teammate or a reviewer needs to do is one target here.

.PHONY: help setup lint type test smoke dev trajectory reproduce figures schemas schemas-check data-manifest data-check leakage-lint ci clean

help:  ## Show this help
	@uv run python -c "import re;[print(f'  {m[1]:<16}{m[2]}') for l in open('Makefile',encoding='utf-8') for m in [re.match(r'^([a-z-]+):.*?## (.*)',l)] if m]"

setup:  ## Install everything (uv). First command a new teammate runs.
	uv sync --extra dev
	uv run pre-commit install

lint:  ## Ruff
	uv run ruff check .
	uv run ruff format --check .

type:  ## mypy (strict)
	uv run mypy

test:  ## Unit tests
	uv run pytest tests/unit

schemas:  ## Regenerate docs/schemas/*.json from the Pydantic models
	uv run python scripts/emit_schemas.py

schemas-check:  ## Fail if committed schemas are stale
	uv run python scripts/emit_schemas.py --check

data-manifest:  ## Regenerate data/manifests/data.json from the corpus on this machine
	uv run python scripts/data_manifest.py

data-check:  ## Fail if the corpus differs from the committed manifest (skips if absent)
	uv run python scripts/data_manifest.py --check

leakage-lint:  ## ADR-007: no pipeline component may import the gold set
	uv run python scripts/leakage_lint.py

# ---- experiment targets -----------------------------------------------------
# Each of these is one composed config -> one config_hash -> one row in EXPERIMENTS.md

smoke:  ## 50 passages, stubbed LLM and stub judges. Wiring check only. Must stay under a minute.
	uv run verikg run --config configs/ablations/A4.yaml run.split=smoke llm.provider=stub detect.backend=stub verify.backend=stub

dev:  ## The 100-passage dev split. ALL tuning happens here.
	uv run verikg run --config configs/ablations/A4.yaml run.split=dev

# `smoke` forces llm.provider=stub, whose output never parses: every retry it
# produces is a MALFORMED format repair, so it exercises the parser, not the
# loop. `trajectory` is the target that yields a trajectory worth reading.
trajectory:  ## 25 passages, REAL model, stub judges. The retry loop on real output.
	uv run verikg run --config configs/ablations/A4.yaml run.split=smoke25 extract.prompt=prompts/extract.v2.md detect.backend=stub verify.backend=stub

reproduce:  ## Every system in the results table, on the frozen test split.
	@echo "test split is FROZEN and may be touched at most twice (Master Guide 7.5)."
	@echo "Confirm with the Data & Evaluation Lead, then remove this guard."
	@exit 1

figures:  ## Regenerate every figure in the paper from runs/*/results.json
	uv run python scripts/make_figures.py

ci: lint type test schemas-check leakage-lint data-check  ## What CI runs. Run it before you push.

clean:
	rm -rf .pytest_cache .mypy_cache .ruff_cache **/__pycache__
