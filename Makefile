# VeriKG — the reproducibility contract (ADR-015).
# Anything a teammate or a reviewer needs to do is one target here.

.PHONY: help setup lint type test smoke dev reproduce figures schemas schemas-check leakage-lint ci clean

help:  ## Show this help
	@grep -E '^[a-z-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*?## "}{printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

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

leakage-lint:  ## ADR-007: no pipeline component may import the gold set
	uv run python scripts/leakage_lint.py

# ---- experiment targets -----------------------------------------------------
# Each of these is one composed config -> one config_hash -> one row in EXPERIMENTS.md

smoke:  ## 50 passages, stubbed LLM and stub judges. Wiring check only. Must stay under a minute.
	uv run verikg run --config configs/ablations/A4.yaml run.split=smoke llm.provider=stub detect.backend=stub verify.backend=stub

dev:  ## 500 passages. ALL tuning happens here.
	uv run verikg run --config configs/ablations/A4.yaml run.split=dev

reproduce:  ## Every system in the results table, on the frozen test split.
	@echo "test split is FROZEN and may be touched at most twice (Master Guide 7.5)."
	@echo "Confirm with the Data & Evaluation Lead, then remove this guard."
	@exit 1

figures:  ## Regenerate every figure in the paper from runs/*/results.json
	uv run python scripts/make_figures.py

ci: lint type test schemas-check leakage-lint  ## What CI runs. Run it before you push.

clean:
	rm -rf .pytest_cache .mypy_cache .ruff_cache **/__pycache__
