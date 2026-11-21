"""verify pipeline — reads candidates.jsonl, writes verdicts.jsonl.

Thin orchestrator: no logic lives here. All constraint evaluation is in
``validator.SchemaVerifier``; config is read from the Hydra config surface.

ADR-007: this file and everything it imports MUST NOT touch ground truth.
"""

from __future__ import annotations

import sys
from pathlib import Path

import orjson

from verikg.common.schemas import Candidate, Verdict
from verikg.verify.constraint_loader import load_constraint_set
from verikg.verify.validator import SchemaVerifier


def run_verify_pipeline(
    candidates_path: Path,
    verdicts_path: Path,
    constraints_path: Path,
    verifier_id: str = "verify.shacl.v1",
) -> dict[str, int]:
    """Validate all candidates and write verdicts.

    Args:
        candidates_path: Input JSONL — one ``Candidate`` row per line.
        verdicts_path:   Output JSONL — one ``Verdict`` appended per candidate.
        constraints_path: Path to the ADR-005 YAML constraint file.
        verifier_id:     Versioned verifier identifier embedded in each Verdict.

    Returns:
        A dict with counts: ``{"pass": N, "fail": N, "abstain": N, "total": N}``.
    """
    constraint_set = load_constraint_set(constraints_path)
    verifier = SchemaVerifier(constraint_set, verifier_id=verifier_id)

    counts: dict[str, int] = {"pass": 0, "fail": 0, "abstain": 0, "total": 0}
    verdicts_path.parent.mkdir(parents=True, exist_ok=True)

    with verdicts_path.open("ab") as out_fh:
        for line in candidates_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            candidate = Candidate.model_validate(orjson.loads(line))
            verdict: Verdict = verifier.verify(candidate)
            out_fh.write(orjson.dumps(verdict.model_dump(mode="json")) + b"\n")
            counts[verdict.decision] += 1
            counts["total"] += 1

    return counts


def _cli() -> None:
    """Minimal CLI for standalone use (not the Hydra path)."""
    from typing import Annotated

    import typer

    app = typer.Typer(name="verify-pipeline", add_completion=False)

    @app.command()
    def main(
        candidates: Annotated[Path, typer.Option(help="Path to candidates.jsonl")],
        verdicts: Annotated[Path, typer.Option(help="Path to output verdicts.jsonl")],
        constraints: Annotated[Path, typer.Option(help="Path to constraints YAML")],
        verifier_id: Annotated[str, typer.Option(help="Verifier ID")] = "verify.shacl.v1",
    ) -> None:
        counts = run_verify_pipeline(candidates, verdicts, constraints, verifier_id)
        typer.echo(f"verify: {counts}")

    app()


if __name__ == "__main__":
    _cli()
    sys.exit(0)
