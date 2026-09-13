"""VeriKG command line entrypoint.

Every experimental path goes through here so that every run produces a
`run_id`, a `config_hash`, and a `runs/<run_id>/results.json`. Nothing is ever
launched from an ad-hoc script or a notebook (§12.3).
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import orjson
import typer

from verikg.common.jsonl import validate_file
from verikg.common.schemas import TABLES

app = typer.Typer(add_completion=False, help="VeriKG — verification-in-the-loop KG construction.")

#: Exit codes. Separated so CI can tell "your file is bad" (1) from "you invoked
#: me wrong" (2) — a Makefile target that treats those the same hides typos.
_EXIT_INVALID_ROWS = 1
_EXIT_USAGE = 2
#: Not a failure: today's free-tier quota is spent. Re-launch tomorrow (D-04).
_EXIT_DAILY_LIMIT = 3

#: Module-level singleton: a Typer call in a default with a mutable annotation
#: trips ruff's B008. Hoisting it is the fix bugbear itself recommends.
_OVERRIDES = typer.Argument(None, help="Hydra-style overrides, e.g. run.split=dev")


@app.command()
def run(
    config: str = typer.Option(
        ..., "--config", help="Path to a config under configs/, e.g. configs/baselines/B0.yaml"
    ),
    overrides: list[str] = _OVERRIDES,
    data_root: str = typer.Option(
        "data/biored", "--data", help="Directory with passages.jsonl and splits.json."
    ),
    runs_root: str = typer.Option("runs", "--runs", help="Where runs/<run_id>/ and the response cache live."),
) -> None:
    """Execute one pipeline run and print its results.json."""
    # Imported here so `verikg validate` does not pay Hydra's import time.
    from verikg.common.ratelimit import DailyLimitReached
    from verikg.pipeline import compose_config, run_pipeline

    try:
        cfg = compose_config(config, overrides or [])
        results = run_pipeline(
            cfg, runs_root=Path(runs_root), data_root=Path(data_root), now=lambda: datetime.now(UTC)
        )
    except (ValueError, FileNotFoundError, NotImplementedError) as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(_EXIT_USAGE) from exc
    except DailyLimitReached as exc:
        # Everything already answered is in the response cache, so a re-launch
        # tomorrow replays it for free (D-04). results.json was not written.
        typer.echo(f"stopped: {exc}", err=True)
        raise typer.Exit(_EXIT_DAILY_LIMIT) from exc
    typer.echo(orjson.dumps(results, option=orjson.OPT_INDENT_2).decode("utf-8"))


@app.command()
def validate(
    table: str = typer.Argument(
        ..., help="documents | passages | candidates | verdicts | graph_edges | gold"
    ),
    path: str = typer.Argument(..., help="Path to a JSONL file."),
) -> None:
    """Validate a JSONL file against its schema, reporting every bad line."""
    if table not in TABLES:
        typer.echo(f"unknown table {table!r}; known tables: {', '.join(sorted(TABLES))}", err=True)
        raise typer.Exit(_EXIT_USAGE)

    target = Path(path)
    if not target.is_file():
        typer.echo(f"no such file: {target}", err=True)
        raise typer.Exit(_EXIT_USAGE)

    issues = validate_file(target, table=table)
    # Print every issue, not the first: on a 40,000-line table the useful signal
    # is whether one writer is broken or one row is, and you only see that from
    # the whole list.
    for issue in issues:
        typer.echo(f"{target}:{issue.line}: [{issue.table}] {issue.message}", err=True)

    if issues:
        typer.echo(f"{len(issues)} invalid row(s) in {target}", err=True)
        raise typer.Exit(_EXIT_INVALID_ROWS)

    with target.open("r", encoding="utf-8", newline="\n") as fh:
        rows = sum(1 for line in fh if line.strip())
    typer.echo(f"OK: {rows} row(s) in {target} are valid {table}")


if __name__ == "__main__":
    app()
