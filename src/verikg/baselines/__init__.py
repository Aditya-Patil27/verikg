"""baselines - Non-LLM reference pipelines for the results table.

Baselines B0-B3 appear in the same results table as ablations A0-A4 but do NOT
go through extract/detect/verify/retry. They are separate entrypoints.

This package is intentionally outside the PIPELINE set in leakage_lint.py —
baselines are reference code, not the pipeline under study.
"""
