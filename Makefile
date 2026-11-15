# VeriKG — the reproducibility contract (ADR-015).
# Anything a teammate or a reviewer needs to do is one target here.

.PHONY: help setup lint type test smoke dev trajectory reproduce figures tables paper schemas schemas-check data-manifest data-check leakage-lint ci clean detector-data detector-upload detector-train detector-fetch detector-eval detector-model smallmodel-fetch review-gold ui serve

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

# ---- ADR-004 fine-tuned detector (trains on a Kaggle GPU) ---------------------
# Kaggle sees train-split pairs and unlabelled dev candidates only; dev gold is
# joined back here by detector-eval (ADR-007). The dataset and kernel are private.

detector-data:  ## Build the train-only NLI pairs in data/detector/ (LABELS=<label file> for ADR-025 labels)
	uv run python scripts/build_detector_data.py --force $(if $(LABELS),--llm-labels $(LABELS))

# Run from inside the folder: kaggle 2.2.4 breaks its upload cache path on `-p data/detector`.
detector-upload:  ## Upload data/detector/ as a new version of the private Kaggle dataset
	cd data/detector && kaggle datasets version -p . -m "rebuild" --dir-mode zip

detector-train:  ## Push the training kernel to Kaggle (GPU); poll with `kaggle kernels status`
	kaggle kernels push -p scripts/kaggle/detector --accelerator NvidiaTeslaT4

detector-fetch:  ## Download the kernel's scores and report (not the ~1 GB models) into data/detector_out/
	kaggle kernels output aditya32211/verikg-detector-train -p data/detector_out --force --file-pattern "(_scores\.jsonl|report\.json|\.log)$$"

detector-model:  ## Download the fine-tuned PubMedBERT checkpoint (~420 MB) for detect.backend=encoder_finetuned
	kaggle kernels output aditya32211/verikg-detector-train -p data/detector_out --force --file-pattern "^models/pubmedbert/"

detector-eval:  ## Score the Kaggle detector against dev gold -> runs/detector_eval.json
	uv run python scripts/eval_detector.py --force

# ---- ADR-028 small-model dev runs (Ollama on a Kaggle GPU) ---------------------
# The kernel sees dev passages only, no gold. Its runs come back here and are
# scored with `verikg eval` (ADR-007).

smallmodel-fetch:  ## Download the small-model kernel's runs and logs into data/smallmodel_out/
	kaggle kernels output aditya32211/verikg-smallmodel-dev -p data/smallmodel_out --force --file-pattern "(verikg/runs/run_[^/]+/[^/]+|\.log)$$"

# --- dashboard (FR-10) ------------------------------------------------------
# Read-only. The API never opens the gold file: eval writes review_gold.json
# for dev/train runs only, and the API refuses to show test gold (ADR-007).

review-gold:  ## Write per-triple gold flags (runs/*/review_gold.json) for non-test runs
	uv run verikg review-gold runs/run_*

ui:  ## Build the dashboard into frontend/out (needs Node 20+)
	cd frontend && npm ci && npm run build

serve:  ## Serve the API and the built dashboard on http://127.0.0.1:8000
	uv run --extra api verikg serve

figures:  ## Regenerate every figure in the paper from runs/*/results.json
	uv run --with svglib python scripts/make_figures.py

tables:  ## Regenerate every table in the paper from run data
	uv run python scripts/make_tables.py

paper: figures tables  ## Regenerate all paper figures and tables

ci: lint type test schemas-check leakage-lint data-check  ## What CI runs. Run it before you push.

clean:
	rm -rf .pytest_cache .mypy_cache .ruff_cache **/__pycache__
